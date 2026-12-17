#!/usr/bin/env python3
# lan_critters.py: a LAN joiner's own client units (critters, the river rows) come up with its rooms, though its
# World never ticks (docs/research/re/critters.md). A headless host and one joiner on 127.0.0.1:6113, both in the
# Rogue Encampment, which has critters: the joiner makes the same ones the host does.
# Usage: D2D=build/apps/d2d/d2d D2_MPQ_DIR=<mpqs> python3 tests/lan/lan_critters.py
import os, shutil, socket, subprocess, sys, tempfile, time
D2D = os.path.abspath(os.environ.get("D2D", "build/apps/d2d/d2d"))
DATA = os.environ.get("D2_MPQ_DIR") or os.path.expanduser("~/Workspace/private/diablo2")
if not os.path.exists(os.path.join(DATA, "d2data.mpq")):
    print(f"SKIP: no d2data.mpq in {DATA} (D2_MPQ_DIR)"); sys.exit(77)
# Under /tmp, not $TMPDIR: the control sockets' paths have to fit a sockaddr_un.
ROOT = tempfile.mkdtemp(prefix="lanc", dir="/tmp" if os.path.isdir("/tmp") else None)
procs = []

def ctl(path, command):
    sock = socket.socket(socket.AF_UNIX); sock.settimeout(10); out = b""
    try:
        sock.connect(path); sock.sendall((command + "\n").encode())
        while not out.endswith(b"\n") or not out.rsplit(b"\n", 2)[-2].startswith((b"ok", b"err")):
            data = sock.recv(65536)
            if not data: break
            out += data
    except OSError: pass
    finally: sock.close()
    return out.decode(errors="replace")

def run(name, args):
    cfg = f"{ROOT}/{name}"; ctlp = f"{cfg}/ctl"
    if os.path.exists(ctlp): os.remove(ctlp)
    p = subprocess.Popen([D2D, "--data", DATA, "--headless", "--devctl", ctlp, *args], stdout=open(f"{cfg}.log", "w"), stderr=subprocess.STDOUT,
                         cwd=ROOT, env={**os.environ, "XDG_CONFIG_HOME": cfg, "HOME": cfg})
    procs.append(p)
    for _ in range(400):
        if os.path.exists(ctlp) and ctl(ctlp, "ping").startswith("ok"): return p, ctlp
        if p.poll() is not None: break
        time.sleep(0.1)
    with open(f"{cfg}.log") as log: tail = log.read()[-600:]
    raise SystemExit(f"{name} didn't start:\n{tail}")

def critters(path): return sorted(l.split("\t")[0] for l in ctl(path, "debug critters").splitlines() if l != "ok")

try:
    for name in ("host", "Seat1"):
        user = f"{ROOT}/{name}/Library/Preferences/d2d" if sys.platform == "darwin" else f"{ROOT}/{name}/d2d"
        os.makedirs(f"{user}/save"); open(f"{user}/d2d.cfg", "w").write("video = 0\n")
    p, c = run("Seat1", ["--start-screen", "ingame", "--start-class", "4", "--start-name", "Seat1"]); time.sleep(2)
    ctl(c, "quit"); p.wait(15)
    _, H = run("host", ["--no-save", "--start-screen", "ingame", "--start-class", "1", "--start-name", "Host", "--host", "6113", "--seed", "4242"])
    time.sleep(3)
    _, S = run("Seat1", ["--start-screen", "charselect", "--connect", "127.0.0.1"])
    time.sleep(2); ctl(S, "click 689 555"); time.sleep(8)
    host_rows, seat_rows = critters(H), critters(S)
    print(f"host's critters {host_rows}, the joiner's {seat_rows}")
    ok = bool(host_rows) and seat_rows == host_rows
    print("ok" if ok else "FAIL: the joiner's critters aren't the host's")
    sys.exit(0 if ok else 1)
finally:
    for p in procs:
        if p.poll() is None: p.kill()
        p.wait()
    shutil.rmtree(ROOT, ignore_errors=True)
