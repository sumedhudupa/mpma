"""Three-workflow Streamlit UI for software, RTL, and paired MPMA simulations."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st


PYTHON_DIR = Path(__file__).resolve().parent
ROOT = PYTHON_DIR.parent
RESULTS = ROOT / "results"
MODES = {"Priority": 0, "Round robin": 1, "Weighted": 2, "Fallback": 3}
PROFILES = ("random", "saturated", "bursty", "fifo-full")


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, check=False)


def new_run_dir(category: str) -> Path:
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    path = RESULTS / category / run_id
    path.mkdir(parents=True, exist_ok=False)
    return path


def configuration_panel(key: str) -> dict:
    st.subheader("Choose simulation configuration")
    first, second = st.columns(2)
    profile = first.selectbox("Traffic profile", PROFILES, key=key + "_profile")
    mode_name = second.selectbox("Arbitration mode", tuple(MODES), key=key + "_mode")
    st.caption("Weights are used by weighted arbitration; request priorities are used by priority arbitration.")
    weight_columns = st.columns(4)
    weights = [
        weight_columns[i].number_input("Port %d weight" % i, 0, 15, (8, 4, 2, 1)[i], key=key + "_weight_" + str(i))
        for i in range(4)
    ]
    priority_columns = st.columns(4)
    priorities = [
        priority_columns[i].number_input("Port %d priority" % i, 0, 3, i, key=key + "_priority_" + str(i))
        for i in range(4)
    ]
    last = st.columns(3)
    burst_len = last[0].slider("Burst length", 0, 15, 0, key=key + "_burst",
                               help="Additional locked grants after the initial request grant.")
    cycles = last[1].number_input("Traffic cycles", 10, 100000, 500, 100, key=key + "_cycles")
    seed = last[2].number_input("Random seed", 0, 2147483647, 7, 1, key=key + "_seed")
    return {
        "profile": profile, "mode_name": mode_name, "mode": MODES[mode_name],
        "weights": [int(value) for value in weights],
        "priorities": [int(value) for value in priorities],
        "burst_len": int(burst_len), "cycles": int(cycles), "seed": int(seed),
    }


def make_stimulus(config: dict, run_dir: Path) -> tuple[Path, str, bool]:
    stimulus = run_dir / "stimulus.csv"
    (run_dir / "configuration.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    completed = run([
        sys.executable, str(PYTHON_DIR / "stimulus.py"),
        "--seed", str(config["seed"]), "--cycles", str(config["cycles"]),
        "--profile", config["profile"], "--mode", str(config["mode"]),
        "--weights", ",".join(map(str, config["weights"])),
        "--priorities", ",".join(map(str, config["priorities"])),
        "--burst-len", str(config["burst_len"]), "--out", str(stimulus),
    ])
    return stimulus, completed.stdout, completed.returncode == 0


def rtl_options(use_wsl: bool) -> list[str]:
    return ["--wsl"] if use_wsl else []


def run_software(config: dict, run_dir: Path) -> tuple[bool, str]:
    stimulus, output, ok = make_stimulus(config, run_dir)
    if not ok:
        return False, output
    model_trace = run_dir / "python_trace.csv"
    report = run_dir / "metrics.json"
    simulated = run([
        sys.executable, str(PYTHON_DIR / "simulate_software.py"), str(stimulus),
        "--out", str(model_trace), "--metrics", str(report),
    ])
    return simulated.returncode == 0, output + simulated.stdout


def run_rtl(config: dict, run_dir: Path, use_wsl: bool, rtl_only: bool) -> tuple[bool, str, Path]:
    stimulus, output, ok = make_stimulus(config, run_dir)
    if not ok:
        return False, output, stimulus
    trace = run_dir / "rtl_trace.csv"
    command = [
        sys.executable, str(PYTHON_DIR / "run_regression.py"),
        "--stimulus-file", str(stimulus), "--trace-out", str(trace),
    ] + rtl_options(use_wsl)
    if rtl_only:
        command.append("--rtl-only")
    simulated = run(command)
    return simulated.returncode == 0 and trace.exists(), output + simulated.stdout, stimulus


def add_metrics_and_charts(trace: Path, report_path: Path, independent: bool = False) -> tuple[bool, str]:
    command = [
        sys.executable, str(PYTHON_DIR / "metrics.py"), str(trace), "--out", str(report_path),
    ]
    if independent:
        command.append("--independent")
    metrics_result = run(command)
    return metrics_result.returncode == 0, metrics_result.stdout


def render_results(run_dir: Path, trace_name: str, metrics_name: str, output_name: str) -> None:
    trace = run_dir / trace_name
    metrics_path = run_dir / metrics_name
    if not trace.exists():
        st.info("No trace has been generated in this tab yet.")
        return
    data = list(csv.DictReader(trace.open("r", newline="", encoding="ascii")))
    if data:
        chart_columns = ["selected_port", "bram_en", "granted_valid"] + [
            "resp_valid_%d" % port for port in range(4)
        ]
        chart = pd.DataFrame({
            name: [int(row[name]) if row.get(name, "").strip() else None for row in data]
            for name in chart_columns if name in data[0]
        }, index=[int(row["cycle"]) for row in data])
        st.subheader("Simulation signals by cycle")
        st.line_chart(chart, height=300)
        shown = ["cycle", "selected_port", "bram_en", "granted_valid"] + [
            "transaction_count_%d" % port for port in range(4)
        ]
        st.dataframe(pd.DataFrame(data)[[name for name in shown if name in data[0]]],
                     use_container_width=True, hide_index=True)
    if metrics_path.exists():
        report = json.loads(metrics_path.read_text(encoding="utf-8"))
        st.subheader("Performance results")
        left, middle, right = st.columns(3)
        left.metric("Cycles", report.get("cycles", "—"))
        middle.metric("Physical memory accesses", report.get("physical_accesses", "—"))
        right.metric("Dropped requests", report.get("dropped_requests", "—"))
        st.json(report)
    st.download_button("Download " + output_name, trace.read_bytes(), file_name=trace.name,
                       mime="text/csv", key="download_" + str(run_dir))


st.set_page_config(page_title="MPMA simulation workbench", layout="wide")
st.title("MPMA simulation workbench")
st.write("Select a configuration in a simulation tab, then click Run. Software and RTL runs are separate; the paired tab runs both and compares their outputs.")

software_tab, rtl_tab, paired_tab = st.tabs([
    "Software simulation", "RTL simulation", "RTL + software comparison",
])

with software_tab:
    st.header("Software golden model")
    software_config = configuration_panel("software")
    if st.button("Run software simulation", type="primary", key="run_software"):
        run_dir = new_run_dir("software")
        with st.status("Generating the selected workload and running the Python model...", expanded=True) as status:
            success, output = run_software(software_config, run_dir)
            st.code(output)
            status.update(label="Software simulation complete" if success else "Software simulation failed",
                          state="complete" if success else "error")
        if success:
            st.session_state["software_run_dir"] = str(run_dir)
            st.session_state["software_config"] = software_config
    if st.session_state.get("software_config"):
        st.caption("Most recent software configuration: " + json.dumps(st.session_state["software_config"]))
    if st.session_state.get("software_run_dir"):
        render_results(Path(st.session_state["software_run_dir"]), "python_trace.csv", "metrics.json", "Python model trace")

with rtl_tab:
    st.header("RTL simulation")
    rtl_config = configuration_panel("rtl")
    if st.button("Run RTL simulation", type="primary", key="run_rtl"):
        run_dir = new_run_dir("rtl")
        with st.status("Generating the selected workload and invoking RTL simulation...", expanded=True) as status:
            success, output, _stimulus_path = run_rtl(rtl_config, run_dir, use_wsl=True, rtl_only=True)
            st.code(output)
            status.update(label="RTL simulation complete" if success else "RTL simulation failed",
                          state="complete" if success else "error")
        if success:
            metric_path = run_dir / "metrics.json"
            metrics_ok, metric_output = add_metrics_and_charts(run_dir / "rtl_trace.csv", metric_path, independent=True)
            if not metrics_ok:
                st.error(metric_output)
            st.session_state["rtl_run_dir"] = str(run_dir)
            st.session_state["rtl_config"] = rtl_config
    if st.session_state.get("rtl_config"):
        st.caption("Most recent RTL configuration: " + json.dumps(st.session_state["rtl_config"]))
    if st.session_state.get("rtl_run_dir"):
        render_results(Path(st.session_state["rtl_run_dir"]), "rtl_trace.csv", "metrics.json", "RTL trace")

with paired_tab:
    st.header("Run both and compare")
    paired_config = configuration_panel("paired")
    if st.button("Run both simulations and compare", type="primary", key="run_paired"):
        run_dir = new_run_dir("parallel")
        with st.status("Running RTL and independently executing the Python golden model on the same stimulus, then comparing outputs...", expanded=True) as status:
            rtl_ok, rtl_output, stimulus_path = run_rtl(paired_config, run_dir, use_wsl=True, rtl_only=True)
            st.code(rtl_output)
            if not rtl_ok:
                status.update(label="RTL simulation did not produce a valid trace", state="error")
                st.error("Install Icarus Verilog or enable WSL Icarus. The run outputs are kept in " + str(run_dir))
            else:
                rtl_trace = run_dir / "rtl_trace.csv"
                python_trace = run_dir / "python_trace.csv"
                python_metric_path = run_dir / "python_metrics.json"
                # Run the Python golden model INDEPENDENTLY on the original
                # stimulus (not on RTL's captured inputs).  This is the real
                # golden-model check: if RTL is wrong, Python won't mimic it.
                model_result = run([
                    sys.executable, str(PYTHON_DIR / "simulate_software.py"), str(stimulus_path),
                    "--out", str(python_trace), "--metrics", str(python_metric_path),
                ])
                # The RTL testbench captures registered outputs at negedge, so
                # RTL row N's outputs reflect inputs[N-1].  The Python model
                # produces same-cycle outputs (Python row N reflects inputs[N]).
                # Align by shifting Python one cycle behind RTL.
                comparison = run([
                    sys.executable, str(PYTHON_DIR / "compare_results.py"), str(rtl_trace), str(python_trace),
                    "--python-lag", "1",
                ]) if model_result.returncode == 0 else model_result
                st.code(model_result.stdout + "\n" + comparison.stdout)
                metric_path = run_dir / "metrics.json"
                metrics_ok, metric_output = add_metrics_and_charts(rtl_trace, metric_path, independent=True)
                # Python metrics are already written by simulate_software.py;
                # read them back for the dashboard / plots.
                python_metrics_ok = python_metric_path.exists()
                python_metric_output = "" if python_metrics_ok else "Python metrics were not generated."
                plot_result = run([
                    sys.executable, str(PYTHON_DIR / "plot_results.py"), str(rtl_trace),
                    str(python_trace), str(metric_path), str(python_metric_path),
                    "--out-dir", str(run_dir / "plots"),
                ]) if metrics_ok and python_metrics_ok else None
                if not metrics_ok:
                    st.error(metric_output)
                if not python_metrics_ok:
                    st.error(python_metric_output)
                if plot_result and plot_result.returncode != 0:
                    st.error(plot_result.stdout)
                success = model_result.returncode == 0 and comparison.returncode == 0 and metrics_ok and python_metrics_ok and bool(plot_result and plot_result.returncode == 0)
                status.update(label="Both simulations match" if success else "Simulation outputs differ",
                              state="complete" if success else "error")
                st.session_state["paired_passed"] = success
                st.session_state["paired_run_dir"] = str(run_dir)
                st.session_state["paired_config"] = paired_config
    if st.session_state.get("paired_config"):
        st.caption("Most recent paired-run configuration: " + json.dumps(st.session_state["paired_config"]))
    if st.session_state.get("paired_run_dir"):
        paired_dir = Path(st.session_state["paired_run_dir"])
        if st.session_state.get("paired_passed"):
            st.success("The software model and RTL outputs match for the most recent paired run.")
        else:
            st.error("The most recent paired run found output mismatches.")
        render_results(paired_dir, "rtl_trace.csv", "metrics.json", "RTL trace")
        model_path = paired_dir / "python_trace.csv"
        if model_path.exists():
            st.download_button("Download Python model trace", model_path.read_bytes(),
                               file_name=model_path.name, mime="text/csv", key="download_paired_model")
        signal_plot = paired_dir / "plots" / "signal_comparison.png"
        performance_plot = paired_dir / "plots" / "performance_comparison.png"
        if signal_plot.exists() and performance_plot.exists():
            st.header("Comparative analysis")
            st.image(str(signal_plot), caption="Cycle by cycle RTL and Python outputs", use_container_width=True)
            st.image(str(performance_plot), caption="Per port service, latency, and dropped request comparison", use_container_width=True)
            summary_path = paired_dir / "plots" / "plot_summary.json"
            if summary_path.exists():
                summary = json.loads(summary_path.read_text(encoding="utf-8"))
                rtl_summary = summary["metrics"]["rtl"]
                python_summary = summary["metrics"]["python"]
                st.subheader("Aggregate comparison")
                a, b = st.columns(2)
                a.metric("RTL memory utilization", "%.1f%%" % (rtl_summary["utilization"] * 100))
                b.metric("Python memory utilization", "%.1f%%" % (python_summary["utilization"] * 100))
                a.metric("RTL throughput / cycle", "%.4f" % rtl_summary["throughput"])
                b.metric("Python throughput / cycle", "%.4f" % python_summary["throughput"])
