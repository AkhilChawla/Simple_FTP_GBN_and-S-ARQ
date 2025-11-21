"""
simple_ftp_client.py
====================

This module implements the sending side of the Simple‐FTP protocol used for
CSC/ECE 573 Project 2.  The client reads an input file, partitions it into
segments of configurable maximum segment size (MSS), prepends a transport
header (sequence number, checksum, and a data flag), and sends the segments
reliably to the server using either the Go‐back‐N ARQ protocol or the
Selective Repeat ARQ protocol over UDP.  The client maintains a sliding
window of outstanding segments, retransmits packets upon timeout, and prints a
message whenever a timeout occurs.

Command line usage:

    python simple_ftp_client.py <server_host> <server_port> <input_filename> <window_size> <MSS> [protocol] [timeout]

Arguments:
    server_host     Hostname or IP address of the machine running the server.
    server_port     UDP port number on which the server is listening.
    input_filename  Path to the file to be transferred to the server.
    window_size     Size N of the sliding window (integer ≥ 1).
    MSS             Maximum segment size in bytes (integer ≥ 1).
    protocol        Optional protocol selector: "gbn" (default) or "sr".
    timeout         Optional timeout in seconds for retransmissions (default 0.5s).

Example:

    # Transfer input.bin to a server running on localhost:7735 with window
    # size 64 and MSS 500 bytes
    python simple_ftp_client.py 127.0.0.1 7735 input.bin 64 500

The client prints a line of the form ``Timeout, sequence number = Y``
whenever the packet with sequence number Y experiences a timeout and a
retransmission is triggered.
"""

import sys
import socket
import struct
import time
import select
from typing import Dict, List

# Default timeout interval in seconds for Go‐back‐N.  The timeout should be
# sufficiently large to accommodate the round‐trip time between client and
# server.  For local experiments a value of 0.5 s avoids spurious
# timeouts when the window size is large.  Users can override this by
# passing the ``timeout`` argument to ``simple_ftp_client``.
DEFAULT_TIMEOUT = 0.5


def compute_checksum(data: bytes) -> int:
    """Compute a 16‐bit Internet checksum over the given data (UDP checksum).

    Args:
        data: Byte string to compute the checksum for.

    Returns:
        The 16‐bit checksum as an integer in the range 0–0xFFFF.
    """
    if len(data) % 2 == 1:
        data += b"\x00"
    checksum = 0
    for i in range(0, len(data), 2):
        word = (data[i] << 8) + data[i + 1]
        checksum += word
        checksum = (checksum & 0xFFFF) + (checksum >> 16)
    return (~checksum) & 0xFFFF


def read_file_segments(filename: str, mss: int) -> List[bytes]:
    """Read a file and partition it into segments of up to ``mss`` bytes each.

    Args:
        filename: Path to the file to read.
        mss: Maximum segment size in bytes.

    Returns:
        A list of byte strings, where each element contains up to ``mss`` bytes.
    """
    segments = []
    with open(filename, "rb") as infile:
        while True:
            chunk = infile.read(mss)
            if not chunk:
                break
            segments.append(chunk)
    return segments


def simple_ftp_client(
    server_host: str,
    server_port: int,
    input_filename: str,
    window_size: int,
    mss: int,
    timeout: float = DEFAULT_TIMEOUT,
    protocol: str = "gbn",
) -> float:
    """Send a file to the server using the Simple‐FTP ARQ protocol.

    This function reads the input file, segments it into MSS‐sized chunks,
    constructs packets, and transmits them reliably.  The ``protocol`` argument
    chooses between Go‐back‐N (``"gbn"``) and Selective Repeat (``"sr"``).  It
    measures and returns the total time taken from sending the first packet
    until the final ACK is received.

    Args:
        server_host: Hostname or IP of the server.
        server_port: UDP port on which the server listens.
        input_filename: Path to the file to transfer.
        window_size: Sliding window size.
        mss: Maximum segment size in bytes.
        timeout: Timeout interval in seconds for retransmissions.
        protocol: Either "gbn" (Go‐back‐N) or "sr" (Selective Repeat).

    Returns:
        The total transfer time in seconds.
    """
    protocol = protocol.lower()
    if protocol not in {"gbn", "sr"}:
        raise ValueError(f"Unsupported protocol '{protocol}'. Use 'gbn' or 'sr'.")

    # Read the file into segments
    segments = read_file_segments(input_filename, mss)
    total_segments = len(segments)

    # Prepare socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setblocking(False)  # Use non‐blocking I/O with select

    server_addr = (server_host, server_port)

    def send_data_packet(seq: int) -> None:
        """Send a single data packet with the given sequence number."""
        data = segments[seq]
        chksum = compute_checksum(data)
        packet = struct.pack("!IHH", seq, chksum, 0x5555) + data
        # Retry on EAGAIN for non-blocking sockets
        while True:
            try:
                sock.sendto(packet, server_addr)
                return
            except BlockingIOError:
                time.sleep(0.001)

    if protocol == "gbn":
        return _run_gbn(sock, segments, total_segments, window_size, timeout, send_data_packet)
    return _run_sr(sock, segments, total_segments, window_size, timeout, send_data_packet)


def _run_gbn(
    sock: socket.socket,
    segments: List[bytes],
    total_segments: int,
    window_size: int,
    timeout: float,
    send_data_packet,
) -> float:
    """Run the Go‐back‐N sender logic."""
    base = 0  # oldest unacknowledged packet
    next_seq = 0  # next sequence number to assign
    send_times: Dict[int, float] = {}  # map from sequence number to last send time

    # Continue until all segments are acknowledged
    start_time = time.time()
    while base < total_segments:
        # Send packets in the window
        while next_seq < base + window_size and next_seq < total_segments:
            send_data_packet(next_seq)
            send_times[next_seq] = time.time()
            next_seq += 1
        # Wait for ACKs or timeouts
        # Use select to wait on the socket for an ACK with a small timeout
        ready_to_read, _, _ = select.select([sock], [], [], 0.01)
        if ready_to_read:
            try:
                ack_packet, _ = sock.recvfrom(8)
            except (BlockingIOError, ConnectionResetError):
                ack_packet = None
            if ack_packet and len(ack_packet) >= 8:
                ack_seq, zero_field, flag = struct.unpack("!IHH", ack_packet[:8])
                # Process ACK if flag matches
                if flag == 0xAAAA:
                    # Only advance base if this ACK acknowledges a segment in the window
                    if base <= ack_seq < next_seq:
                        base = ack_seq + 1
                        # Remove send_times entries for acknowledged packets
                        # We remove all up to base
                        for seq in list(send_times.keys()):
                            if seq < base:
                                send_times.pop(seq, None)
        # Check for timeout on the oldest unacknowledged packet
        if base < next_seq:
            # Time since the packet at index 'base' was sent
            elapsed = time.time() - send_times.get(base, 0)
            if elapsed >= timeout:
                # Timeout occurred; retransmit all packets in window
                print(f"Timeout, sequence number = {base}")
                for seq in range(base, next_seq):
                    send_data_packet(seq)
                    send_times[seq] = time.time()
    end_time = time.time()
    sock.close()
    return end_time - start_time


def _run_sr(
    sock: socket.socket,
    segments: List[bytes],
    total_segments: int,
    window_size: int,
    timeout: float,
    send_data_packet,
) -> float:
    """Run the Selective Repeat sender logic."""
    base = 0
    next_seq = 0
    acked = [False] * total_segments
    send_times: Dict[int, float] = {}

    start_time = time.time()
    while base < total_segments:
        while next_seq < base + window_size and next_seq < total_segments:
            send_data_packet(next_seq)
            send_times[next_seq] = time.time()
            next_seq += 1

        ready_to_read, _, _ = select.select([sock], [], [], 0.01)
        if ready_to_read:
            try:
                ack_packet, _ = sock.recvfrom(8)
            except (BlockingIOError, ConnectionResetError):
                ack_packet = None
            if ack_packet and len(ack_packet) >= 8:
                ack_seq, zero_field, flag = struct.unpack("!IHH", ack_packet[:8])
                if flag == 0xAAAA and 0 <= ack_seq < total_segments:
                    acked[ack_seq] = True
                    send_times.pop(ack_seq, None)
                    while base < total_segments and acked[base]:
                        base += 1

        now = time.time()
        for seq, sent_at in list(send_times.items()):
            if not acked[seq] and now - sent_at >= timeout:
                print(f"Timeout, sequence number = {seq}")
                send_data_packet(seq)
                send_times[seq] = time.time()

    end_time = time.time()
    sock.close()
    return end_time - start_time


def main():
    if len(sys.argv) < 6 or len(sys.argv) > 8:
        print(
            "Usage: python simple_ftp_client.py <server_host> <server_port> <input_filename> <window_size> <MSS> [protocol] [timeout]",
            file=sys.stderr,
        )
        sys.exit(1)
    server_host = sys.argv[1]
    server_port = int(sys.argv[2])
    input_filename = sys.argv[3]
    window_size = int(sys.argv[4])
    mss = int(sys.argv[5])
    protocol = "gbn"
    timeout = DEFAULT_TIMEOUT
    # Parse optional trailing arguments: protocol and/or timeout (either order)
    for arg in sys.argv[6:]:
        val_lower = arg.lower()
        if val_lower in {"gbn", "sr"}:
            protocol = val_lower
        else:
            try:
                timeout = float(arg)
            except ValueError:
                print("Protocol must be 'gbn' or 'sr'; timeout must be numeric.", file=sys.stderr)
                sys.exit(1)
    # Run the client and ignore the returned time for standalone runs
    simple_ftp_client(server_host, server_port, input_filename, window_size, mss, timeout=timeout, protocol=protocol)


if __name__ == "__main__":
    main()
