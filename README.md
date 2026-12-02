# MPMA project guide

## Project layout

- `mpma_v2.srcs/` — RTL and simulation testbenches. `tb_memory_system.v` is the
  original bench; `tb_dump.v` emits the CSV trace used by the Python tools.
- `python/` — cycle-accurate golden model, traffic generation, RTL comparison,
  plots, metrics, regression, exploration, and unit checks.
- `results/` — saved RTL trace, analysis reports, exploration tables, and plots.
- `findings.md` — concise report of RTL behavior and verified findings.

The Python model preserves observed RTL behavior, including quirks, so its
outputs can be compared fairly with simulation. The RTL remains the design
source of truth.

## Typical presentation flow

Run these commands from the project directory (the folder containing this file):

```powershell
python python/stimulus.py --seed 7 --profile saturated --mode 1 --cycles 500 --out results/stimulus.csv
python python/run_regression.py --stimulus-file results/stimulus.csv --trace-out results/trace.csv
python python/run_model.py results/trace.csv --out results/python_trace.csv
python python/compare_results.py results/trace.csv results/python_trace.csv
python python/plot_compare.py results/trace.csv
python python/metrics.py results/trace.csv --out results/metrics_report.json
```

The stimulus and RTL trace are saved in `results/`. `run_model.py` then
independently simulates the exact cycle-by-cycle inputs and configuration
recorded in that RTL trace and writes its own output CSV. `compare_results.py`
compares the two output files. The regression runner also does an immediate
cycle-by-cycle model check while simulating.
The plotting tool overlays trace signals and writes `results/plots/rtl_vs_python.png`
plus a mismatch summary. `metrics.py` reports latency, throughput, request
drops, and a power proxy.

## Optional Streamlit dashboard

Install the dashboard packages once, then start it from the project directory:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r python/requirements-dashboard.txt
.\.venv\Scripts\python.exe -m streamlit run python/dashboard.py
```

The dashboard has three tabs: **Software simulation** runs the Python model on
its own; **RTL simulation** invokes the RTL testbench; and **RTL + software
comparison** runs both using one generated configuration and input sequence,
then compares their outputs. Each tab has user selected traffic, arbitration
mode, per-port weights and priorities, burst length, seed, and cycle count.
Plots, metrics, and CSV traces are saved in separate `results/software/`,
`results/rtl/`, and `results/parallel/` run folders. No upload is needed.
The paired tab shows cycle-aligned signal plots, per-port serviced request,
latency, and drop comparisons, plus aggregate utilization and throughput. The
comparison uses the two traces created by that paired run.

The dashboard stays on Windows and invokes Icarus in the `Ubuntu` WSL distro.
The RTL runner translates Windows source, stimulus, image, and trace paths with
`wslpath` before invoking `iverilog` and `vvp`. Install Icarus inside that
distro (`sudo apt install iverilog`). The RTL-only tab uses `--rtl-only`; the
paired tab then runs the Python model against that RTL run's recorded inputs
and compares the two output traces.

## Main Python tools

- `python/model.py` — `MemorySystem` and its FIFO, scheduler, BRAM, and monitor.
- `python/stimulus.py` — seeded traffic profiles: random, saturated, bursty,
  and FIFO-full.
- `python/simulate_software.py` — standalone model simulation from a selected
  stimulus configuration.
- `python/compare.py` — cycle-by-cycle RTL trace comparison.
- `python/run_model.py` — standalone model simulation from a captured input trace.
- `python/compare_results.py` — compares the separate RTL and Python output CSVs.
- `python/plot_compare.py` — RTL/Python signal overlay plot and mismatch report.
- `python/plot_results.py` — paired trace signal plots and per-port performance comparisons.
- `python/metrics.py` — trace-based performance analysis.
- `python/explore.py` — arbitration and IoT workload sweeps with Pareto plots.
- `python/reproduce_findings.py` — directed reproduction of documented RTL
  behaviors.

Example commands:

```powershell
python -m unittest discover -s python -v
python python/stimulus.py --seed 7 --profile fifo-full --mode 2 --cycles 1000
python python/explore.py --cycles 1000 --seed 1 --wsl
python python/reproduce_findings.py --wsl
```

The simulation runner requires `iverilog` and `vvp` on `PATH`. For an Icarus
installation inside WSL, use `--wsl`; custom binary paths are available through
`--wsl-iverilog`, `--wsl-vvp`, and `--wsl-ivl-base`.

Generated files belong in `results/`. `trace.txt` is a preserved baseline trace;
new regression traces are temporary unless `--trace-out` is supplied.
