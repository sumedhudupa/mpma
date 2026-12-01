"""Cycle-accurate reference model for the four-port MPMA RTL."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Mapping, Optional, Sequence, Tuple


ADDR_MASK = (1 << 10) - 1
DATA_MASK = (1 << 32) - 1
PTR_MASK = (1 << 4) - 1
COUNTER_MASK = (1 << 32) - 1


@dataclass(frozen=True)
class QuirkFlags:
    """RTL behaviors that can be disabled when evaluating a corrected design."""

    registered_priority_boost: bool = True
    current_sel_response_routing: bool = True
    burst_length_is_extra_beats: bool = True
    weighted_credit_wrap: bool = True
    config_priorities_disconnected: bool = True
    priority_ties_choose_highest_port: bool = True
    weighted_ties_choose_lowest_port: bool = True
    undefined_mode_falls_back_to_port0: bool = True


@dataclass
class PortRequest:
    port: int
    entry_id: int
    addr: int
    wdata: int
    wr: int
    priority: int
    burst_len: int


class PortIF:
    """Eight-entry FIFO and registered request/response interface."""

    def __init__(self) -> None:
        self.fifo: List[Optional[PortRequest]] = [None] * 8
        self.wr_ptr = 0
        self.rd_ptr = 0
        self.req_valid = 0
        self.req_wr = 0
        self.req_addr = 0
        self.req_wdata = 0
        self.req_priority = 0
        self.req_burst_len = 0
        self.req_entry_id: Optional[int] = None
        self.port_ready = 1
        self.port_rdata = 0

    @property
    def full(self) -> bool:
        return (
            ((self.wr_ptr >> 3) & 1) != ((self.rd_ptr >> 3) & 1)
            and (self.wr_ptr & 7) == (self.rd_ptr & 7)
        )

    @property
    def empty(self) -> bool:
        return self.wr_ptr == self.rd_ptr

    def reset(self) -> None:
        self.wr_ptr = 0
        self.rd_ptr = 0
        self.req_valid = 0
        self.req_wr = 0
        self.req_addr = 0
        self.req_wdata = 0
        self.req_priority = 0
        self.req_burst_len = 0
        self.req_entry_id = None
        self.port_ready = 1
        self.port_rdata = 0

    def edge(
        self,
        port: int,
        inputs: Mapping[str, int],
        req_ready: int,
        resp_valid: int,
        resp_rdata: int,
        entry_id: int,
    ) -> Tuple[Optional[PortRequest], bool]:
        old_empty = self.empty
        old_full = self.full
        old_head = self.fifo[self.rd_ptr & 7] if not old_empty else None
        accepted: Optional[PortRequest] = None
        dropped = bool(inputs["en"] and old_full)

        if inputs["en"] and not old_full:
            accepted = PortRequest(
                port=port,
                entry_id=entry_id,
                addr=inputs["addr"] & ADDR_MASK,
                wdata=inputs["wdata"] & DATA_MASK,
                wr=inputs["wr"] & 1,
                priority=inputs["priority"] & 3,
                burst_len=inputs["burst_len"] & 0xF,
            )
            self.fifo[self.wr_ptr & 7] = accepted
            self.wr_ptr = (self.wr_ptr + 1) & PTR_MASK

        if req_ready and not old_empty:
            self.rd_ptr = (self.rd_ptr + 1) & PTR_MASK

        self.port_ready = int(not old_full)
        if not old_empty:
            if old_head is None:
                raise RuntimeError("non-empty FIFO head has no stored request")
            self.req_valid = 1
            self.req_wr = old_head.wr
            self.req_addr = old_head.addr
            self.req_wdata = old_head.wdata
            self.req_priority = old_head.priority
            self.req_burst_len = old_head.burst_len
            self.req_entry_id = old_head.entry_id
        else:
            self.req_valid = 0

        if resp_valid:
            self.port_rdata = resp_rdata & DATA_MASK
        return accepted, dropped


class Scheduler:
    """Combinational arbitration and registered scheduler outputs/state."""

    def __init__(self, flags: QuirkFlags) -> None:
        self.flags = flags
        self.reset()

    def reset(self) -> None:
        self.wait_cycles = [0] * 4
        self.boosted_priority = [0] * 4
        self.rr_last_grant = 0
        self.weight_credits = [0] * 4
        self.in_burst = 0
        self.burst_count = 0
        self.burst_master = 0
        self.burst_addr = 0
        self.bram_en = 0
        self.bram_wr: Optional[int] = None
        self.bram_addr: Optional[int] = None
        self.bram_wdata: Optional[int] = None
        self.resp_valid = [0] * 4
        self.resp_rdata = [0] * 4
        self.req_ready = [0] * 4
        self.selected_port = 0
        self.granted_valid = 0
        self.grant_entry_id: Optional[int] = None

    def choose(
        self,
        ports: Sequence[PortIF],
        mode: int,
        weights: Sequence[int],
        config_priorities: Optional[Sequence[int]] = None,
    ) -> Tuple[int, int, List[int]]:
        valid = [p.req_valid for p in ports]
        conflict = [int(sum(valid) > 1 and bool(v)) for v in valid]

        raw_priority = [
            p.req_priority
            if self.flags.config_priorities_disconnected or config_priorities is None
            else config_priorities[i]
            for i, p in enumerate(ports)
        ]
        priority = (
            self.boosted_priority[:]
            if self.flags.registered_priority_boost
            else raw_priority
        )
        priority_sel = 3
        for i in range(3):
            if self.flags.priority_ties_choose_highest_port:
                beats = lambda left, right: left > right
            else:
                beats = lambda left, right: left >= right
            if valid[i] and all(
                not valid[j] or beats(priority[i], priority[j])
                for j in range(i + 1, 4)
            ):
                priority_sel = i
                break

        rr_sel = self.rr_last_grant
        for offset in range(1, 5):
            candidate = (self.rr_last_grant + offset) & 3
            if valid[candidate]:
                rr_sel = candidate
                break

        weighted_sel = 0
        for i in range(4):
            beats = (
                (lambda left, right: left >= right)
                if self.flags.weighted_ties_choose_lowest_port
                else (lambda left, right: left > right)
            )
            if valid[i] and all(
                not valid[j] or beats(self.weight_credits[i], self.weight_credits[j])
                for j in range(i + 1, 4)
            ):
                weighted_sel = i
                break

        if self.in_burst:
            sel, sel_valid = self.burst_master, 1
        elif any(valid):
            if mode == 0:
                sel = priority_sel
            elif mode == 1:
                sel = rr_sel
            elif mode == 2:
                sel = weighted_sel
            elif self.flags.undefined_mode_falls_back_to_port0:
                sel = 0
            else:
                sel, sel_valid = 0, 0
                return sel, sel_valid, conflict
            sel_valid = 1
        else:
            sel, sel_valid = 0, 0
        return sel, sel_valid, conflict

    def edge(
        self,
        ports: Sequence[PortIF],
        mode: int,
        weights: Sequence[int],
        sel: int,
        sel_valid: int,
        bram_rdata: int,
        config_priorities: Sequence[int],
    ) -> None:
        old_bram_en = self.bram_en
        old_in_burst = self.in_burst
        old_burst_count = self.burst_count
        selected = ports[sel]
        selected_addr = selected.req_addr & ADDR_MASK
        selected_wdata = selected.req_wdata & DATA_MASK
        selected_wr = selected.req_wr
        selected_burst_len = selected.req_burst_len
        old_burst_addr = self.burst_addr
        raw_priority = [
            port.req_priority
            if self.flags.config_priorities_disconnected
            else config_priorities[i]
            for i, port in enumerate(ports)
        ]

        next_wait = self.wait_cycles[:]
        next_boosted = self.boosted_priority[:]
        for i, port in enumerate(ports):
            if port.req_valid and sel != i:
                next_wait[i] = (self.wait_cycles[i] + 1) & 0xFFFF
                if self.wait_cycles[i] > 30:
                    next_boosted[i] = 3
                else:
                    next_boosted[i] = raw_priority[i]
            else:
                next_wait[i] = 0
                next_boosted[i] = raw_priority[i]
        self.wait_cycles = next_wait
        self.boosted_priority = next_boosted

        if mode == 2:
            new_credits = []
            for i in range(4):
                cost = 16 if sel_valid and sel == i else 0
                credit = self.weight_credits[i] + (weights[i] & 0xF) - cost
                if self.flags.weighted_credit_wrap:
                    credit &= 0xFF
                new_credits.append(credit)
            self.weight_credits = new_credits

        if old_in_burst:
            self.burst_count = (old_burst_count - 1) & 0xF
            self.burst_addr = (self.burst_addr + 1) & ADDR_MASK
            if old_burst_count == 1:
                self.in_burst = 0
        elif sel_valid and selected_burst_len > 0:
            count = selected_burst_len
            if not self.flags.burst_length_is_extra_beats:
                count = max(0, count - 1)
            if count > 0:
                self.in_burst = 1
                self.burst_count = count & 0xF
                self.burst_master = sel
                self.burst_addr = (selected_addr + 1) & ADDR_MASK

        self.bram_en = int(bool(sel_valid))
        if sel_valid:
            self.bram_wr = selected_wr
            self.bram_addr = old_burst_addr if old_in_burst else selected_addr
            self.bram_wdata = selected_wdata

        response_port = sel if self.flags.current_sel_response_routing else self.selected_port
        if old_bram_en:
            self.resp_valid = [int(i == response_port) for i in range(4)]
            self.req_ready = [int(i == response_port) for i in range(4)]
        else:
            self.resp_valid = [0] * 4
            self.req_ready = [0] * 4
        self.resp_rdata = [bram_rdata & DATA_MASK] * 4

        if sel_valid and mode == 1:
            self.rr_last_grant = sel
        self.granted_valid = int(bool(sel_valid))
        self.selected_port = sel
        self.grant_entry_id = selected.req_entry_id if sel_valid else None


class BRAM:
    """1024-word synchronous, read-before-write block RAM."""

    def __init__(self) -> None:
        self.memory: List[Optional[int]] = [None] * 1024
        self.rdata: Optional[int] = None

    def edge(
        self,
        en: int,
        wr: Optional[int],
        addr: Optional[int],
        wdata: Optional[int],
    ) -> None:
        if en:
            if addr is None:
                raise RuntimeError("BRAM enabled before its address is known")
            old_data = self.memory[addr & ADDR_MASK]
            if wr and wdata is not None:
                self.memory[addr & ADDR_MASK] = wdata & DATA_MASK
            self.rdata = old_data


class PerfMonitor:
    """The RTL monitor, including its single-pending-request and lag quirks."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.total_cycles = 0
        self.active_cycles = 0
        self.cycle_count = 0
        self.memory_utilization_percent = 0
        self.transaction_count = [0] * 4
        self.total_latency = [0] * 4
        self.avg_latency = [0] * 4
        self.conflict_count = [0] * 4
        self.stall_cycles = [0] * 4
        self.request_timestamp = [0] * 4
        self.request_pending = [0] * 4

    def edge(
        self,
        reset_counters: int,
        req_valid: Sequence[int],
        req_accepted: Sequence[int],
        resp_valid: Sequence[int],
        conflict_flag: Sequence[int],
        granted_valid: int,
    ) -> None:
        if reset_counters:
            self.reset()
            return

        old_total = self.total_cycles
        old_active = self.active_cycles
        old_cycle = self.cycle_count
        old_transaction_count = self.transaction_count[:]
        old_total_latency = self.total_latency[:]
        old_pending = self.request_pending[:]
        old_timestamps = self.request_timestamp[:]

        self.cycle_count = (old_cycle + 1) & COUNTER_MASK
        self.total_cycles = (old_total + 1) & COUNTER_MASK
        if granted_valid:
            self.active_cycles = (old_active + 1) & COUNTER_MASK

        for i in range(4):
            if req_valid[i] and not old_pending[i]:
                self.request_timestamp[i] = old_cycle
                self.request_pending[i] = 1
            if resp_valid[i] and old_pending[i]:
                self.transaction_count[i] = (old_transaction_count[i] + 1) & COUNTER_MASK
                delta = (old_cycle - old_timestamps[i]) & COUNTER_MASK
                self.total_latency[i] = (old_total_latency[i] + delta) & COUNTER_MASK
                self.request_pending[i] = 0
            if conflict_flag[i]:
                self.conflict_count[i] = (self.conflict_count[i] + 1) & COUNTER_MASK
            if req_valid[i] and not req_accepted[i]:
                self.stall_cycles[i] = (self.stall_cycles[i] + 1) & COUNTER_MASK
            if old_transaction_count[i] > 0:
                self.avg_latency[i] = old_total_latency[i] // old_transaction_count[i]

        if old_total > 0:
            product = (old_active * 100) & COUNTER_MASK
            self.memory_utilization_percent = product // old_total


class ConfigRegs:
    """Configuration register bank at base address 0x300."""

    BASE_ADDR = 0x300

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.arbiter_mode = 0
        self.weights = [1, 1, 1, 1]
        self.priorities = [0, 1, 2, 3]
        self.reset_counters = 0

    def edge(self, inputs: Mapping[str, int]) -> None:
        self.reset_counters = 0
        if not inputs.get("cfg_en", 0) or not inputs.get("cfg_wr", 0):
            return
        addr = inputs.get("cfg_addr", 0) & ADDR_MASK
        if not self.BASE_ADDR <= addr < self.BASE_ADDR + 0x80:
            return
        offset = (addr - self.BASE_ADDR) & ADDR_MASK
        data = inputs.get("cfg_wdata", 0) & DATA_MASK
        if offset == 0x00:
            self.arbiter_mode = data & 3
        elif offset in (0x04, 0x08, 0x0C, 0x10):
            self.priorities[(offset - 0x04) // 4] = data & 3
        elif offset in (0x14, 0x18, 0x1C, 0x20):
            self.weights[(offset - 0x14) // 4] = data & 0xF
        elif offset == 0x24:
            self.reset_counters = data & 1


class MemorySystem:
    """Top-level synchronous model. Inputs are sampled at a rising edge."""

    def __init__(self, flags: Optional[QuirkFlags] = None) -> None:
        self.flags = flags or QuirkFlags()
        self.ports = [PortIF() for _ in range(4)]
        self.scheduler = Scheduler(self.flags)
        self.bram = BRAM()
        self.monitor = PerfMonitor()
        self.config = ConfigRegs()
        self.edge_count = 0
        self.entry_serial = 0
        self.last_events: Dict[str, object] = {}

    def async_reset(self) -> None:
        for port in self.ports:
            port.reset()
        self.scheduler.reset()
        self.monitor.reset()
        self.config.reset()
        self.last_events = {}

    def _port_inputs(self, inputs: Mapping[str, int], i: int) -> Dict[str, int]:
        prefix = "p%d_" % i
        return {
            "en": int(inputs.get(prefix + "en", 0)),
            "wr": int(inputs.get(prefix + "wr", 0)),
            "addr": int(inputs.get(prefix + "addr", 0)),
            "wdata": int(inputs.get(prefix + "wdata", 0)),
            "priority": int(inputs.get(prefix + "priority", 0)),
            "burst_len": int(inputs.get(prefix + "burst_len", 0)),
        }

    def outputs(self) -> Dict[str, Optional[int]]:
        result: Dict[str, Optional[int]] = {
            "bram_en": self.scheduler.bram_en,
            "bram_wr": self.scheduler.bram_wr,
            "bram_addr": self.scheduler.bram_addr,
            "bram_wdata": self.scheduler.bram_wdata,
            "selected_port": self.scheduler.selected_port,
            "granted_valid": self.scheduler.granted_valid,
            "arbiter_mode": self.config.arbiter_mode,
        }
        for i in range(4):
            port = self.ports[i]
            result.update({
                "port_ready_%d" % i: port.port_ready,
                "req_valid_%d" % i: port.req_valid,
                "req_wr_%d" % i: port.req_wr,
                "req_addr_%d" % i: port.req_addr,
                "req_wdata_%d" % i: port.req_wdata,
                "req_priority_%d" % i: port.req_priority,
                "req_burst_len_%d" % i: port.req_burst_len,
                "resp_valid_%d" % i: self.scheduler.resp_valid[i],
                "req_ready_%d" % i: self.scheduler.req_ready[i],
                "port_weight_%d" % i: self.config.weights[i],
                "port_priority_cfg_%d" % i: self.config.priorities[i],
            })
        valid = [p.req_valid for p in self.ports]
        conflicts = [int(sum(valid) > 1 and bool(v)) for v in valid]
        for i in range(4):
            result["conflict_flag_%d" % i] = conflicts[i]
        result.update({
            "total_cycles": self.monitor.total_cycles,
            "active_cycles": self.monitor.active_cycles,
            "memory_utilization_percent": self.monitor.memory_utilization_percent,
        })
        for i in range(4):
            result["transaction_count_%d" % i] = self.monitor.transaction_count[i]
            result["avg_latency_%d" % i] = self.monitor.avg_latency[i]
            result["conflict_count_%d" % i] = self.monitor.conflict_count[i]
            result["stall_cycles_%d" % i] = self.monitor.stall_cycles[i]
        return result

    def step(self, inputs: Mapping[str, int]) -> Dict[str, Optional[int]]:
        """Advance one rising edge, committing all nonblocking updates together."""
        self.edge_count += 1
        if not int(inputs.get("rst_n", 1)):
            self.async_reset()
            return self.outputs()

        req_valid = [p.req_valid for p in self.ports]
        req_accepted = self.scheduler.req_ready[:]
        resp_valid = self.scheduler.resp_valid[:]
        resp_rdata = self.scheduler.resp_rdata[:]
        sel, sel_valid, conflict = self.scheduler.choose(
            self.ports,
            self.config.arbiter_mode,
            self.config.weights,
            self.config.priorities,
        )

        old_bram_en = self.scheduler.bram_en
        old_bram_wr = self.scheduler.bram_wr
        old_bram_addr = self.scheduler.bram_addr
        old_bram_wdata = self.scheduler.bram_wdata
        old_bram_rdata = self.bram.rdata
        old_grant_port = self.scheduler.selected_port
        old_grant_id = self.scheduler.grant_entry_id
        access_event = None
        if old_bram_en:
            access_event = {
                "port": old_grant_port,
                "entry_id": old_grant_id,
                "addr": old_bram_addr,
                "wdata": old_bram_wdata,
                "wr": old_bram_wr,
            }

        selected_id = self.ports[sel].req_entry_id if sel_valid else None
        self.monitor.edge(
            self.config.reset_counters,
            req_valid,
            req_accepted,
            resp_valid,
            conflict,
            self.scheduler.granted_valid,
        )
        self.bram.edge(old_bram_en, old_bram_wr, old_bram_addr, old_bram_wdata)

        old_rdata = 0 if old_bram_rdata is None else old_bram_rdata
        self.scheduler.edge(
            self.ports,
            self.config.arbiter_mode,
            self.config.weights,
            sel,
            sel_valid,
            old_rdata,
            self.config.priorities,
        )
        self.config.edge(inputs)

        accepted_events = []
        dropped_events = []
        for i, port in enumerate(self.ports):
            self.entry_serial += 1
            accepted, dropped = port.edge(
                i,
                self._port_inputs(inputs, i),
                req_ready=req_accepted[i],
                resp_valid=resp_valid[i],
                resp_rdata=resp_rdata[i],
                entry_id=self.entry_serial,
            )
            if accepted is not None:
                accepted_events.append({"port": i, "entry_id": accepted.entry_id})
            if dropped:
                dropped_events.append(i)
        self.last_events = {
            "accepted": accepted_events,
            "dropped": dropped_events,
            "access": access_event,
            "grant_entry_id": selected_id,
        }
        return self.outputs()


def input_fields() -> List[str]:
    fields = ["rst_n"]
    for i in range(4):
        fields.extend(
            "p%d_%s" % (i, name)
            for name in ("en", "wr", "addr", "wdata", "priority", "burst_len")
        )
    fields.extend(("cfg_en", "cfg_wr", "cfg_addr", "cfg_wdata"))
    return fields


def trace_output_fields() -> List[str]:
    fields = [
        "arbiter_mode",
        "bram_en",
        "bram_wr",
        "bram_addr",
        "bram_wdata",
        "selected_port",
        "granted_valid",
    ]
    fields.extend("port_priority_cfg_%d" % i for i in range(4))
    for i in range(4):
        fields.extend(
            (
                "port_weight_%d" % i,
                "port_ready_%d" % i,
                "req_valid_%d" % i,
                "req_wr_%d" % i,
                "req_addr_%d" % i,
                "req_wdata_%d" % i,
                "req_priority_%d" % i,
                "req_burst_len_%d" % i,
                "resp_valid_%d" % i,
                "req_ready_%d" % i,
            )
        )
    fields.extend(("total_cycles", "active_cycles"))
    for metric in ("transaction_count", "avg_latency", "conflict_count", "stall_cycles"):
        fields.extend("%s_%d" % (metric, i) for i in range(4))
    fields.append("memory_utilization_percent")
    return fields
