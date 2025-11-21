"""
simple_ftp_server.py
====================

This module implements the receiving side of the Simple‐FTP protocol used for
CSC/ECE 573 Project 2.  The server listens on a UDP port (default 7735) and
implements either the Go‐back‐N or Selective Repeat ARQ protocol to reliably
receive a file from a client.  It drops data packets with a configurable
probability to simulate packet loss and prints a message whenever a packet is
discarded due to this probabilistic loss.  When a data packet is accepted, the
server verifies its checksum, writes the data to the output file, and sends an
ACK to the client.

Command line usage:

    python simple_ftp_server.py <port> <output_filename> <loss_probability> [protocol] [window_size]

Arguments:
    port              The UDP port number on which to listen (e.g. 7735).
    output_filename   The path of the file where received data will be written.
    loss_probability  A floating‐point number in (0,1) representing the
                      probability that a received data packet will be discarded.
    protocol          Optional selector: "gbn" (default) or "sr".
    window_size       Receiver window size for Selective Repeat (defaults to 64).

Example:

    # Start the server on port 7735, writing to received.bin with 5% packet loss
    python simple_ftp_server.py 7735 received.bin 0.05

The server prints a line of the form ``Packet loss, sequence number = X``
whenever a data packet with sequence number X is discarded by the
probabilistic loss service.  ACK packets consist of three fields: the 32‐bit
sequence number being acknowledged, a 16‐bit zero field, and a 16‐bit field
set to 0xAAAA (binary 1010101010101010) indicating an ACK packet.

The server runs indefinitely.  You should terminate it externally (e.g., via
Ctrl+C) when done.  For experiment automation, a parent process can spawn the
server as a subprocess and terminate it once the transfer is complete.
"""

import sys
import socket
import struct
import random

def compute_checksum(data: bytes) -> int:
    """Compute a 16‐bit Internet checksum over the given data.

    This function implements the checksum algorithm used by UDP.  It sums
    16‐bit words, adds any carry back into the sum, and returns the one's
    complement of the result.  If the length of the data is odd, a padding
    zero byte is appended for the purpose of checksum calculation.

    Args:
        data: The byte string over which the checksum is computed.

    Returns:
        The 16‐bit checksum as an integer in the range 0–0xFFFF.
    """
    # If the data length is odd, pad with a zero byte for checksum purposes
    if len(data) % 2 == 1:
        data += b"\x00"
    checksum = 0
    # Sum 16‐bit words
    for i in range(0, len(data), 2):
        word = (data[i] << 8) + data[i + 1]
        checksum += word
        # Fold any carry back into 16 bits
        checksum = (checksum & 0xFFFF) + (checksum >> 16)
    # One's complement
    return (~checksum) & 0xFFFF


def simple_ftp_server(
    port: int,
    output_filename: str,
    loss_probability: float,
    protocol: str = "gbn",
    window_size: int = 64,
) -> None:
    """Run the Simple‐FTP server on the specified port with the given loss probability.

    The server listens for data packets from a client, probabilistically
    discards them according to ``loss_probability``, verifies checksums and
    sequence numbers for packets that are not discarded, writes accepted data to
    the output file, and sends ACKs back to the client.  The server keeps
    running indefinitely.  It is intended to be terminated externally.

    Args:
        port: UDP port number on which to listen for incoming data packets.
        output_filename: Path to the file where received data will be written.
        loss_probability: Probability in (0,1) that a received data packet
            will be discarded (simulated packet loss).
        protocol: Either "gbn" (Go‐back‐N) or "sr" (Selective Repeat).
        window_size: Receiver window size used for Selective Repeat.
    """
    protocol = protocol.lower()
    if protocol not in {"gbn", "sr"}:
        raise ValueError(f"Unsupported protocol '{protocol}'. Use 'gbn' or 'sr'.")

    # Create a UDP socket and bind to the specified port on all interfaces
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("", port))

    # Sequence number expected next
    expected_seq = 0
    # Buffer for Selective Repeat: map sequence numbers to payload bytes
    recv_buffer = {}

    # Open the output file in binary write mode
    with open(output_filename, "wb") as outfile:
        # Run until externally terminated
        while True:
            try:
                packet, addr = sock.recvfrom(65535)
            except KeyboardInterrupt:
                # Gracefully terminate on Ctrl+C
                break
            if not packet:
                continue
            # Simulate packet loss
            if random.random() <= loss_probability:
                # Extract the sequence number for reporting
                if len(packet) >= 4:
                    seq_num = struct.unpack("!I", packet[:4])[0]
                    print(f"Packet loss, sequence number = {seq_num}")
                continue
            # Parse header fields
            if len(packet) < 8:
                # Not enough bytes for header; ignore
                continue
            seq_num, recv_checksum, flag = struct.unpack("!IHH", packet[:8])
            data = packet[8:]
            # Only process data packets (flag 0x5555)
            if flag != 0x5555:
                continue
            calculated_checksum = compute_checksum(data)
            if protocol == "gbn":
                if calculated_checksum == recv_checksum and seq_num == expected_seq:
                    # Accept packet: write data, send ACK, increment expected
                    outfile.write(data)
                    outfile.flush()
                    ack_packet = struct.pack("!IHH", seq_num, 0, 0xAAAA)
                    sock.sendto(ack_packet, addr)
                    expected_seq += 1
                # If packet is out of order or corrupted, do nothing per project spec
            else:  # Selective Repeat
                if calculated_checksum != recv_checksum:
                    continue
                window_start = expected_seq
                window_end = expected_seq + window_size
                if seq_num < window_start:
                    # Already delivered; re-ACK to help the sender
                    ack_packet = struct.pack("!IHH", seq_num, 0, 0xAAAA)
                    sock.sendto(ack_packet, addr)
                    continue
                if seq_num >= window_end:
                    # Outside receive window; drop silently
                    continue
                # In-window packet: ACK immediately and buffer if new
                ack_packet = struct.pack("!IHH", seq_num, 0, 0xAAAA)
                sock.sendto(ack_packet, addr)
                if seq_num not in recv_buffer:
                    recv_buffer[seq_num] = data
                # Deliver any newly in-order data
                while expected_seq in recv_buffer:
                    outfile.write(recv_buffer.pop(expected_seq))
                    outfile.flush()
                    expected_seq += 1

    # Close the socket when finished
    sock.close()


def main():
    if len(sys.argv) not in (4, 5, 6):
        print(
            "Usage: python simple_ftp_server.py <port> <output_filename> <loss_probability> [protocol] [window_size]",
            file=sys.stderr,
        )
        sys.exit(1)
    port = int(sys.argv[1])
    output_filename = sys.argv[2]
    loss_probability = float(sys.argv[3])
    protocol = sys.argv[4] if len(sys.argv) >= 5 else "gbn"
    window_size = int(sys.argv[5]) if len(sys.argv) == 6 else 64
    # Seed the random number generator for repeatability if desired
    random.seed()
    simple_ftp_server(port, output_filename, loss_probability, protocol=protocol, window_size=window_size)


if __name__ == "__main__":
    main()
