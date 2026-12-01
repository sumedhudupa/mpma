"""Run the Python golden model from the input/configuration columns of an RTL trace.

Timing convention (one-cycle lag):
-----------------------------------
The RTL testbench captures registered outputs at negedge, so the trace row for
cycle N contains outputs produced from the inputs sampled at cycle N-1.
This replayer follows the same convention: row N's outputs are computed by
model.step(inputs[N-1]), matching the RTL trace exactly.  Outputs therefore lag
their corresponding inputs by one cycle; do not interpret row N's outputs as a
combinational function of row N's inputs.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Dict, Optional

from model import MemorySystem, input_fields, trace_output_fields


def _parse_input_value(raw: str) -> int:
    """Parse a trace input cell, treating x/z/empty as 0.

    RTL traces may emit 'x' or 'z' (or blank) for signals during reset or
    before they are driven.  int('x', 0) would raise ValueError; instead map
    any non-numeric cell to 0 so the replayer never crashes on an RTL trace.
    """
    text = raw.strip().lower()
    if not text or any(bit in text for bit in "xz"):
        return 0
    return int(text, 0)


def simulate_trace(source: Path, destination: Path) -> int:
    model = MemorySystem()
    previous_inputs: Optional[Dict[str, int]] = None
    count = 0
    with source.open("r", newline="", encoding="ascii") as input_stream:
        reader = csv.DictReader(input_stream)
        if not reader.fieldnames:
            raise ValueError("input trace has no CSV header")
        missing = [field for field in ["cycle"] + input_fields() if field not in reader.fieldnames]
        if missing:
            raise ValueError("input trace is missing columns: " + ", ".join(missing))
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("w", newline="", encoding="ascii") as output_stream:
            fields = ["cycle"] + input_fields() + trace_output_fields()
            writer = csv.DictWriter(output_stream, fieldnames=fields)
            writer.writeheader()
            for row in reader:
                current_inputs = {name: _parse_input_value(row[name]) for name in input_fields()}
                if not current_inputs["rst_n"]:
                    model.async_reset()
                    outputs = model.outputs()
                elif previous_inputs is None:
                    outputs = model.outputs()
                else:
                    outputs = model.step(previous_inputs)
                writer.writerow({
                    "cycle": row["cycle"],
                    **current_inputs,
                    **{name: "" if outputs[name] is None else outputs[name]
                       for name in trace_output_fields()},
                })
                previous_inputs = current_inputs
                count += 1
    if not count:
        raise ValueError("input trace contains no data rows")
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_trace", type=Path, nargs="?", default=Path("results/trace.txt"))
    parser.add_argument("--out", type=Path, default=Path("results/python_trace.csv"))
    args = parser.parse_args()
    try:
        count = simulate_trace(args.input_trace, args.out)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print("Python model simulated %d trace cycles" % count)
    print("Saved independent model outputs to %s" % args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
