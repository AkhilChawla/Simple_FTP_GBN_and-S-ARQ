Project 2 Quick Start (VCL + Laptop)
====================================

This guide captures the final steps to open UDP on the VCL VM, verify reachability, and run your Simple FTP tests between your laptop (client) and the VCL host (server).

Assumptions
-----------
- VCL host: `152.7.177.167`, user `achawla`
- UDP port: `7735`
- Repo files copied to `/home/achawla` on the VCL host
- Python 3 available on both machines

1) Allow UDP 7735 on the VCL VM
--------------------------------
Run on the VCL host (SSH):
```
sudo iptables -I INPUT 1 -p udp --dport 7735 -j ACCEPT
```
Note: This rule is not persistent across reboot; re-run after a restart. Confirm the rule:
```
sudo iptables -L INPUT -n --line-numbers | head -20
```

2) Verify UDP reachability
--------------------------
In one VCL shell, start a one-off listener:
```
python3 - <<'PY'
import socket
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.bind(("", 7735))
print("listening on 7735...")
data, addr = sock.recvfrom(2048)
print("got", len(data), "bytes from", addr, ":", data)
PY
```
From your laptop, send a test packet:
```
echo "udp test" | nc -u -w2 152.7.177.167 7735
```
You should see the message printed in the VCL shell. Ctrl+C the listener when done.

3) Start the Simple FTP server on VCL
-------------------------------------
Run on the VCL host:
```
nohup python3 /home/achawla/simple_ftp_server.py 7735 /home/achawla/received.bin 0.0 sr 64 > /home/achawla/server.log 2>&1 &
```
This listens on UDP 7735 with no loss, Selective Repeat, window 64.

4) Run the client from your laptop
----------------------------------
From the project directory on your laptop:
```
python simple_ftp_client.py 152.7.177.167 7735 sample_data.bin 64 600 sr 0.3
```
Adjust file, window, MSS, protocol, and timeout as needed. Use `0.3–0.5` seconds timeout for the VCL RTT.

5) Quick end-to-end test (commands)
-----------------------------------
- Start server (VCL): `nohup python3 /home/achawla/simple_ftp_server.py 7735 /home/achawla/received.bin 0.0 sr 64 > /home/achawla/server.log 2>&1 &`
- Run client (laptop): `python simple_ftp_client.py 152.7.177.167 7735 sample_data.bin 64 600 sr 0.3`
- Verify on VCL: `ls -lh /home/achawla/received.bin` and `tail -n 5 /home/achawla/server.log`

6) Generate plots
-----------------
`run_tasks.py` defaults to localhost (spawns a local server). Quick sanity graphs without waiting:
- Use a small file (e.g., set `generate_sample_file(..., 64*1024)`), reduce repeats/parameter lists in `run_tasks.py`.
- Run: `python run_tasks.py sr` (or `python run_tasks.py` for both protocols).
- Open: `open task1_window_size_sr.png task2_mss_sr.png task3_loss_probability_sr.png` (and the non-`_sr` files if you ran GBN).

To target the VCL server with `run_tasks.py`, add a `host` argument through `run_transfer`/experiment calls and set it to `152.7.177.167`, while keeping the VCL server running.
