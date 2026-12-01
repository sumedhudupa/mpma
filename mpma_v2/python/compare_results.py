"""Compare RTL outputs with an independently generated Python model trace."""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path
from typing import Dict, Optional, Tuple

from model import trace_output_fields
from compare import parse_value


def load(path: Path) -> tuple[list[dict[str, str]], list[str]]:
    with path.open("r", newline="", encoding="ascii") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames:
            raise ValueError("%s has no CSV header" % path)
        missing = [name for name in ["cycle"] + trace_output_fields() if name not in reader.fieldnames]
        if missing:
            raise ValueError("%s is missing columns: %s" % (path, ", ".join(missing)))
        return list(reader), reader.fieldnames


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rtl_trace", type=Path, nargs="?", default=Path("results/trace.txt"))
    parser.add_argument("python_trace", type=Path, nargs="?", default=Path("results/python_trace.csv"))
    parser.add_argument(
        "--python-lag",
        type=int,
        default=0,
        help="number of cycles the Python trace leads the RTL trace "
             "(RTL outputs lag inputs by one cycle, Python outputs are same-cycle)",
    )
    args = parser.parse_args()
    try:
        rtl_rows, _ = load(args.rtl_trace)
        python_rows, _ = load(args.python_trace)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    # The RTL testbench captures registered outputs at negedge, so RTL row N's
    # outputs reflect inputs[N-1].  The Python model produces same-cycle
    # outputs (Python row N reflects inputs[N]).  With --python-lag N, we
    # compare RTL row k+N against Python row k, aligning the pipelines.
    lag = args.python_lag
    if lag < 0:
        parser.error("--python-lag cannot be negative")
    if len(rtl_rows) < lag:
        print("FAIL: RTL trace too short for --python-lag=%d" % lag)
        return 1
    # Compare the overlapping region: RTL[lag:] against Python[:len(python)]
    compare_rows = min(len(rtl_rows) - lag, len(python_rows))
    if compare_rows == 0:
        print("FAIL: no rows left to compare after applying --python-lag=%d" % lag)
        return 1

    rtl_subset = rtl_rows[lag : lag + compare_rows]
    python_subset = python_rows[:compare_rows]

    mismatches: Dict[str, int] = defaultdict(int)
    first: Dict[str, Tuple[int, Optional[int], Optional[int]]] = {}
    compared: Dict[str, int] = defaultdict(int)
    for index, (rtl, python) in enumerate(zip(rtl_subset, python_subset)):
        rtl_cycle = int(rtl["cycle"])
        python_cycle = int(python["cycle"])
        expected_cycle = python_cycle + lag
        if rtl_cycle != expected_cycle:
            print("FAIL: cycle index differs at row %d: RTL=%d Python=%d (expected RTL=%d)" % (
                index, rtl_cycle, python_cycle, expected_cycle
            ))
            return 1
        for signal in trace_output_fields():
            actual = parse_value(rtl[signal])
            expected = parse_value(python[signal])
            # Skip only when BOTH sides are absent/x. A value on one side and
            # nothing on the other is a real mismatch (e.g. RTL drives bram_en
            # but the Python model leaves it None/"").
            if actual is None and expected is None:
                continue
            compared[signal] += 1
            if actual != expected:
                mismatches[signal] += 1
                first.setdefault(signal, (index, expected, actual))
    for signal in sorted(first):
        row, expected, actual = first[signal]
        print("FIRST MISMATCH %-28s row=%d Python=%s RTL=%s (total=%d)" % (
            signal, row, expected, actual, mismatches[signal]
        ))
    if mismatches:
        print("FAIL: %d output signals differ across %d cycles" % (len(mismatches), len(rtl_subset)))
        return 1
    print("PASS: independent Python simulation matches RTL across %d cycles (%d output signals)" % (
        len(rtl_subset), sum(1 for signal in compared if compared[signal]),
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
