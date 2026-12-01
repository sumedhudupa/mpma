"""Plot RTL trace signals alongside cycle-aligned Python golden-model signals."""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional

from model import MemorySystem, input_fields


DEFAULT_SIGNALS = (
    "bram_en", "selected_port", "granted_valid", "memory_utilization_percent",
    "active_cycles", "total_cycles",
    *("port_ready_%d" % i for i in range(4)),
    *("req_valid_%d" % i for i in range(4)),
    *("resp_valid_%d" % i for i in range(4)),
    *("transaction_count_%d" % i for i in range(4)),
    *("avg_latency_%d" % i for i in range(4)),
)


def number(raw: str) -> Optional[int]:
    text = raw.strip().lower()
    if not text or "x" in text or "z" in text:
        return None
    return int(text, 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path, nargs="?", default=Path("results/trace.txt"))
    parser.add_argument("--out-dir", type=Path, default=Path("results/plots"))
    parser.add_argument("--signals", nargs="+", default=list(DEFAULT_SIGNALS),
                        help="trace output fields to plot (default: key scheduler and monitor signals)")
    args = parser.parse_args()
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        parser.error("plotting requires matplotlib; install it with: python -m pip install matplotlib")

    model = MemorySystem()
    cycles: List[int] = []
    rtl: Dict[str, List[Optional[int]]] = defaultdict(list)
    golden: Dict[str, List[Optional[int]]] = defaultdict(list)
    mismatch: Dict[str, int] = defaultdict(int)
    previous_inputs: Optional[Dict[str, int]] = None
    with args.trace.open("r", newline="", encoding="ascii") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames:
            parser.error("trace has no CSV header")
        missing = [key for key in input_fields() + list(args.signals) if key not in reader.fieldnames]
        if missing:
            parser.error("trace is missing columns: " + ", ".join(missing))
        for row in reader:
            current_inputs = {name: int(row[name], 0) for name in input_fields()}
            if not current_inputs["rst_n"]:
                model.async_reset()
                expected = model.outputs()
            elif previous_inputs is None:
                expected = model.outputs()
            else:
                expected = model.step(previous_inputs)
            cycles.append(int(row["cycle"], 0))
            for signal in args.signals:
                observed = number(row[signal])
                predicted = expected.get(signal)
                rtl[signal].append(observed)
                golden[signal].append(predicted)
                if observed is not None and predicted is not None and observed != predicted:
                    mismatch[signal] += 1
            previous_inputs = current_inputs

    if not cycles:
        parser.error("trace contains no data rows")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    cols = 2
    rows = (len(args.signals) + cols - 1) // cols
    fig, axes = plt.subplots(rows, cols, figsize=(15, max(4, rows * 3.1)), squeeze=False)
    for index, signal in enumerate(args.signals):
        ax = axes[index // cols][index % cols]
        ax.plot(cycles, rtl[signal], label="RTL", linewidth=1.1)
        ax.plot(cycles, golden[signal], label="Python golden model", linestyle="--", linewidth=1.0)
        ax.set_title("%s  |  mismatches: %d" % (signal, mismatch[signal]))
        ax.set_xlabel("Trace cycle")
        ax.set_ylabel("Value")
        ax.grid(True, alpha=0.25)
        ax.legend(loc="best")
    for index in range(len(args.signals), rows * cols):
        axes[index // cols][index % cols].set_visible(False)
    fig.suptitle("RTL vs Python golden model", fontsize=15)
    fig.tight_layout()
    plot_path = args.out_dir / "rtl_vs_python.png"
    fig.savefig(plot_path, dpi=160, bbox_inches="tight")
    plt.close(fig)
    summary = {
        "trace": str(args.trace), "cycles": len(cycles),
        "signals": {name: {"mismatches": mismatch[name], "compared": sum(v is not None for v in rtl[name])}
                    for name in args.signals},
        "total_mismatches": sum(mismatch.values()), "plot": str(plot_path),
    }
    (args.out_dir / "comparison_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 1 if summary["total_mismatches"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
