"""
run_tasks.py (VCL client mode)
==============================

This script drives Tasks 1–3 against a Simple FTP server that is already
running on a remote VCL host. It does **not** spawn a server locally; it only
acts as the client to the configured host/port and generates the plots.

Defaults (override via environment variables):
- HOST: 152.7.177.167
- PORT: 7735
- PROTOCOLS: sr (comma-separated list of gbn,sr)
- REPEATS: 1 (small for quick runs)
- SAMPLE_SIZE_BYTES: 65536 (64 KiB for fast execution)
- TIMEOUT: 0.3 (seconds)

Notes:
- Task 3 varies p-values for labeling only; the actual loss probability is set
  on the remote server when you start it. Start the server with the desired
  loss before running this script if you want meaningful Task 3 results.
"""

import os
import sys
import random
import time
from typing import Sequence

# Attempt to import matplotlib; install if missing
try:
    import matplotlib
    import matplotlib.pyplot as plt
except ImportError:
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "matplotlib"])
    import matplotlib
    import matplotlib.pyplot as plt

from simple_ftp_client import simple_ftp_client

# Defaults (can be overridden via environment variables)
HOST = os.environ.get("HOST", "152.7.177.167")
PORT = int(os.environ.get("PORT", "7735"))
PROTOCOLS = [
    p.strip().lower()
    for p in os.environ.get("PROTOCOLS", "sr").split(",")
    if p.strip()
]
REPEATS = int(os.environ.get("REPEATS", "1"))
SAMPLE_SIZE_BYTES = int(os.environ.get("SAMPLE_SIZE_BYTES", str(64 * 1024)))
TIMEOUT = float(os.environ.get("TIMEOUT", "0.3"))


def generate_sample_file(filename: str, size_bytes: int) -> None:
    """Generate a binary file containing random bytes of the specified size."""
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
    window_size: int,
    mss: int,
    host: str,
    port: int,
    protocol: str,
    timeout: float,
) -> float:
    """Run a single file transfer to the remote server and return the delay."""
    return simple_ftp_client(
        host, port, input_file, window_size, mss, timeout=timeout, protocol=protocol
    )


def experiment_task1(
    input_file: str, host: str, port: int, protocol: str, repeats: int, timeout: float
):
    """Task 1: delay versus window size."""
    n_values = [1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024]
    suffix = "" if protocol == "gbn" else f"_{protocol}"
    average_delays = []
    for n in n_values:
        print(f"Task 1 ({protocol.upper()}): host={host} port={port} N={n}")
        delays = [
            run_transfer(
                input_file=input_file,
                window_size=n,
                mss=500,
                host=host,
                port=port,
                protocol=protocol,
                timeout=timeout,
            )
            for _ in range(repeats)
        ]
        average_delays.append(sum(delays) / len(delays))
    plt.figure()
    plt.plot(n_values, average_delays, marker="o")
    plt.xscale("log", base=2)
    plt.xlabel("Window size N")
    plt.ylabel("Average transfer delay (s)")
    plt.title(f"Task 1 ({protocol.upper()}): Effect of Window Size on Transfer Delay")
    plt.grid(True, which="both", linestyle="--", linewidth=0.5)
    plt.savefig(f"task1_window_size{suffix}.png", dpi=150, bbox_inches="tight")
    plt.close()
    return n_values, average_delays


def experiment_task2(
    input_file: str, host: str, port: int, protocol: str, repeats: int, timeout: float
):
    """Task 2: delay versus MSS."""
    mss_values = list(range(100, 1001, 100))
    suffix = "" if protocol == "gbn" else f"_{protocol}"
    average_delays = []
    for mss in mss_values:
        print(f"Task 2 ({protocol.upper()}): host={host} port={port} MSS={mss}")
        delays = [
            run_transfer(
                input_file=input_file,
                window_size=64,
                mss=mss,
                host=host,
                port=port,
                protocol=protocol,
                timeout=timeout,
            )
            for _ in range(repeats)
        ]
        average_delays.append(sum(delays) / len(delays))
    plt.figure()
    plt.plot(mss_values, average_delays, marker="o")
    plt.xlabel("MSS (bytes)")
    plt.ylabel("Average transfer delay (s)")
    plt.title(f"Task 2 ({protocol.upper()}): Effect of MSS on Transfer Delay")
    plt.grid(True, linestyle="--", linewidth=0.5)
    plt.savefig(f"task2_mss{suffix}.png", dpi=150, bbox_inches="tight")
    plt.close()
    return mss_values, average_delays


def experiment_task3(
    input_file: str, host: str, port: int, protocol: str, repeats: int, timeout: float
):
    """Task 3: delay versus packet loss probability (server must be configured)."""
    p_values = [round(x / 100.0, 2) for x in range(1, 11)]  # 0.01 .. 0.10
    suffix = "" if protocol == "gbn" else f"_{protocol}"
    average_delays = []
    for p in p_values:
        print(
            f"Task 3 ({protocol.upper()}): host={host} port={port} p={p} "
            "(ensure server loss matches)"
        )
        delays = [
            run_transfer(
                input_file=input_file,
                window_size=64,
                mss=500,
                host=host,
                port=port,
                protocol=protocol,
                timeout=timeout,
            )
            for _ in range(repeats)
        ]
        average_delays.append(sum(delays) / len(delays))
    plt.figure()
    plt.plot(p_values, average_delays, marker="o")
    plt.xlabel("Packet loss probability p (server-side)")
    plt.ylabel("Average transfer delay (s)")
    plt.title(f"Task 3 ({protocol.upper()}): Effect of Packet Loss Probability on Delay")
    plt.grid(True, linestyle="--", linewidth=0.5)
    plt.savefig(f"task3_loss_probability{suffix}.png", dpi=150, bbox_inches="tight")
    plt.close()
    return p_values, average_delays


def validated_protocols(protocols: Sequence[str]) -> list:
    seen = []
    for proto in protocols:
        if proto not in {"gbn", "sr"}:
            print("Protocols must be 'gbn' or 'sr'.", file=sys.stderr)
            sys.exit(1)
        if proto not in seen:
            seen.append(proto)
    return seen


def main():
    # Optional CLI: host port protocols repeats timeout sample_size_bytes
    host = sys.argv[1] if len(sys.argv) > 1 else HOST
    port = int(sys.argv[2]) if len(sys.argv) > 2 else PORT
    cli_protocols = sys.argv[3].split(",") if len(sys.argv) > 3 else PROTOCOLS
    repeats = int(sys.argv[4]) if len(sys.argv) > 4 else REPEATS
    timeout = float(sys.argv[5]) if len(sys.argv) > 5 else TIMEOUT
    sample_size = int(sys.argv[6]) if len(sys.argv) > 6 else SAMPLE_SIZE_BYTES

    protocols = validated_protocols([p.strip().lower() for p in cli_protocols if p.strip()])

    sample_file = "sample_data.bin"
    if not os.path.exists(sample_file) or os.path.getsize(sample_file) < sample_size:
        generate_sample_file(sample_file, sample_size)

    for proto in protocols:
        print(f"Running Task 1 for {proto.upper()} to {host}:{port}")
        experiment_task1(
            sample_file, host=host, port=port, protocol=proto, repeats=repeats, timeout=timeout
        )
        print(f"Running Task 2 for {proto.upper()} to {host}:{port}")
        experiment_task2(
            sample_file, host=host, port=port, protocol=proto, repeats=repeats, timeout=timeout
        )
        print(f"Running Task 3 for {proto.upper()} to {host}:{port}")
        experiment_task3(
            sample_file, host=host, port=port, protocol=proto, repeats=repeats, timeout=timeout
        )

    print("Done. Plots written as task*_*.png with _sr suffix for Selective Repeat.")


if __name__ == "__main__":
    main()
