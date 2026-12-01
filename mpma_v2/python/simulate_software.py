"""Run the software golden model directly from a configured stimulus CSV."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Dict, List

from metrics import MetricsAccumulator
from model import MemorySystem, trace_output_fields
from stimulus import PORT_FIELDS


def simulate(stimulus_path: Path, output_path: Path, metrics_path: Path, drain_cycles: int = 50) -> int:
    model = MemorySystem()
    metrics = MetricsAccumulator()
    count = 0
    input_names = ["p%d_%s" % (port, field) for port in range(4) for field in PORT_FIELDS]
    with stimulus_path.open("r", newline="", encoding="ascii") as source:
        reader = csv.DictReader(source)
        if not reader.fieldnames:
            raise ValueError("stimulus CSV has no header")
        required = ["cycle", "arbiter_mode"] + ["weight_%d" % i for i in range(4)] + input_names
        missing = [name for name in required if name not in reader.fieldnames]
        if missing:
            raise ValueError("stimulus is missing columns: " + ", ".join(missing))
        rows = list(reader)
    if not rows:
        raise ValueError("stimulus CSV contains no cycles")
    mode = int(rows[0]["arbiter_mode"])
    weights = [int(rows[0]["weight_%d" % i]) for i in range(4)]
    for index, row in enumerate(rows):
        if int(row["arbiter_mode"]) != mode or [int(row["weight_%d" % i]) for i in range(4)] != weights:
            raise ValueError("mode and weights must remain constant for one simulation")
    model.config.arbiter_mode = mode
    model.config.weights = weights[:]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    output_fields = ["cycle", "arbiter_mode"] + ["weight_%d" % i for i in range(4)] + input_names + trace_output_fields()
    with output_path.open("w", newline="", encoding="ascii") as destination:
        writer = csv.DictWriter(destination, fieldnames=output_fields)
        writer.writeheader()
        for row in rows:
            inputs: Dict[str, int] = {name: int(row[name]) for name in input_names}
            inputs.update({"rst_n": 1, "cfg_en": 0, "cfg_wr": 0, "cfg_addr": 0, "cfg_wdata": 0})
            outputs = model.step(inputs)
            metrics.observe(outputs, model.last_events, int(row["cycle"]))
            writer.writerow({
                "cycle": row["cycle"], "arbiter_mode": mode,
                **{"weight_%d" % i: weights[i] for i in range(4)},
                **{name: row[name] for name in input_names},
                **{name: "" if outputs[name] is None else outputs[name] for name in trace_output_fields()},
            })
            count += 1
        idle = {name: 0 for name in input_names}
        idle.update({"rst_n": 1, "cfg_en": 0, "cfg_wr": 0, "cfg_addr": 0, "cfg_wdata": 0})
        for offset in range(drain_cycles):
            outputs = model.step(idle)
            cycle = len(rows) + offset
            metrics.observe(outputs, model.last_events, cycle)
            writer.writerow({
                "cycle": cycle, "arbiter_mode": mode,
                **{"weight_%d" % i: weights[i] for i in range(4)},
                **{name: idle[name] for name in input_names},
                **{name: "" if outputs[name] is None else outputs[name] for name in trace_output_fields()},
            })
            count += 1
    metrics_path.write_text(json.dumps(metrics.report(), indent=2) + "\n", encoding="utf-8")
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stimulus", type=Path, help="configured input cycles CSV")
    parser.add_argument("--out", type=Path, default=Path("results/software/model_trace.csv"))
    parser.add_argument("--metrics", type=Path, default=Path("results/software/metrics.json"))
    parser.add_argument("--drain-cycles", type=int, default=50)
    args = parser.parse_args()
    if args.drain_cycles < 0:
        parser.error("--drain-cycles cannot be negative")
    try:
        count = simulate(args.stimulus, args.out, args.metrics, args.drain_cycles)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print("Software model simulated %d cycles; output: %s" % (count, args.out))
    print("Metrics saved to %s" % args.metrics)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
