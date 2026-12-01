"""Sweep IoT workloads, compute RR-referenced costs, and plot Pareto fronts."""

from __future__ import annotations

import argparse
import csv
import itertools
import random
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Mapping, Sequence, Tuple

from metrics import MetricsAccumulator
from model import MemorySystem
from stimulus import fieldnames as stimulus_fieldnames


PORT_NAMES = ("sensor", "control", "communication", "logger")
PROFILES = ("sensor_periodic", "control_sparse", "communication_bursty", "logger_background")
PRIORITY_SETS = ((0, 1, 2, 3), (3, 2, 1, 0), (0, 3, 1, 0))
WEIGHT_SETS = ((1, 1, 1, 1), (8, 4, 2, 1), (1, 2, 4, 8))
BURST_LENGTHS = (0, 3, 7)
GOALS = {
    "power_latency": (0.5, 0.5, 0.0),
    "throughput_power": (0.0, 0.5, 0.5),
    "latency_throughput": (0.5, 0.0, 0.5),
}
CRITICAL_PORTS = (1,)


def zero_inputs() -> Dict[str, int]:
    result = {"rst_n": 1, "cfg_en": 0, "cfg_wr": 0, "cfg_addr": 0, "cfg_wdata": 0}
    for port in range(4):
        for field in ("en", "wr", "addr", "wdata", "priority", "burst_len"):
            result["p%d_%s" % (port, field)] = 0
    return result


def configure(model: MemorySystem, mode: int, weights: Sequence[int]) -> None:
    writes = [(0x300, mode)] + [
        (0x314 + 4 * port, weights[port]) for port in range(4)
    ]
    for addr, data in writes:
        inputs = zero_inputs()
        inputs.update({"cfg_en": 1, "cfg_wr": 1, "cfg_addr": addr, "cfg_wdata": data})
        model.step(inputs)


def make_workload(
    profile: str,
    cycles: int,
    seed: int,
    priorities: Sequence[int],
    burst_len: int,
) -> List[Dict[str, int]]:
    """Create the same deterministic mixed-client workload for every candidate."""
    rng = random.Random(seed)
    result = []
    for cycle in range(cycles):
        if profile == "sensor_periodic":
            sensor_period, control_period, communication_window, logger_period = 10, 53, 12, 2
        elif profile == "control_sparse":
            sensor_period, control_period, communication_window, logger_period = 20, 31, 12, 2
        elif profile == "communication_bursty":
            sensor_period, control_period, communication_window, logger_period = 20, 53, 32, 2
        elif profile == "logger_background":
            sensor_period, control_period, communication_window, logger_period = 20, 53, 12, 1
        else:
            raise ValueError("unknown IoT workload profile: %s" % profile)

        requests = (
            cycle % sensor_period == 0,
            cycle % control_period == 7,
            cycle % 96 < communication_window,
            cycle % logger_period == 0,
        )
        inputs = zero_inputs()
        for port, enabled in enumerate(requests):
            inputs["p%d_en" % port] = int(enabled)
            inputs["p%d_priority" % port] = priorities[port] & 3
            inputs["p%d_wr" % port] = int(port != 1)
            inputs["p%d_burst_len" % port] = burst_len & 0xF if port == 2 else 0
            if enabled:
                inputs["p%d_addr" % port] = (port * 211 + cycle * (port + 1)) & 0x3FF
                inputs["p%d_wdata" % port] = rng.getrandbits(32)
        result.append(inputs)
    return result


def simulate(
    workload: Sequence[Mapping[str, int]],
    mode: int,
    weights: Sequence[int],
) -> Dict[str, object]:
    model = MemorySystem()
    configure(model, mode, weights)
    metrics = MetricsAccumulator()
    for cycle, inputs in enumerate(workload):
        outputs = model.step(inputs)
        metrics.observe(outputs, model.last_events, cycle)
    for cycle in range(50):
        outputs = model.step(zero_inputs())
        metrics.observe(outputs, model.last_events, len(workload) + cycle)
    report = metrics.report()
    critical_latencies = [
        report["ports"][port]["mean_latency"]
        for port in CRITICAL_PORTS
        if report["ports"][port]["mean_latency"] is not None
    ]
    return {
        "cycles": report["cycles"],
        "critical_mean_latency": (
            sum(critical_latencies) / len(critical_latencies)
            if critical_latencies
            else float(len(workload) + 50)
        ),
        "aggregate_throughput": report["aggregate_throughput_per_cycle"],
        "memory_utilization": report["memory_utilization"],
        "power_proxy": report["weighted_power_proxy"],
        "handover_count": report["power_components"]["port_handover_count"],
        "hamming_toggles": report["power_components"]["bram_addr_wdata_hamming_toggles"],
        "active_cycle_ratio": report["power_components"]["active_cycle_ratio"],
        "duplicate_grants": report["duplicate_grants"],
        "dropped_requests": report["dropped_requests"],
        "ports": report["ports"],
    }


def cost(
    candidate: Mapping[str, object],
    reference: Mapping[str, object],
    weights: Sequence[float],
) -> float:
    latency_weight, power_weight, throughput_weight = weights
    terms = []
    if latency_weight:
        terms.append(
            latency_weight
            * float(candidate["critical_mean_latency"])
            / max(float(reference["critical_mean_latency"]), 1e-12)
        )
    if power_weight:
        terms.append(
            power_weight
            * float(candidate["power_proxy"])
            / max(float(reference["power_proxy"]), 1e-12)
        )
    if throughput_weight:
        terms.append(
            throughput_weight
            * float(reference["aggregate_throughput"])
            / max(float(candidate["aggregate_throughput"]), 1e-12)
        )
    return sum(terms)


def objective(row: Mapping[str, object], goal: str) -> Tuple[float, float]:
    if goal == "power_latency":
        return float(row["critical_mean_latency"]), float(row["power_proxy"])
    if goal == "throughput_power":
        return float(row["power_proxy"]), -float(row["aggregate_throughput"])
    return float(row["critical_mean_latency"]), -float(row["aggregate_throughput"])


def pareto_front(rows: Sequence[Dict[str, object]], goal: str) -> List[Dict[str, object]]:
    front = []
    for candidate in rows:
        candidate_objective = objective(candidate, goal)
        dominated = any(
            other is not candidate
            and all(a <= b for a, b in zip(objective(other, goal), candidate_objective))
            and any(a < b for a, b in zip(objective(other, goal), candidate_objective))
            for other in rows
        )
        if not dominated:
            front.append(candidate)
    return front


def config_key(row: Mapping[str, object]) -> Tuple[object, ...]:
    return (
        row["profile"],
        row["mode"],
        row["priorities"],
        row["weights"],
        row["communication_burst_len"],
    )


def sweep(cycles: int, seed: int) -> List[Dict[str, object]]:
    rows = []
    references: Dict[Tuple[object, ...], Dict[str, object]] = {}
    workloads: Dict[Tuple[str, int], List[Dict[str, int]]] = {}
    for profile in PROFILES:
        for burst_len in BURST_LENGTHS:
            workloads[(profile, burst_len)] = make_workload(
                profile, cycles, seed, (0, 0, 0, 0), burst_len
            )

    for profile, burst_len, priorities, weights, mode in itertools.product(
        PROFILES, BURST_LENGTHS, PRIORITY_SETS, WEIGHT_SETS, range(4)
    ):
        base_workload = workloads[(profile, burst_len)]
        workload = []
        for input_row in base_workload:
            row = dict(input_row)
            for port in range(4):
                row["p%d_priority" % port] = priorities[port]
            workload.append(row)

        reference_key = (profile, burst_len, tuple(priorities), tuple(weights))
        if reference_key not in references:
            references[reference_key] = simulate(
                workload, 1, weights
            )
        reference = references[reference_key]
        candidate = simulate(workload, mode, weights)
        row: Dict[str, object] = {
            "profile": profile,
            "mode": mode,
            "priorities": ",".join(str(value) for value in priorities),
            "weights": ",".join(str(value) for value in weights),
            "communication_burst_len": burst_len,
            "cycles": candidate["cycles"],
            "critical_ports": ",".join(str(port) for port in CRITICAL_PORTS),
            "critical_mean_latency": candidate["critical_mean_latency"],
            "aggregate_throughput": candidate["aggregate_throughput"],
            "memory_utilization": candidate["memory_utilization"],
            "power_proxy": candidate["power_proxy"],
            "handover_count": candidate["handover_count"],
            "hamming_toggles": candidate["hamming_toggles"],
            "active_cycle_ratio": candidate["active_cycle_ratio"],
            "duplicate_grants": candidate["duplicate_grants"],
            "dropped_requests": candidate["dropped_requests"],
            "rr_latency_ref": reference["critical_mean_latency"],
            "rr_power_ref": reference["power_proxy"],
            "rr_throughput_ref": reference["aggregate_throughput"],
        }
        for port_report, name in zip(candidate["ports"], PORT_NAMES):
            row["%s_mean_latency" % name] = port_report["mean_latency"]
            row["%s_p95_latency" % name] = port_report["p95_latency"]
            row["%s_max_latency" % name] = port_report["max_latency"]
            row["%s_distinct_serviced" % name] = port_report["distinct_serviced"]
            row["%s_throughput_per_cycle" % name] = port_report["throughput_per_cycle"]
            row["%s_dropped_requests" % name] = port_report["dropped_requests"]
        row["J_power_latency"] = cost(candidate, reference, GOALS["power_latency"])
        row["J_throughput_power"] = cost(candidate, reference, GOALS["throughput_power"])
        row["J_latency_throughput"] = cost(candidate, reference, GOALS["latency_throughput"])
        row["pareto_power_latency"] = False
        row["pareto_throughput_power"] = False
        row["pareto_latency_throughput"] = False
        rows.append(row)

    for profile in PROFILES:
        profile_rows = [row for row in rows if row["profile"] == profile]
        for goal in GOALS:
            front = {config_key(row) for row in pareto_front(profile_rows, goal)}
            for row in profile_rows:
                row["pareto_%s" % goal] = config_key(row) in front
    return rows


def result_columns(rows: Sequence[Mapping[str, object]]) -> List[str]:
    return list(rows[0].keys()) if rows else []


def best_rows(rows: Sequence[Dict[str, object]]) -> List[Dict[str, object]]:
    result = []
    for profile in PROFILES:
        profile_rows = [row for row in rows if row["profile"] == profile]
        for goal in GOALS:
            winner = min(profile_rows, key=lambda row: float(row["J_%s" % goal])).copy()
            winner["goal_pair"] = goal
            result.append(winner)
    return result


def top_rows(
    rows: Sequence[Dict[str, object]], count: int
) -> List[Dict[str, object]]:
    selected = []
    for profile in PROFILES:
        profile_rows = [row for row in rows if row["profile"] == profile]
        for goal in GOALS:
            for candidate in sorted(
                profile_rows, key=lambda row: float(row["J_%s" % goal])
            )[:count]:
                item = candidate.copy()
                item["goal_pair"] = goal
                selected.append(item)
    return selected


def write_rows(path: Path, rows: Sequence[Mapping[str, object]]) -> None:
    if not rows:
        raise ValueError("refusing to write an empty results table")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=result_columns(rows))
        writer.writeheader()
        writer.writerows(rows)


def plot_fronts(rows: Sequence[Dict[str, object]], output_dir: Path) -> List[Path]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for profile in PROFILES:
        profile_rows = [row for row in rows if row["profile"] == profile]
        for goal in GOALS:
            front = pareto_front(profile_rows, goal)
            if goal == "power_latency":
                x_key, y_key = "critical_mean_latency", "power_proxy"
                x_label, y_label = "Critical-port mean latency (cycles)", "Power proxy"
            elif goal == "throughput_power":
                x_key, y_key = "power_proxy", "aggregate_throughput"
                x_label, y_label = "Power proxy", "Aggregate throughput (requests/cycle)"
            else:
                x_key, y_key = "critical_mean_latency", "aggregate_throughput"
                x_label, y_label = "Critical-port mean latency (cycles)", "Aggregate throughput (requests/cycle)"
            fig, axis = plt.subplots(figsize=(8, 5))
            for mode in range(4):
                mode_rows = [row for row in profile_rows if row["mode"] == mode]
                axis.scatter(
                    [float(row[x_key]) for row in mode_rows],
                    [float(row[y_key]) for row in mode_rows],
                    s=18,
                    alpha=0.45,
                    label="mode %d" % mode,
                )
            ordered_front = sorted(front, key=lambda row: float(row[x_key]))
            axis.plot(
                [float(row[x_key]) for row in ordered_front],
                [float(row[y_key]) for row in ordered_front],
                color="black",
                linewidth=1.5,
                marker="o",
                markersize=4,
                label="Pareto front",
            )
            best = min(profile_rows, key=lambda row: float(row["J_%s" % goal]))
            axis.scatter(
                [float(best[x_key])],
                [float(best[y_key])],
                marker="*",
                s=180,
                color="red",
                label="minimum J",
                zorder=5,
            )
            axis.set_title("%s — %s" % (profile.replace("_", " "), goal.replace("_", " + ")))
            axis.set_xlabel(x_label)
            axis.set_ylabel(y_label)
            axis.grid(True, alpha=0.25)
            axis.legend()
            fig.tight_layout()
            path = output_dir / ("%s_%s_pareto.png" % (profile, goal))
            fig.savefig(path, dpi=160)
            plt.close(fig)
            paths.append(path)
    return paths


def rtl_stimulus_rows(
    profile: str,
    cycles: int,
    seed: int,
    row: Mapping[str, object],
) -> List[Dict[str, int]]:
    priorities = [int(value) for value in str(row["priorities"]).split(",")]
    weights = [int(value) for value in str(row["weights"]).split(",")]
    burst_len = int(row["communication_burst_len"])
    workload = make_workload(profile, cycles, seed, priorities, burst_len)
    converted = []
    for cycle, inputs in enumerate(workload):
        record = {"cycle": cycle, "arbiter_mode": int(row["mode"])}
        for port in range(4):
            record["weight_%d" % port] = weights[port]
            for field in ("en", "wr", "addr", "wdata", "priority", "burst_len"):
                record["p%d_%s" % (port, field)] = inputs["p%d_%s" % (port, field)]
        converted.append(record)
    return converted


def verify_top_rows(
    chosen: Sequence[Dict[str, object]],
    cycles: int,
    seed: int,
    root: Path,
    wsl_args: Sequence[str],
) -> Tuple[List[Dict[str, object]], List[str]]:
    results = []
    failures = []
    runner = root / "python" / "run_regression.py"
    with tempfile.TemporaryDirectory(prefix=".mpma_explore_verify_", dir=str(root)) as temporary:
        temp = Path(temporary)
        for index, row in enumerate(chosen):
            profile = str(row["profile"])
            goal = str(row["goal_pair"])
            stimulus = temp / ("%02d_%s_%s.csv" % (index, profile, goal))
            trace = temp / ("%02d_%s_%s_trace.csv" % (index, profile, goal))
            with stimulus.open("w", newline="", encoding="ascii") as output:
                writer = csv.DictWriter(output, fieldnames=stimulus_fieldnames())
                writer.writeheader()
                writer.writerows(rtl_stimulus_rows(profile, cycles, seed, row))
            command = [
                sys.executable,
                str(runner),
                "--stimulus-file",
                str(stimulus),
                "--trace-out",
                str(trace),
            ] + list(wsl_args)
            completed = subprocess.run(
                command,
                cwd=str(root),
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                check=False,
            )
            passed = completed.returncode == 0 and "PASS" in completed.stdout
            row["rtl_verified"] = passed
            row["rtl_verification_detail"] = completed.stdout.strip().replace("\n", "; ")
            results.append(row)
            if not passed:
                failures.append("%s/%s: %s" % (
                    profile, goal, row["rtl_verification_detail"] or "runner failed"
                ))
    return results, failures


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cycles", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--out", type=Path, default=Path("results/explore.csv"))
    parser.add_argument("--results-out", type=Path)
    parser.add_argument("--plots-dir", type=Path)
    parser.add_argument("--verify-top", type=int, default=1, help="verify this many top points per profile/goal (0 disables RTL verification)")
    parser.add_argument("--wsl", action="store_true", help="run Icarus through WSL")
    parser.add_argument("--wsl-distro", default="Ubuntu")
    parser.add_argument("--wsl-iverilog", default="iverilog")
    parser.add_argument("--wsl-vvp", default="vvp")
    parser.add_argument("--wsl-ivl-base")
    args = parser.parse_args()
    if args.cycles <= 0 or args.verify_top < 0:
        parser.error("--cycles must be positive and --verify-top cannot be negative")

    root = Path(__file__).resolve().parent.parent
    args.out = args.out if args.out.is_absolute() else root / args.out
    results_out = args.results_out or args.out.with_name(args.out.stem + "_best.csv")
    results_out = results_out if results_out.is_absolute() else root / results_out
    plots_dir = args.plots_dir or root / "results" / "plots"
    plots_dir = plots_dir if plots_dir.is_absolute() else root / plots_dir
    rows = sweep(args.cycles, args.seed)
    chosen = best_rows(rows)
    verification_failures = []
    if args.verify_top:
        wsl_args = ["--wsl", "--wsl-distro", args.wsl_distro] if args.wsl else []
        if args.wsl:
            wsl_args.extend(["--wsl-iverilog", args.wsl_iverilog, "--wsl-vvp", args.wsl_vvp])
            if args.wsl_ivl_base:
                wsl_args.extend(["--wsl-ivl-base", args.wsl_ivl_base])
        verified_rows, verification_failures = verify_top_rows(
            top_rows(rows, args.verify_top), args.cycles, args.seed, root, wsl_args
        )
        verified_by_key = {
            (
                row["profile"], row["goal_pair"], row["mode"], row["priorities"],
                row["weights"], row["communication_burst_len"],
            ): row
            for row in verified_rows
        }
        verified_config_keys = set()
        for selected in verified_rows:
            config = (
                selected["profile"], selected["mode"], selected["priorities"],
                selected["weights"], selected["communication_burst_len"],
            )
            verified_config_keys.add(config)
        for row in rows:
            row["rtl_verified"] = (
                row["profile"], row["mode"], row["priorities"], row["weights"],
                row["communication_burst_len"],
            ) in verified_config_keys
        for row in chosen:
            key = (
                row["profile"], row["goal_pair"], row["mode"], row["priorities"],
                row["weights"], row["communication_burst_len"],
            )
            verified = verified_by_key.get(key)
            row["rtl_verified"] = bool(verified and verified["rtl_verified"])
            row["rtl_verification_detail"] = (
                verified["rtl_verification_detail"] if verified else "not selected for RTL verification"
            )
    else:
        for row in rows:
            row["rtl_verified"] = "not_requested"
        for row in chosen:
            row["rtl_verified"] = "not_requested"
            row["rtl_verification_detail"] = "disabled by --verify-top 0"

    front_paths = plot_fronts(rows, plots_dir)
    write_rows(args.out, rows)
    write_rows(results_out, chosen)
    print("Wrote %d candidates to %s" % (len(rows), args.out))
    print("Wrote %d profile/goal winners to %s" % (len(chosen), results_out))
    print("Wrote %d Pareto plots to %s" % (len(front_paths), plots_dir))
    print("profile                 goal_pair             mode priorities weights burst J rtl_verified")
    for row in chosen:
        goal = str(row.get("goal_pair", ""))
        print(
            "%-23s %-21s %4s %-10s %-10s %5s %.5f %s"
            % (
                row["profile"],
                goal,
                row["mode"],
                row["priorities"],
                row["weights"],
                row["communication_burst_len"],
                row["J_%s" % goal] if goal else 0.0,
                row["rtl_verified"],
            )
        )
    if verification_failures:
        print("RTL verification failures:")
        for failure in verification_failures:
            print("  " + failure)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
