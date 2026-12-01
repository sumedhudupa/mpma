"""Seeded cycle-level traffic generator for the arbiter regression."""

from __future__ import annotations

import argparse
import csv
import random
from pathlib import Path
from typing import Dict, Iterable, List, Sequence


PORT_FIELDS = ("en", "wr", "addr", "wdata", "priority", "burst_len")


def parse_four_ints(text: str, option: str) -> List[int]:
    try:
        values = [int(value, 0) for value in text.split(",")]
    except ValueError as exc:
        raise argparse.ArgumentTypeError("%s must contain four integers" % option) from exc
    if len(values) != 4:
        raise argparse.ArgumentTypeError("%s must contain four integers" % option)
    return values


def fieldnames() -> List[str]:
    names = ["cycle", "arbiter_mode"] + ["weight_%d" % i for i in range(4)]
    for port in range(4):
        names.extend("p%d_%s" % (port, name) for name in PORT_FIELDS)
    return names


def make_rows(
    seed: int,
    cycles: int,
    profile: str,
    mode: int,
    weights: Sequence[int],
    priorities: Sequence[int],
    burst_len: int,
) -> Iterable[Dict[str, int]]:
    rng = random.Random(seed)
    for cycle in range(cycles):
        row = {
            "cycle": cycle,
            "arbiter_mode": mode & 3,
        }
        for port in range(4):
            row["weight_%d" % port] = weights[port] & 0xF
            row["p%d_en" % port] = 0
            row["p%d_wr" % port] = 0
            row["p%d_addr" % port] = 0
            row["p%d_wdata" % port] = 0
            row["p%d_priority" % port] = priorities[port] & 3
            row["p%d_burst_len" % port] = burst_len & 0xF

            if profile == "random":
                request = rng.random() < 0.32
            elif profile in ("saturated", "fifo-full"):
                request = True
            elif profile == "bursty":
                window = (cycle + port * 11) % 64
                request = window < (8 + port * 3)
            else:
                raise ValueError("unknown traffic profile: %s" % profile)

            row["p%d_en" % port] = int(request)
            if request:
                row["p%d_wr" % port] = rng.randrange(2)
                row["p%d_addr" % port] = rng.randrange(1 << 10)
                row["p%d_wdata" % port] = rng.getrandbits(32)
                if profile == "bursty" and port == 2:
                    row["p%d_burst_len" % port] = burst_len & 0xF
        yield row


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--cycles", type=int, default=1000)
    parser.add_argument(
        "--profile",
        choices=("random", "saturated", "bursty", "fifo-full"),
        default="random",
    )
    parser.add_argument("--mode", type=int, choices=range(4), default=0)
    parser.add_argument("--weights", type=lambda s: parse_four_ints(s, "--weights"), default=[8, 4, 2, 1])
    parser.add_argument("--priorities", type=lambda s: parse_four_ints(s, "--priorities"), default=[0, 1, 2, 3])
    parser.add_argument("--burst-len", type=int, default=0)
    parser.add_argument("--out", type=Path, default=Path("results/stimulus.csv"))
    args = parser.parse_args()
    if args.cycles <= 0:
        parser.error("--cycles must be positive")
    if any(not 0 <= weight <= 15 for weight in args.weights):
        parser.error("weights must be in the range 0..15")
    if any(not 0 <= priority <= 3 for priority in args.priorities):
        parser.error("priorities must be in the range 0..3")
    if not 0 <= args.burst_len <= 15:
        parser.error("--burst-len must be in the range 0..15")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="", encoding="ascii") as output:
        writer = csv.DictWriter(output, fieldnames=fieldnames())
        writer.writeheader()
        writer.writerows(
            make_rows(
                args.seed,
                args.cycles,
                args.profile,
                args.mode,
                args.weights,
                args.priorities,
                args.burst_len,
            )
        )
    print("Wrote %d %s cycles to %s (seed=%d)" % (args.cycles, args.profile, args.out, args.seed))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
