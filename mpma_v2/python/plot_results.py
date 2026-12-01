"""Create direct comparative plots from saved RTL and Python output traces."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Dict, List


def read_trace(path: Path) -> List[dict]:
    with path.open("r", newline="", encoding="ascii") as stream:
        return list(csv.DictReader(stream))


def number(row: dict, key: str) -> float:
    value = row.get(key, "").strip()
    return float(value) if value else float("nan")


def metric(report: dict, port: int, name: str, default: float = 0.0) -> float:
    value = report["ports"][port].get(name)
    return default if value is None else float(value)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rtl_trace", type=Path)
    parser.add_argument("python_trace", type=Path)
    parser.add_argument("rtl_metrics", type=Path)
    parser.add_argument("python_metrics", type=Path)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        parser.error("plotting requires matplotlib; install it with: python -m pip install matplotlib")

    rtl = read_trace(args.rtl_trace)
    software = read_trace(args.python_trace)
    if not rtl or not software:
        parser.error("both result traces must contain data rows")
    rtl_metrics = json.loads(args.rtl_metrics.read_text(encoding="utf-8"))
    python_metrics = json.loads(args.python_metrics.read_text(encoding="utf-8"))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    colors = ("#2563eb", "#f97316", "#16a34a", "#9333ea")

    fig, axes = plt.subplots(3, 1, figsize=(13, 11), sharex=True)
    for label, rows, style in (("RTL", rtl, "-"), ("Python model", software, "--")):
        x = [int(row["cycle"]) for row in rows]
        axes[0].step(x, [number(row, "selected_port") for row in rows], where="post", label=label, linestyle=style)
        axes[1].step(x, [number(row, "bram_en") for row in rows], where="post", label=label, linestyle=style)
        axes[2].plot(x, [number(row, "memory_utilization_percent") for row in rows], label=label, linestyle=style)
    axes[0].set_ylabel("Selected port")
    axes[0].set_yticks(range(4), ["P0", "P1", "P2", "P3"])
    axes[1].set_ylabel("BRAM enable")
    axes[2].set_ylabel("Memory utilization (%)")
    axes[2].set_xlabel("Cycle")
    for ax in axes:
        ax.grid(True, alpha=0.25)
        ax.legend(loc="best")
    fig.suptitle("Cycle-by-cycle RTL and Python simulation outputs")
    fig.tight_layout()
    signal_path = args.out_dir / "signal_comparison.png"
    fig.savefig(signal_path, dpi=160, bbox_inches="tight")
    plt.close(fig)

    labels = ["P0", "P1", "P2", "P3"]
    xloc = list(range(4))
    width = 0.36
    fig, axes = plt.subplots(1, 3, figsize=(16, 5))
    comparisons = (
        ("distinct_serviced", "Distinct requests serviced"),
        ("mean_latency", "Mean latency (cycles)"),
        ("dropped_requests", "Dropped requests"),
    )
    for ax, (field, title) in zip(axes, comparisons):
        rtl_values = [metric(rtl_metrics, port, field) for port in range(4)]
        python_values = [metric(python_metrics, port, field) for port in range(4)]
        ax.bar([i - width / 2 for i in xloc], rtl_values, width, label="RTL", color=colors[0])
        ax.bar([i + width / 2 for i in xloc], python_values, width, label="Python model", color=colors[1])
        ax.set_title(title)
        ax.set_xticks(xloc, labels)
        ax.grid(axis="y", alpha=0.25)
        ax.legend()
    fig.suptitle("Per-port performance comparison")
    fig.tight_layout()
    performance_path = args.out_dir / "performance_comparison.png"
    fig.savefig(performance_path, dpi=160, bbox_inches="tight")
    plt.close(fig)

    summary: Dict[str, object] = {
        "rtl_cycles": len(rtl), "python_cycles": len(software),
        "signal_plot": str(signal_path), "performance_plot": str(performance_path),
        "metrics": {
            "rtl": {"utilization": rtl_metrics["memory_utilization"],
                    "throughput": rtl_metrics["aggregate_throughput_per_cycle"]},
            "python": {"utilization": python_metrics["memory_utilization"],
                       "throughput": python_metrics["aggregate_throughput_per_cycle"]},
        },
    }
    (args.out_dir / "plot_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
