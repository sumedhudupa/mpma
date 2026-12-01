"""Trace-derived latency, throughput, duplicate-grant, and power-proxy metrics."""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Sequence

from model import MemorySystem, input_fields


def value(row: Mapping[str, str], name: str) -> Optional[int]:
    text = row[name].strip().lower()
    if not text or any(bit in text for bit in "xz"):
        return None
    return int(text, 0)


class MetricsAccumulator:
    def __init__(
        self,
        handover_weight: float = 1.0,
        toggle_weight: float = 1.0,
        active_weight: float = 1.0,
    ) -> None:
        self.weights = (handover_weight, toggle_weight, active_weight)
        self.cycles = 0
        self.accesses = 0
        self.unique_serviced = [0] * 4
        self.accesses_per_port = [0] * 4
        self.dropped = [0] * 4
        self.duplicates = 0
        self.latencies: List[List[int]] = [[] for _ in range(4)]
        self.accepted_at: Dict[int, tuple] = {}
        self.serviced_ids = set()
        self.handovers = 0
        self.hamming_toggles = 0
        self.previous_access: Optional[tuple] = None

    def reset_pending(self) -> None:
        self.accepted_at.clear()

    def observe(
        self,
        outputs: Mapping[str, Optional[int]],
        events: Mapping[str, object],
        cycle: int,
    ) -> None:
        self.cycles += 1
        for item in events.get("accepted", []):
            entry = item["entry_id"]
            self.accepted_at[entry] = (item["port"], cycle)
        for port in events.get("dropped", []):
            self.dropped[port] += 1

        access = events.get("access")
        if access:
            self.accesses += 1
            port = access["port"]
            if port is not None:
                self.accesses_per_port[port] += 1
            entry = access["entry_id"]
            if entry is not None:
                if entry in self.serviced_ids:
                    self.duplicates += 1
                else:
                    self.serviced_ids.add(entry)
                    accepted = self.accepted_at.pop(entry, None)
                    if accepted is not None:
                        accepted_port, accepted_cycle = accepted
                        self.unique_serviced[accepted_port] += 1
                        self.latencies[accepted_port].append(max(0, cycle - accepted_cycle))

        en = outputs.get("bram_en")
        port = outputs.get("selected_port")
        addr = outputs.get("bram_addr")
        data = outputs.get("bram_wdata")
        if en and port is not None:
            current = (port, addr, data)
            if self.previous_access is not None:
                old_port, old_addr, old_data = self.previous_access
                if old_port != port:
                    self.handovers += 1
                if old_addr is not None and addr is not None:
                    self.hamming_toggles += bin((old_addr ^ addr) & 0x3FF).count("1")
                if old_data is not None and data is not None:
                    self.hamming_toggles += bin((old_data ^ data) & 0xFFFFFFFF).count("1")
            self.previous_access = current

    def report(self) -> Dict[str, object]:
        ratio = float(self.accesses) / self.cycles if self.cycles else 0.0
        components = {
            "port_handover_count": self.handovers,
            "bram_addr_wdata_hamming_toggles": self.hamming_toggles,
            "active_cycle_ratio": ratio,
        }
        power_total = (
            self.weights[0] * self.handovers
            + self.weights[1] * self.hamming_toggles
            + self.weights[2] * ratio
        )
        ports = []
        total_latency_samples = sum(len(latencies) for latencies in self.latencies)
        aggregate_unique = sum(self.unique_serviced)
        for port, latencies in enumerate(self.latencies):
            ordered = sorted(latencies)
            p95 = (
                ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]
                if ordered
                else None
            )
            ports.append({
                "port": port,
                "mean_latency": sum(latencies) / len(latencies) if latencies else None,
                "p95_latency": p95,
                "max_latency": max(latencies) if latencies else None,
                "distinct_serviced": self.unique_serviced[port],
                "throughput_per_cycle": self.unique_serviced[port] / self.cycles if self.cycles else 0.0,
                "physical_accesses": self.accesses_per_port[port],
                "dropped_requests": self.dropped[port],
                "unserved_accepted": sum(
                    1 for accepted_port, _ in self.accepted_at.values()
                    if accepted_port == port
                ),
            })
        return {
            "cycles": self.cycles,
            "physical_accesses": self.accesses,
            "memory_utilization": ratio,
            "aggregate_distinct_serviced": aggregate_unique,
            "aggregate_throughput_per_cycle": aggregate_unique / self.cycles if self.cycles else 0.0,
            "duplicate_grants": self.duplicates,
            "latency_sample_count": total_latency_samples,
            "dropped_requests": sum(self.dropped),
            "power_components": components,
            "power_weights": {
                "handover": self.weights[0],
                "toggle": self.weights[1],
                "active_ratio": self.weights[2],
            },
            "weighted_power_proxy": power_total,
            "ports": ports,
        }


def analyze_trace(
    path: Path,
    handover_weight: float = 1.0,
    toggle_weight: float = 1.0,
    active_weight: float = 1.0,
) -> Dict[str, object]:
    model = MemorySystem()
    metrics = MetricsAccumulator(handover_weight, toggle_weight, active_weight)
    previous_inputs: Optional[Dict[str, int]] = None
    row_count = 0
    with path.open("r", newline="", encoding="ascii") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames:
            raise ValueError("trace has no CSV header")
        missing = [field for field in input_fields() if field not in reader.fieldnames]
        required_outputs = (
            "bram_en", "selected_port", "bram_addr", "bram_wdata"
        )
        missing.extend(field for field in required_outputs if field not in reader.fieldnames)
        if missing:
            raise ValueError("trace is missing columns: %s" % ", ".join(missing))

        for cycle, row in enumerate(reader):
            row_count += 1
            current_inputs = {name: int(row[name], 0) for name in input_fields()}
            if not current_inputs["rst_n"]:
                model.async_reset()
                metrics.reset_pending()
                previous_inputs = current_inputs
                continue
            if previous_inputs is None:
                outputs = model.outputs()
                events = {}
            else:
                outputs = model.step(previous_inputs)
                events = model.last_events
            actual_outputs = {
                name: value(row, name)
                for name in required_outputs + ("bram_wr",)
            }
            actual_outputs["selected_port"] = value(row, "selected_port")
            metrics.observe(actual_outputs, events, cycle)
            previous_inputs = current_inputs
    if row_count == 0:
        raise ValueError("trace contains no data rows")
    return metrics.report()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path, nargs="?", default=Path("results/trace.txt"))
    parser.add_argument("--handover-weight", type=float, default=1.0)
    parser.add_argument("--toggle-weight", type=float, default=1.0)
    parser.add_argument("--active-weight", type=float, default=1.0)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = analyze_trace(
        args.trace,
        args.handover_weight,
        args.toggle_weight,
        args.active_weight,
    )
    rendered = json.dumps(report, indent=2)
    if args.out:
        args.out.write_text(rendered + "\n", encoding="ascii")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
