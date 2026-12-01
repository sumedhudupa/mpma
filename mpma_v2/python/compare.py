"""Compare a negedge RTL CSV trace with the cycle-accurate golden model."""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from model import MemorySystem, input_fields, trace_output_fields


def parse_value(raw: str) -> Optional[int]:
    text = raw.strip().lower()
    if not text or any(bit in text for bit in "xz"):
        return None
    return int(text, 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path, nargs="?", default=Path("results/trace.txt"))
    args = parser.parse_args()
    model = MemorySystem()
    first_mismatch: Dict[str, Tuple[int, Optional[int], Optional[int]]] = {}
    mismatch_counts = defaultdict(int)
    previous_inputs: Optional[Dict[str, int]] = None
    row_count = 0

    with args.trace.open("r", newline="", encoding="ascii") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames:
            parser.error("trace has no CSV header")
        missing = [field for field in input_fields() + trace_output_fields() if field not in reader.fieldnames]
        if missing:
            parser.error("trace is missing required columns: %s" % ", ".join(missing))

        for row in reader:
            row_count += 1
            actual_inputs = {name: int(row[name], 0) for name in input_fields()}
            rst_n = actual_inputs["rst_n"]
            if not rst_n:
                model.async_reset()
                expected = model.outputs()
            elif previous_inputs is None:
                expected = model.outputs()
            else:
                expected = model.step(previous_inputs)

            for signal in trace_output_fields():
                actual = parse_value(row[signal])
                wanted = expected[signal]
                # Skip only when BOTH sides are absent/x. A value on one side
                # and nothing on the other is a real mismatch.
                if actual is None and wanted is None:
                    continue
                if actual == wanted:
                    continue
                mismatch_counts[signal] += 1
                if signal not in first_mismatch:
                    first_mismatch[signal] = (row_count - 1, wanted, actual)
            previous_inputs = actual_inputs

    if row_count == 0:
        parser.error("trace contains no data rows")
    for signal in sorted(first_mismatch):
        cycle, expected, actual = first_mismatch[signal]
        print(
            "FIRST MISMATCH %-22s cycle=%d expected=%s actual=%s (total=%d)"
            % (signal, cycle, expected, actual, mismatch_counts[signal])
        )
    if first_mismatch:
        print(
            "FAIL: %d mismatching signals across %d trace rows"
            % (len(first_mismatch), row_count)
        )
        return 1
    print("PASS: zero mismatches across %d trace rows (%d signals checked)" % (
        row_count, len(trace_output_fields())
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
