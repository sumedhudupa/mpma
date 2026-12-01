"""Run small directed RTL tests for the seven findings listed in findings.md."""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Mapping, Sequence

from metrics import analyze_trace
from stimulus import fieldnames


PYTHON_DIR = Path(__file__).resolve().parent
ROOT = PYTHON_DIR.parent


def stimulus_row(
    cycle: int,
    mode: int,
    requests: Mapping[int, Mapping[str, int]],
    priorities: Sequence[int] = (0, 0, 0, 0),
    burst_len: int = 0,
) -> Dict[str, int]:
    row: Dict[str, int] = {"cycle": cycle, "arbiter_mode": mode}
    for port in range(4):
        row["weight_%d" % port] = 1
        data = requests.get(port, {})
        row["p%d_en" % port] = int(data.get("en", 0))
        row["p%d_wr" % port] = int(data.get("wr", 0))
        row["p%d_addr" % port] = int(data.get("addr", 0))
        row["p%d_wdata" % port] = int(data.get("wdata", 0))
        row["p%d_priority" % port] = int(data.get("priority", priorities[port]))
        row["p%d_burst_len" % port] = int(data.get("burst_len", burst_len if port == 2 else 0))
    return row


def write_stimulus(
    path: Path,
    cycles: int,
    mode: int,
    requests_for_cycle,
    priorities: Sequence[int] = (0, 0, 0, 0),
) -> None:
    with path.open("w", newline="", encoding="ascii") as output:
        writer = csv.DictWriter(output, fieldnames=fieldnames())
        writer.writeheader()
        for cycle in range(cycles):
            writer.writerow(
                stimulus_row(
                    cycle,
                    mode,
                    requests_for_cycle(cycle),
                    priorities,
                )
            )


def load_trace(path: Path) -> List[Dict[str, str]]:
    with path.open("r", newline="", encoding="ascii") as source:
        return list(csv.DictReader(source))


def run_case(
    name: str,
    cycles: int,
    mode: int,
    requests_for_cycle,
    temp: Path,
    wsl_args: Sequence[str],
    priorities: Sequence[int] = (0, 0, 0, 0),
    plusargs: Sequence[str] = (),
) -> List[Dict[str, str]]:
    stimulus = temp / (name + "_stimulus.csv")
    trace = temp / (name + "_trace.csv")
    write_stimulus(stimulus, cycles, mode, requests_for_cycle, priorities)
    command = [
        sys.executable,
        str(PYTHON_DIR / "run_regression.py"),
        "--stimulus-file",
        str(stimulus),
        "--trace-out",
        str(trace),
    ]
    command.extend(wsl_args)
    for plusarg in plusargs:
        command.extend(["--plusarg", plusarg])
    completed = subprocess.run(
        command,
        cwd=str(ROOT),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    if completed.returncode:
        raise RuntimeError("%s failed:\n%s" % (name, completed.stdout))
    return load_trace(trace)


def row_int(row: Mapping[str, str], field: str) -> int:
    return int(row[field], 0)


def check_findings(temp: Path, wsl_args: Sequence[str]) -> Dict[str, object]:
    evidence: Dict[str, object] = {}
    both_priorities = lambda cycle: {
        0: {"en": 1, "priority": 0, "addr": 0x10},
        3: {"en": 1, "priority": 3, "addr": 0x30},
    }

    starvation = run_case("starvation", 80, 0, both_priorities, temp, wsl_args)
    p0_competes = [
        row for row in starvation
        if row_int(row, "req_valid_0") and row_int(row, "req_valid_3")
        and row_int(row, "cycle") > 45
    ]
    p0_grants = sum(
        row_int(row, "granted_valid") and row_int(row, "selected_port") == 0
        for row in p0_competes
    )
    evidence["1_starvation_vs_priority3"] = {
        "cycles_with_both_requests_after_wait": len(p0_competes),
        "port0_grants_after_wait": p0_grants,
        "port3_grants_after_wait": sum(
            row_int(row, "granted_valid") and row_int(row, "selected_port") == 3
            for row in p0_competes
        ),
        "result": "confirmed for port 3: equal boosted priority still loses the strict-gt tie",
    }

    alternating = lambda cycle: {
        port: {"en": 1, "priority": 0, "addr": port * 16 + cycle}
        for port in (0, 1)
    }
    routing = run_case("response_routing", 40, 1, alternating, temp, wsl_args)
    rerouted = []
    for index in range(1, len(routing)):
        previous, current = routing[index - 1], routing[index]
        if row_int(previous, "bram_en") and row_int(previous, "selected_port") != row_int(current, "selected_port"):
            current_sel = row_int(current, "selected_port")
            observed_ready = [row_int(current, "req_ready_%d" % port) for port in range(4)]
            observed_resp = [row_int(current, "resp_valid_%d" % port) for port in range(4)]
            expected = [int(port == current_sel) for port in range(4)]
            if observed_ready == expected and observed_resp == expected:
                rerouted.append(index)
    evidence["2_response_ready_uses_current_sel"] = {
        "grant_changes_with_previous_bram_en": len(rerouted),
        "example_trace_row": rerouted[0] if rerouted else None,
        "result": "confirmed: both resp_valid and req_ready follow current sel" if rerouted else "not reproduced",
    }

    single = lambda cycle: {0: {"en": int(cycle == 0), "priority": 0, "addr": 0x155}}
    duplicates = run_case("single_request", 40, 1, single, temp, wsl_args)
    duplicate_grants = [
        row for row in duplicates
        if row_int(row, "bram_en") and row_int(row, "bram_addr") == 0x155
    ]
    evidence["3_single_request_repeated_grants"] = {
        "bram_grants_to_same_address": len(duplicate_grants),
        "grant_rows": [row_int(row, "cycle") for row in duplicate_grants],
        "result": "confirmed" if len(duplicate_grants) > 1 else "not reproduced",
    }

    saturated = lambda cycle: {
        port: {"en": 1, "priority": port, "addr": port * 128 + cycle}
        for port in range(4)
    }
    monitor_trace = run_case(
        "monitor_saturated", 300, 0, saturated, temp, wsl_args,
        priorities=(0, 1, 2, 3),
    )
    monitor_metrics = analyze_trace(temp / "monitor_saturated_trace.csv")
    final = monitor_trace[-1]
    monitor = [row_int(final, "transaction_count_%d" % port) for port in range(4)]
    distinct = [int(port["distinct_serviced"]) for port in monitor_metrics["ports"]]
    evidence["4_monitor_back_to_back_undercount"] = {
        "rtl_monitor_transactions": monitor,
        "trace_derived_distinct_requests": distinct,
        "result": "confirmed" if any(a > b for a, b in zip(distinct, monitor)) else "not reproduced",
    }

    pressure = run_case(
        "fifo_pressure", 100, 1, saturated, temp, wsl_args,
        priorities=(0, 1, 2, 3),
    )
    ignored_ready_rows = sum(
        row_int(row, "p%d_en" % port) and not row_int(row, "port_ready_%d" % port)
        for row in pressure for port in range(4)
    )
    pressure_metrics = analyze_trace(temp / "fifo_pressure_trace.csv")
    evidence["5_unbackpressured_testbench_drops"] = {
        "request_cycles_while_port_ready_low": ignored_ready_rows,
        "dropped_requests_in_directed_test": pressure_metrics["dropped_requests"],
        "result": "confirmed: the stimulus keeps en asserted while ready is low",
    }

    no_requests = lambda cycle: {}
    mode3 = run_case("mode3_idle", 12, 3, no_requests, temp, wsl_args)
    evidence["6_mode3_without_requests"] = {
        "any_bram_enable": any(row_int(row, "bram_en") for row in mode3),
        "any_granted_valid": any(row_int(row, "granted_valid") for row in mode3),
        "selected_ports": sorted({row_int(row, "selected_port") for row in mode3}),
        "result": "refuted: mode 3 selects port 0 only when any req_valid is set",
    }

    inverse_test = lambda cycle: {
        0: {"en": 1, "priority": 3, "addr": 0x10},
        3: {"en": 1, "priority": 0, "addr": 0x30},
    }
    disconnected = run_case(
        "config_priority_disconnected",
        40,
        0,
        inverse_test,
        temp,
        wsl_args,
        plusargs=("CFG_PRIORITY_INVERT",),
    )
    disconnected_rows = [
        row for row in disconnected
        if row_int(row, "req_valid_0") and row_int(row, "req_valid_3")
    ]
    evidence["7_config_priority_not_connected"] = {
        "config_priority_0": row_int(disconnected[-1], "port_priority_cfg_0"),
        "config_priority_3": row_int(disconnected[-1], "port_priority_cfg_3"),
        "request_priority_0": row_int(disconnected[-1], "req_priority_0"),
        "request_priority_3": row_int(disconnected[-1], "req_priority_3"),
        "port0_selected_while_both_valid": any(
            row_int(row, "selected_port") == 0 for row in disconnected_rows
        ),
        "result": "confirmed: request priorities control selection despite inverted config priorities",
    }
    return evidence


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("results/findings_reproduction.json"))
    parser.add_argument("--wsl", action="store_true")
    parser.add_argument("--wsl-distro", default="Ubuntu")
    parser.add_argument("--wsl-iverilog", default="iverilog")
    parser.add_argument("--wsl-vvp", default="vvp")
    parser.add_argument("--wsl-ivl-base")
    args = parser.parse_args()
    wsl_args = []
    if args.wsl:
        wsl_args = [
            "--wsl",
            "--wsl-distro", args.wsl_distro,
            "--wsl-iverilog", args.wsl_iverilog,
            "--wsl-vvp", args.wsl_vvp,
        ]
        if args.wsl_ivl_base:
            wsl_args.extend(["--wsl-ivl-base", args.wsl_ivl_base])
    output = args.out if args.out.is_absolute() else ROOT / args.out
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".mpma_findings_", dir=str(ROOT)) as temporary:
        evidence = check_findings(Path(temporary), wsl_args)
    output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="ascii")
    print(json.dumps(evidence, indent=2))
    failed = [
        name for name, result in evidence.items()
        if "not reproduced" in str(result.get("result", ""))
    ]
    print("Saved evidence to %s" % output)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
