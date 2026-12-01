"""Run seeded Icarus-vs-model regressions for all modes and traffic patterns."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import List, Tuple


PYTHON_DIR = Path(__file__).resolve().parent
ROOT = PYTHON_DIR.parent
RTL = ROOT / "mpma_v2.srcs" / "sources_1" / "new"
TESTBENCH = ROOT / "mpma_v2.srcs" / "sim_1" / "new" / "tb_dump.v"
RTL_FILES = (
    "memory_system_top.v",
    "port_if_enhanced.v",
    "scheduler_qos.v",
    "bram_ctrl.v",
    "performance_monitor.v",
    "config_registers.v",
)
PROFILES = ("random", "saturated", "bursty", "fifo-full")


def run(command: List[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        command,
        cwd=str(cwd),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )


def wsl_path(prefix: List[str], path: Path) -> str:
    """Translate a Windows path to an absolute path understood by the WSL distro."""
    converted = subprocess.run(
        prefix + ["wslpath", "-a", str(path.resolve())],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    if converted.returncode:
        detail = converted.stdout.replace("\x00", "").strip()
        raise RuntimeError("wslpath could not convert %s:\n%s" % (path, detail))
    return converted.stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--cycles", type=int, default=1000)
    parser.add_argument("--seed-start", type=int, default=1)
    parser.add_argument("--wsl", action="store_true", help="run Icarus from WSL")
    parser.add_argument("--wsl-distro", default="Ubuntu")
    parser.add_argument("--wsl-iverilog", default="iverilog")
    parser.add_argument("--wsl-vvp", default="vvp")
    parser.add_argument("--wsl-ivl-base", help="optional Icarus helper directory for a local WSL install")
    parser.add_argument("--stimulus-file", type=Path, help="run one existing stimulus CSV")
    parser.add_argument("--trace-out", type=Path, help="preserve the trace at this path")
    parser.add_argument("--rtl-only", action="store_true", help="run RTL without invoking the Python comparator")
    parser.add_argument("--plusarg", action="append", default=[], help="extra Verilog plusarg for the dump testbench")
    args = parser.parse_args()
    if args.seeds <= 0 or args.cycles <= 0:
        parser.error("--seeds and --cycles must be positive")

    if args.wsl:
        wsl = shutil.which("wsl")
        if not wsl:
            print("WSL is not available on PATH.", file=sys.stderr)
            return 2
        prefix = [wsl, "-d", args.wsl_distro, "--exec"]
        iverilog = args.wsl_iverilog
        vvp = args.wsl_vvp
        try:
            wsl_path(prefix, ROOT)
        except RuntimeError as error:
            print(str(error), file=sys.stderr)
            return 2
    else:
        prefix = []
        iverilog = shutil.which("iverilog")
        vvp = shutil.which("vvp")
        if not iverilog or not vvp:
            print(
                "Icarus Verilog is required (both iverilog and vvp must be on PATH). "
                "Use --wsl to run an installed WSL copy.",
                file=sys.stderr,
            )
            return 2

    if args.stimulus_file:
        cases = [(args.seed_start, -1, "custom")]
    else:
        cases = [
            (args.seed_start + seed_offset, mode, profile)
            for seed_offset in range(args.seeds)
            for mode in range(4)
            for profile in PROFILES
        ]
    results = []
    with tempfile.TemporaryDirectory(prefix=".mpma_regression_", dir=str(ROOT)) as temporary:
        temp = Path(temporary)
        image = temp / "tb_dump.vvp"
        compile_command = prefix + [iverilog]
        if args.wsl_ivl_base and args.wsl:
            compile_command.extend(["-B", args.wsl_ivl_base])
        compile_command.extend([
            "-g2012",
            "-s",
            "tb_memory_system",
            "-o",
            wsl_path(prefix, image) if args.wsl else str(image),
        ])
        compile_command += [
            wsl_path(prefix, RTL / name) if args.wsl else str(RTL / name)
            for name in RTL_FILES
        ]
        compile_command.append(wsl_path(prefix, TESTBENCH) if args.wsl else str(TESTBENCH))
        compiled = run(compile_command, ROOT)
        if compiled.returncode:
            print(compiled.stdout, file=sys.stderr)
            print("Icarus compilation failed.", file=sys.stderr)
            return compiled.returncode

        for seed, mode, profile in cases:
            stimulus = args.stimulus_file.resolve() if args.stimulus_file else temp / "stimulus.csv"
            trace = args.trace_out.resolve() if args.trace_out else temp / "trace.csv"
            if not args.stimulus_file:
                generate = run(
                    [
                        sys.executable,
                        str(PYTHON_DIR / "stimulus.py"),
                        "--seed",
                        str(seed),
                        "--cycles",
                        str(args.cycles),
                        "--profile",
                        profile,
                        "--mode",
                        str(mode),
                        "--out",
                        str(stimulus),
                    ],
                    ROOT,
                )
                if generate.returncode:
                    print(generate.stdout, file=sys.stderr)
                    return generate.returncode
            if args.wsl:
                stimulus_arg = wsl_path(prefix, stimulus)
                trace_arg = wsl_path(prefix, trace)
                image_arg = wsl_path(prefix, image)
            else:
                stimulus_arg, trace_arg, image_arg = str(stimulus), str(trace), str(image)
            simulation = run(
                prefix + [
                    vvp,
                    image_arg,
                    "+STIMULUS=" + stimulus_arg,
                    "+TRACE=" + trace_arg,
                    "+NO_VCD",
                ] + ["+" + value.lstrip("+") for value in args.plusarg],
                ROOT,
            )
            if simulation.returncode:
                print(simulation.stdout, file=sys.stderr)
                results.append((seed, mode, profile, False, "RTL run failed"))
                continue
            if args.rtl_only:
                results.append((seed, mode, profile, True, "RTL simulation complete"))
                continue
            comparison = run(
                [sys.executable, str(PYTHON_DIR / "compare.py"), str(trace)],
                ROOT,
            )
            passed = comparison.returncode == 0
            detail = "PASS" if passed else comparison.stdout.strip().replace("\n", "; ")
            results.append((seed, mode, profile, passed, detail))

    print("seed  mode  profile    result")
    for seed, mode, profile, passed, detail in results:
        mode_label = "-" if mode < 0 else str(mode)
        print("%4d  %4s  %-10s %s" % (seed, mode_label, profile, detail))
    failures = sum(not result[3] for result in results)
    print("%d/%d regressions passed" % (len(results) - failures, len(results)))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
