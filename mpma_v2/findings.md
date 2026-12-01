# RTL findings and verification record

No existing RTL files were changed. The copied dump testbench is
[tb_dump.v](./mpma_v2.srcs/sim_1/new/tb_dump.v); the original
[tb_memory_system.v](./mpma_v2.srcs/sim_1/new/tb_memory_system.v) is unchanged.

## Baseline

The original testbench was compiled and run with Icarus Verilog 12.0. Its
complete output is saved in [baseline_iverilog_output.txt](./results/baseline_iverilog_output.txt).
The trace from the copied testbench is [trace.txt](./results/trace.txt).
Per-port counters below are the testbench's config-register readings, recorded
before its internal diagnostic dump. Each cell is `transactions / average
latency / conflicts / stall cycles`.

| Test | Port 0 | Port 1 | Port 2 | Port 3 |
|---|---:|---:|---:|---:|
| Priority | 6 / 38 / 224 / 224 | 6 / 36 / 224 / 215 | 6 / 35 / 215 / 206 | 101 / 1 / 203 / 2 |
| Round-robin | 58 / 2 / 229 / 173 | 56 / 3 / 227 / 171 | 57 / 2 / 228 / 171 | 58 / 2 / 229 / 172 |
| Weighted | 95 / 1 / 212 / 100 | 60 / 2 / 227 / 166 | 32 / 5 / 221 / 186 | 19 / 11 / 227 / 213 |
| Burst (`burst_len=7`) | 17 / 6 / 122 / 97 | 16 / 5 / 106 / 75 | 16 / 6 / 114 / 82 | 16 / 6 / 122 / 90 |

## RTL behavior confirmed from source and trace

- Priority arbitration compares registered `boosted_priority`, not the live
  request priority. It uses strict `>` comparisons, so equal priorities resolve
  to the highest-numbered valid port. The starvation counter compares its
  pre-edge value with `> 30`; it raises a boost after 32 consecutive
  unselected updates, and that updated priority affects a later arbitration.
- Round-robin scans after `rr_last_grant`. The state resets to port 0 and is
  updated only while mode 1 is active. Weighted arbitration chooses the lowest
  numbered port on equal credits (`>=`); 8-bit credits wrap and the selected
  port pays 16 after receiving its per-cycle weight.
- Mode 3 selects port 0 whenever any request is valid. The selected request's
  priority comes from the port FIFO; `port_priority_*` config-register outputs
  are not connected to the scheduler.
- A nonzero `burst_len` loads that many continuation grants after the initial
  grant (thus `burst_len + 1` grants). During continuation, the master is locked
  even if its `req_valid` drops. The address uses the incrementing burst
  address, while write-enable and data still come from that master's current
  registered FIFO head. Address arithmetic is 10-bit.
- `resp_valid` and `req_ready` are delayed by the old `bram_en` but indexed by
  the current combinational `sel`, not the port selected for that prior BRAM
  operation. This can acknowledge a different port after the grant changes.
- The monitor tracks only one pending timestamp per port. It updates average
  latency and utilization from the old counter values under nonblocking
  assignment semantics; the model preserves these results rather than
  correcting the monitor.
- BRAM is synchronous read-before-write. Uninitialized read data is `X` and is
  deliberately excluded from comparison.

## Seven requested defect checks

The directed RTL reproducer is [reproduce_findings.py](./python/reproduce_findings.py).
It invokes [run_regression.py](./python/run_regression.py) with minimal stimulus CSVs,
then checks the resulting Icarus traces. Machine-readable counts are saved in
[findings_reproduction.json](./results/findings_reproduction.json).

1. **Starvation boost cannot beat a priority-3 port (confirmed for port 3).**
   Reproducer: mode 0, continuously request on ports 0 and 3 with request
   priorities 0 and 3, respectively, for 80 cycles. After both requests have
   waited, port 0 receives 0 grants in 63 contending cycles, while port 3
   receives all 63. Port 0 eventually boosts to 3, but strict `>` ties still
   resolve to the highest-numbered valid port. Relevant RTL:
   [scheduler_qos.v](./mpma_v2.srcs/sources_1/new/scheduler_qos.v), lines 95–105
   and 246–249. This conclusion is specific to the priority-3 contender being
   port 3; tie-breaking can differ if that contender has a lower port index.
2. **Response/ready can be attributed to the changed grant (confirmed).**
   Reproducer: mode 1 with ports 0 and 1 continuously requesting. In 53 trace
   rows the previous BRAM command was enabled, the selected port changed, and
   the response/ready bit matched the new selection. The RTL uses delayed
   `bram_en` and current `sel` in the same expression:
   [scheduler_qos.v](./mpma_v2.srcs/sources_1/new/scheduler_qos.v), lines
   339–343.
3. **A single request can be granted four times (confirmed).**
   Reproducer: mode 1, one port-0 request at address `0x155` on stimulus cycle
   0, then idle. The same address was enabled on four consecutive trace rows
   (27–30). The registered `req_valid` head and delayed `req_ready` let the
   scheduler issue repeat grants before the FIFO pop is visible. The port FIFO
   and scheduler sequential logic are in
   [port_if_enhanced.v](./mpma_v2.srcs/sources_1/new/port_if_enhanced.v) and
   [scheduler_qos.v](./mpma_v2.srcs/sources_1/new/scheduler_qos.v).
4. **The hardware monitor undercounts distinct serviced entries in a
   back-to-back case (confirmed).** Reproducer: mode 0, all ports continuously
   request for 300 cycles with priorities 0, 1, 2, 3. Comparing monitor counters
   with model-tracked distinct FIFO entries from the same matched RTL trace:
   P0 `6 vs 8`, P1 `6 vs 8`, P2 `6 vs 8`, P3 `151 vs 300` (monitor vs
   distinct-serviced). The monitor has one pending timestamp per port and only
   increments on its routed `resp_valid`:
   [performance_monitor.v](./mpma_v2.srcs/sources_1/new/performance_monitor.v),
   lines 58 and 115–122.
5. **The original testbench does not backpressure on `port_ready` (confirmed).**
   Its traffic generators assert `portN_en` without checking `portN_ready`;
   for example, the port-0 generator is at lines 237–255 of
   [tb_memory_system.v](./mpma_v2.srcs/sim_1/new/tb_memory_system.v). A directed
   all-port continuous-request test produced 270 request/low-ready cycles and
   273 dropped enqueues. The original 4-test baseline also has 1,995 dropped
   enqueues in the trace-derived report.
6. **Mode 3 actually grants port 0 when no request exists (refuted).** With
   mode 3 and all request inputs idle, the `selected_port` output remains 0,
   but `granted_valid` and `bram_en` remain 0. Thus the combinational selector
   defaults to zero; it does not produce a valid grant or BRAM access without
   `req_valid`. See the selection and `sel_valid` logic at lines 155–175 of
   [scheduler_qos.v](./mpma_v2.srcs/sources_1/new/scheduler_qos.v).
7. **Config-register port priorities do not drive arbitration (confirmed).**
   Reproducer: configure priorities to P0=0/P3=3, while continuously presenting
   request priorities P0=3/P3=0 in mode 0. With both valid, P0 is selected.
   The copied testbench records the inverted config values, and the RTL trace
   confirms the request priorities are what arbitration uses. In
   [memory_system_top.v](./mpma_v2.srcs/sources_1/new/memory_system_top.v),
   config priorities only connect to `cfg_regs` (lines 314–317); the scheduler
   receives `req_priority` instead (line 228).

## Verification

- Original four-test baseline: 1,175 trace rows, zero mismatches across 70
  compared signals, including FIFO-head registers, scheduler outputs, config
  outputs, and every exposed performance-monitor counter.
- Seeded Icarus regression: 32/32 pass across two seeds, four arbitration modes,
  and random, saturated, bursty, and FIFO-full traffic (500 cycles per case).
- Python unit tests cover FIFO head registration, priority ties, mode-3 fallback,
  response routing, burst length/address wrap, and disabling selected quirks.
- [metrics_report.json](./results/metrics_report.json) was computed from
  [trace.txt](./results/trace.txt), not from the hardware counters. The supplied
  [explore.py](./python/explore.py) runs 432 model sweeps: 4 traffic profiles × 4
  modes × 3 priority sets × 3 weight sets × 3 communication burst lengths. It
  computes all three RR-referenced joint costs, 12 Pareto plots, and the
  profile/goal winners table. The default run verifies each of the 12 winners
  against RTL through the regression harness. Results are saved in
  [explore.csv](./results/explore.csv), [explore_best.csv](./results/explore_best.csv), and
  Pareto plots in [results/plots](./results/plots).
- The joint-cost pairs use equal weights on their two active terms:
  power+latency `(0.5,0.5,0)`, throughput+power `(0,0.5,0.5)`, and
  latency+throughput `(0.5,0,0.5)` for `(wL,wP,wT)`. Each reference is
  round-robin on that same generated profile, priority set, weight set, and
  communication burst length; the critical latency is port 1.
- The seven directed checks above found no model-vs-RTL mismatches. Suspicion
  6 is refuted as an actual grant; suspicion 1 is confirmed for a port-3
  priority-3 contender. The remaining stated suspicions are confirmed with
  the recorded directed counts.
