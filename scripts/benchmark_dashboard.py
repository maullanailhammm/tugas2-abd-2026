
"""
Full Dashboard Memory Benchmark.

Global Earthquake Analytics Dashboard
Stage 8 - Local Testing and Performance Benchmark

Measures sampled Streamlit server process-tree RSS
during manually confirmed dashboard interactions.

Does not measure browser memory, concurrent users,
network latency, or cloud resource limits.
"""

import argparse
import json
import os
import socket
import subprocess
import sys
import threading
import time

from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

import psutil


# ============================================================
# Configuration
# ============================================================

ROOT = Path(__file__).resolve().parents[1]

REPORT_DIR = ROOT / "docs" / "runtime_validation"

SAMPLE_INTERVAL = 0.1

MIB = 1024 ** 2

SCENARIOS = (
    (
        "temporal",
        "Open Temporal Analysis with default filters. "
        "Check all four KPI cards and temporal charts.",
    ),
    (
        "distribution",
        "Open Distribution & Quality. "
        "Use the default 1,000-record scatter sample.",
    ),
    (
        "spatial",
        "Open Spatial Analysis. "
        "Use top 10 regions and 1,000 sample points.",
    ),
    (
        "explorer",
        "Open Data Explorer. "
        "Browse pages and prepare a 1,000-row CSV.",
    ),
    (
        "advanced_analytics",
        "Open Advanced Analytics. "
        "Check model metrics and all three charts.",
    ),
    (
        "filtered_analysis",
        "Apply Earthquake scope, year 2020, "
        "minimum magnitude 4 and depth 0-70 km. "
        "Leave maximum magnitude at the dataset maximum. "
        "Confirm total count is 9,251. "
        "Open Temporal and Distribution sections.",
    ),
    (
        "reset_filters",
        "Reset global filters. "
        "Return to Temporal Analysis and confirm "
        "the default count of 2,802,491.",
    ),
)


# ============================================================
# Process Tree Memory Measurement
# ============================================================

def sample_process_tree(pid):

    parent = psutil.Process(pid)

    processes = [
        parent,
        *parent.children(recursive=True),
    ]

    total_rss = 0

    measured_processes = 0

    for process in processes:

        try:

            total_rss += process.memory_info().rss

            measured_processes += 1

        except (
            psutil.NoSuchProcess,
            psutil.AccessDenied,
        ):

            continue

    if measured_processes == 0:

        return None

    return total_rss / MIB


class MemoryMonitor:

    def __init__(self, pid):

        self.pid = pid

        self.phase = "startup"

        self.stats = {}

        self.lock = threading.Lock()

        self.stop_event = threading.Event()

        self.thread = threading.Thread(
            target=self.run,
            daemon=True,
        )

    def start(self):

        self.thread.start()

    def set_phase(self, phase):

        with self.lock:

            self.phase = phase

    def run(self):

        while not self.stop_event.is_set():

            try:

                rss = sample_process_tree(
                    self.pid
                )

                if rss is not None:

                    with self.lock:

                        record = self.stats.setdefault(
                            self.phase,
                            {
                                "samples": 0,
                                "peak_rss_mib": 0.0,
                            },
                        )

                        record["samples"] += 1

                        record["peak_rss_mib"] = max(
                            record["peak_rss_mib"],
                            rss,
                        )

            except (
                psutil.NoSuchProcess,
                psutil.AccessDenied,
            ):

                pass

            self.stop_event.wait(
                SAMPLE_INTERVAL
            )

    def stop(self):

        self.stop_event.set()

        self.thread.join()


# ============================================================
# Streamlit Server Management
# ============================================================

def check_port(port):

    with socket.socket() as connection:

        connection.settimeout(0.5)

        if connection.connect_ex(
            ("127.0.0.1", port)
        ) == 0:

            raise RuntimeError(
                f"Port {port} is already in use."
            )


def wait_for_server(process, url):

    deadline = time.monotonic() + 120

    while time.monotonic() < deadline:

        if process.poll() is not None:

            raise RuntimeError(
                "Streamlit server exited unexpectedly."
            )

        try:

            with urlopen(
                f"{url}/_stcore/health",
                timeout=2,
            ) as response:

                if response.status == 200:

                    return

        except OSError:

            pass

        time.sleep(0.5)

    raise TimeoutError(
        "Streamlit server did not become ready."
    )


def stop_server(process):

    try:

        parent = psutil.Process(
            process.pid
        )

        processes = [
            *parent.children(recursive=True),
            parent,
        ]

    except psutil.NoSuchProcess:

        processes = []

    for item in processes:

        try:

            item.terminate()

        except psutil.NoSuchProcess:

            pass

    _, alive = psutil.wait_procs(
        processes,
        timeout=5,
    )

    for item in alive:

        try:

            item.kill()

        except psutil.NoSuchProcess:

            pass

    if process.poll() is None:

        process.kill()

    process.wait()


# ============================================================
# Main Benchmark
# ============================================================

def run_benchmark(profile, port):

    check_port(port)

    REPORT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    timestamp = datetime.now(
        timezone.utc
    )

    stamp = timestamp.strftime(
        "%Y%m%dT%H%M%S%fZ"
    )

    report_path = REPORT_DIR / (
        f"dashboard_{profile}_{stamp}.json"
    )

    log_path = report_path.with_suffix(
        ".log"
    )

    environment = os.environ.copy()

    environment["ABD_RUNTIME_PROFILE"] = profile

    url = f"http://127.0.0.1:{port}"

    command = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(ROOT / "app.py"),
        "--server.headless=true",
        "--server.address=127.0.0.1",
        f"--server.port={port}",
    ]

    confirmations = {}

    with log_path.open(
        "w",
        encoding="utf-8",
    ) as log:

        process = subprocess.Popen(
            command,
            cwd=ROOT,
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
        )

        monitor = MemoryMonitor(
            process.pid
        )

        monitor.start()

        try:

            wait_for_server(
                process,
                url,
            )

            print("=" * 60)
            print("DASHBOARD MEMORY BENCHMARK")
            print("=" * 60)

            print("Runtime profile:", profile)

            print("Open dashboard:", url)

            print(
                "\nUse one browser tab throughout "
                "the benchmark."
            )

            # ------------------------------------------------
            # Dashboard Interaction Scenarios
            # ------------------------------------------------

            for name, instructions in SCENARIOS:

                monitor.set_phase(name)

                print("\n" + "-" * 60)

                print("Scenario:", name)

                print(instructions)

                answer = input(
                    "Completed without error? [y/n]: "
                ).strip().lower()

                confirmations[name] = (
                    answer == "y"
                )

                time.sleep(0.5)

                if process.poll() is not None:

                    raise RuntimeError(
                        "Dashboard process stopped."
                    )

        finally:

            monitor.stop()

            stop_server(process)

    # ========================================================
    # Performance Summary
    # ========================================================

    stats = monitor.stats

    peak = max(
        (
            row["peak_rss_mib"]
            for row in stats.values()
        ),
        default=0.0,
    )

    complete = (

        all(confirmations.get(name, False)
            for name, _ in SCENARIOS)

        and

        all(stats.get(name, {}).get("samples", 0) > 0
            for name, _ in SCENARIOS)
    )

    report = {
        "created_at_utc": timestamp.isoformat(),
        "profile": profile,
        "status": (
            "PASSED" if complete
            else "REVIEW_REQUIRED"
        ),
        "method": (
            "100 ms sampled Streamlit server "
            "process-tree RSS; manually confirmed "
            "single-browser dashboard scenarios."
        ),
        "python": sys.version.split()[0],
        "sample_interval_seconds": SAMPLE_INTERVAL,
        "peak_sampled_rss_mib": round(peak, 2),
        "total_samples": sum(
            row["samples"]
            for row in stats.values()
        ),
        "scenario_confirmations": confirmations,
        "phase_measurements": stats,
        "limitations": [
            "Browser memory excluded.",
            "Shared process memory may be counted twice.",
            "Short-lived memory peaks may be missed.",
            "No concurrency or cloud resource-cap test.",
            "Manual confirmations are not automated UI tests.",
        ],
    }

    report_path.write_text(
        json.dumps(
            report,
            indent=2,
        ),
        encoding="utf-8",
    )

    print("\n" + "=" * 60)
    print("BENCHMARK SUMMARY")
    print("=" * 60)

    for name, row in stats.items():

        print(
            f"{name:24s} "
            f"{row['peak_rss_mib']:9.2f} MiB"
        )

    print("\nProfile:", profile)

    print(f"Peak sampled RSS: {peak:.2f} MiB")

    print("Status:", report["status"])

    print("Report:", report_path)


# ============================================================
# Entry Point
# ============================================================

if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--profile",
        choices=["local", "constrained"],
        required=True,
    )

    parser.add_argument(
        "--port",
        type=int,
        default=8502,
    )

    args = parser.parse_args()

    run_benchmark(
        args.profile,
        args.port,
    )
