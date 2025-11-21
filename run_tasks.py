"""
run_tasks.py
============

This script automates the experiments described in CSC/ECE 573 Project 2 and
generates plots for Tasks 1–3.  It uses the ``simple_ftp_client`` and
``simple_ftp_server`` modules implemented in this repository to transfer a
file under various conditions and measure the transfer delay.

Task 1: Effect of Window Size N
--------------------------------
For a fixed maximum segment size (MSS = 500 bytes) and packet loss probability
p = 0.05, the script measures the average transfer delay for a 1 MiB file as
the window size N takes values 1, 2, 4, 8, 16, 32, 64, 128, 256, 512 and
1024.  Each transfer is repeated five times for a given N, and the results
are averaged.  A plot of average delay versus N is generated and saved.

Task 2: Effect of MSS
---------------------
For a fixed window size (N = 64) and packet loss probability p = 0.05, the
script measures the average transfer delay as the MSS varies from 100 bytes
to 1000 bytes in increments of 100 bytes.  Each setting is repeated five
times, and the results are averaged.  A plot of average delay versus MSS is
generated and saved.

Task 3: Effect of Packet Loss Probability p
-------------------------------------------
For a fixed window size (N = 64) and MSS = 500 bytes, the script measures the
average transfer delay as the packet loss probability p varies from 0.01 to
0.10 in steps of 0.01.  Each setting is repeated five times, and the results
are averaged.  A plot of average delay versus p is generated and saved.

The resulting plots are saved as PNG images in the same directory as the
script: ``task1_window_size.png``, ``task2_mss.png`` and
``task3_loss_probability.png``.

This script is intended to be run within an environment where Python
dependencies (notably matplotlib) are available.  If matplotlib is not
installed, the script will attempt to install it via pip.
"""

import os
import sys
import time
import random
import importlib
from multiprocessing import Process

# Attempt to import matplotlib; install if missing
try:
    import matplotlib
    import matplotlib.pyplot as plt
except ImportError:
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "matplotlib"])
    import matplotlib
    import matplotlib.pyplot as plt

from simple_ftp_server import simple_ftp_server
from simple_ftp_client import simple_ftp_client


def format_duration(seconds: float) -> str:
    """Return a compact human readable duration string."""
    seconds = max(0, int(seconds))
    minutes, sec = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{sec:02d}"
    return f"{minutes:02d}:{sec:02d}"


class ProgressReporter:
    """Print a single-line progress indicator with ETA for long loops."""

    def __init__(self, label: str, total_steps: int):
        self.label = label
        self.total_steps = max(1, total_steps)
        self._start_time = time.perf_counter()
        self._last_len = 0

    def update(self, completed_steps: int) -> None:
        completed_steps = min(completed_steps, self.total_steps)
        elapsed = time.perf_counter() - self._start_time
        avg = elapsed / completed_steps if completed_steps else 0.0
        remaining = avg * (self.total_steps - completed_steps) if completed_steps else 0.0
        percent = (completed_steps / self.total_steps) * 100
        eta_display = format_duration(remaining) if completed_steps else "--"
        msg = (
            f"{self.label}: {completed_steps}/{self.total_steps} "
            f"({percent:5.1f}%) | elapsed {format_duration(elapsed)} | ETA {eta_display}"
        )
        padding = max(0, self._last_len - len(msg))
        print("\r" + msg + " " * padding, end="", flush=True)
        self._last_len = len(msg)
        if completed_steps >= self.total_steps:
            print()


def generate_sample_file(filename: str, size_bytes: int) -> None:
    """Generate a binary file containing random bytes of the specified size.

    Args:
        filename: Path where the file will be created.
        size_bytes: The size of the file in bytes.
    """
    # Use a deterministic seed for reproducibility
    random.seed(42)
    with open(filename, "wb") as f:
        remaining = size_bytes
        block_size = 65536
        while remaining > 0:
            chunk = os.urandom(min(block_size, remaining))
            f.write(chunk)
            remaining -= len(chunk)


def run_transfer(
    input_file: str,
    server_file: str,
    p_loss: float,
    window_size: int,
    mss: int,
    port: int = 7735,
    host: str = "127.0.0.1",
) -> float:
    """Run a single file transfer and return the measured delay.

    This helper function starts a Simple‐FTP server in a separate process,
    initiates the client to send ``input_file`` to the server, waits for the
    transfer to complete, and then terminates the server process.  The time
    taken by the client to transfer the file is measured and returned.

    Args:
        input_file: Path to the file to be sent.
        server_file: Path where the server should write the received data.
        p_loss: Packet loss probability on the server side.
        window_size: Go‐back‐N window size for the client.
        mss: Maximum segment size for the client.
        port: UDP port number for the server (default 7735).
        host: Hostname or IP address of the server (default localhost).

    Returns:
        The time in seconds that the client reported for transferring the file.
    """
    # Start the server in a separate process
    server_proc = Process(
        target=simple_ftp_server,
        args=(port, server_file, p_loss),
    )
    server_proc.daemon = True
    server_proc.start()
    # Give the server a moment to start
    time.sleep(0.1)
    # Run the client; measure transfer time
    try:
        transfer_time = simple_ftp_client(
            host, port, input_file, window_size, mss
        )
    finally:
        # Allow some time for any remaining ACKs to be processed
        time.sleep(0.1)
        # Terminate the server process
        server_proc.terminate()
        server_proc.join()
    # Remove the file written by the server
    if os.path.exists(server_file):
        os.remove(server_file)
    return transfer_time


def experiment_task1(input_file: str):
    """Perform Task 1: measure delay versus window size and generate plot."""
    n_values = [1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024]
    average_delays = []
    progress = ProgressReporter("Task 1", len(n_values) * 5)
    completed = 0
    for n in n_values:
        delays = []
        for _ in range(5):
            delay = run_transfer(
                input_file=input_file,
                server_file="_server_out.bin",
                p_loss=0.05,
                window_size=n,
                mss=500,
            )
            delays.append(delay)
            completed += 1
            progress.update(completed)
        average_delays.append(sum(delays) / len(delays))
    # Plot results
    plt.figure()
    plt.plot(n_values, average_delays, marker="o")
    plt.xscale("log", base=2)
    plt.xlabel("Window size N")
    plt.ylabel("Average transfer delay (s)")
    plt.title("Task 1: Effect of Window Size on Transfer Delay")
    plt.grid(True, which="both", linestyle="--", linewidth=0.5)
    plt.savefig("task1_window_size.png", dpi=150, bbox_inches="tight")
    plt.close()
    return n_values, average_delays


def experiment_task2(input_file: str):
    """Perform Task 2: measure delay versus MSS and generate plot."""
    mss_values = list(range(100, 1001, 100))
    average_delays = []
    progress = ProgressReporter("Task 2", len(mss_values) * 5)
    completed = 0
    for mss in mss_values:
        delays = []
        for _ in range(5):
            delay = run_transfer(
                input_file=input_file,
                server_file="_server_out.bin",
                p_loss=0.05,
                window_size=64,
                mss=mss,
            )
            delays.append(delay)
            completed += 1
            progress.update(completed)
        average_delays.append(sum(delays) / len(delays))
    plt.figure()
    plt.plot(mss_values, average_delays, marker="o")
    plt.xlabel("MSS (bytes)")
    plt.ylabel("Average transfer delay (s)")
    plt.title("Task 2: Effect of MSS on Transfer Delay")
    plt.grid(True, linestyle="--", linewidth=0.5)
    plt.savefig("task2_mss.png", dpi=150, bbox_inches="tight")
    plt.close()
    return mss_values, average_delays


def experiment_task3(input_file: str):
    """Perform Task 3: measure delay versus packet loss probability and generate plot."""
    p_values = [round(x / 100.0, 2) for x in range(1, 11)]  # 0.01 .. 0.10
    average_delays = []
    progress = ProgressReporter("Task 3", len(p_values) * 5)
    completed = 0
    for p in p_values:
        delays = []
        for _ in range(5):
            delay = run_transfer(
                input_file=input_file,
                server_file="_server_out.bin",
                p_loss=p,
                window_size=64,
                mss=500,
            )
            delays.append(delay)
            completed += 1
            progress.update(completed)
        average_delays.append(sum(delays) / len(delays))
    plt.figure()
    plt.plot(p_values, average_delays, marker="o")
    plt.xlabel("Packet loss probability p")
    plt.ylabel("Average transfer delay (s)")
    plt.title("Task 3: Effect of Packet Loss Probability on Transfer Delay")
    plt.grid(True, linestyle="--", linewidth=0.5)
    plt.savefig("task3_loss_probability.png", dpi=150, bbox_inches="tight")
    plt.close()
    return p_values, average_delays


def main():
    # Ensure a 1 MiB sample file exists
    sample_file = "sample_data.bin"
    if not os.path.exists(sample_file) or os.path.getsize(sample_file) < 1024 * 1024:
        generate_sample_file(sample_file, 1024 * 1024)
    # Run experiments and generate plots
    print("Running Task 1 experiments... this may take several minutes.")
    experiment_task1(sample_file)
    print("Running Task 2 experiments... this may take several minutes.")
    experiment_task2(sample_file)
    print("Running Task 3 experiments... this may take several minutes.")
    experiment_task3(sample_file)
    print("Experiments complete. Plots saved as task1_window_size.png, task2_mss.png and task3_loss_probability.png.")


if __name__ == "__main__":
    main()
