#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Whole in-game frames painted by the GPU against the same frames painted by the CPU.

Usage: renderer_d2d.py <path-to-d2d> [folder for a picture a stop]

Plays through towns, the wild, dungeons and every panel with --renderer on
each of --list-renderers, and has d2d compare a frame at each stop (the
`renderer` verb). Skips without game data, or with no GPU d2d can use.
"""
import atexit
import concurrent.futures
import os
import subprocess
import sys
import tempfile
import time

import devctl_client

d2d = os.path.abspath(sys.argv[1])
shots = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else ""
data = os.environ.get("D2_MPQ_DIR", os.path.expanduser("~/Workspace/private/diablo2"))
if not os.path.exists(os.path.join(data, "d2data.mpq")):
    print(f"SKIP: {data}/d2data.mpq not found")
    sys.exit(77)

STOPS = ["info", "key i", "key c", "move 300 220", "key i", "key c", "key t", "key t", "key q", "key q", "key h", "key h", "key Tab",
         "debug automap", "key Tab", "key Escape", "key Escape", "debug chat hello: there", "debug rain 1", "debug rain 2",
         "debug goto 3", "debug alt on", "rclick 500 250", "debug kill 5", "debug collision", "debug goto 37", "key i", "key i",
         "debug goto 40", "debug goto 75", "debug goto 103", "debug goto 109", "debug goto 131",
         # A pad's: its trays and hint, wheels, tabs, framed boxes, enlarged names and descriptions.
         "debug goto 1; debug skillpts 3; debug points 98 1; pad 0 plug; pad 0 axis rightx .5; pad 0 axis rightx 0", "pad 0 lefttrigger down", "pad 0 lefttrigger up",
         "pad 0 back down; wait; wait; wait; wait; wait", "pad 0 back up; pad 0 axis rightx 1", "pad 0 axis rightx 0; pad 0 b down; pad 0 b up", "pad 0 start down; pad 0 start up",
         "debug give r01; debug give r02; debug give cap; debug alt on; wait", "debug alt off; pad 0 rightstick down; pad 0 rightstick up", "pad 0 b down; pad 0 b up",
         "pad 0 start down; pad 0 start up", "pad 0 dpup down; pad 0 dpup up; pad 0 dpup down; pad 0 dpup up", "pad 0 dpup down; pad 0 dpup up; pad 0 dpup down; pad 0 dpup up", "pad 0 dpup down; pad 0 dpup up", "pad 0 dpleft down; pad 0 dpleft up",
         "pad 0 leftshoulder down; pad 0 leftshoulder up", "pad 0 leftshoulder down; pad 0 leftshoulder up", "pad 0 b down; pad 0 b up",
         "debug typing hello; pad 0 dpright down; pad 0 dpright up", "pad 0 leftstick down; pad 0 leftstick up", "pad 0 b down; pad 0 b up", "debug die"]


def play(renderer, width):
    home = tempfile.mkdtemp(prefix="d2d_renderer_")
    user, env = devctl_client.isolated(home)
    os.makedirs(user, exist_ok=True)
    with open(os.path.join(user, "d2d.cfg"), "w") as config:
        config.write(f"pad_skill_buttons = 1\npad_text_size = {0 if width == 800 else 2}\n")
    env.setdefault("SDL_VIDEO_DRIVER", "offscreen")          # the dummy driver has no surface for a GPU
    sock_path = os.path.join(home, "s")
    proc = subprocess.Popen([d2d, "--headless", "--frame-clock", "stepping", "--no-save", "--no-video", "--seed", "3", "--data", data, "--devctl", sock_path,
                             "--start-screen", "ingame", "--start-class", "2", "--view-width", str(width), "--renderer", renderer], env=env, stdout=subprocess.DEVNULL)
    atexit.register(lambda: proc.poll() is None and proc.kill())

    def cmd(line):
        with devctl_client.connect(sock_path, 20) as sock:
            sock.sendall((line + "\n").encode())
            out = ""
            while not out.endswith("\n") or not out.rsplit("\n", 2)[-2].startswith(("ok", "err")):
                chunk = sock.recv(65536)
                assert chunk, f"{line!r}: connection closed after {out!r}"
                out += chunk.decode()
        assert not out.rsplit("\n", 2)[-2].startswith("err"), f"{line!r} -> {out!r}"
        return out

    def frames(count):
        frame = lambda: int(cmd("info").split("frame=")[1].split()[0])
        want, deadline = frame() + count, time.time() + 30
        while frame() < want:
            assert time.time() < deadline, f"stuck waiting for frame {want}"
            time.sleep(0.002)

    deadline = time.time() + 60
    while not os.path.exists(sock_path):
        assert proc.poll() is None and time.time() < deadline, "d2d didn't start"
        time.sleep(0.05)
    while "screen=ingame" not in cmd("state"):
        assert time.time() < deadline, "no game"
        time.sleep(0.05)
    before = 0
    for stop in STOPS:
        for line in stop.split("; "):
            if line != "wait":
                cmd(line)
            frames(6)
        cmd("renderer")
        frames(2)
        name, compared, wrong = cmd("renderer").split()[1:4]     # asks for one more too
        frames(2)
        assert name == renderer, f"{name} paints, not {renderer}: see its log above"
        if shots:
            cmd(f"screenshot {os.path.join(shots, f'{width}_{before:03d}.png')}")
        assert wrong == "wrong=0", f"{stop!r}, {width} wide: {wrong} pixels"
        assert int(compared.split("=")[1]) > before, f"{stop!r}: no frame compared"
        before = int(compared.split("=")[1])
    cmd("renderer software")                                     # as if the GPU had failed: the game goes on without it
    frames(4)
    assert cmd("renderer").split()[1] == "software"
    after = os.path.join(shots or home, f"{width}_software.png")
    cmd(f"screenshot {after}")
    assert os.path.getsize(after) > 50_000, "nothing drawn after the GPU was given up"
    cmd("quit")
    assert proc.wait(20) == 0, f"d2d ended with {proc.returncode}"
    return before


usable = subprocess.run([d2d, "--list-renderers"], env=dict(os.environ, SDL_VIDEO_DRIVER=os.environ.get("SDL_VIDEO_DRIVER", "offscreen")),
                        stdout=subprocess.PIPE, text=True, timeout=60, check=True).stdout.split()
assert usable[0] == "software", usable
if len(usable) == 1:
    print("SKIP: no GPU d2d can use")
    sys.exit(77)
runs = [(gpu, width) for gpu in usable[1:] for width in (800, 1200)]
with concurrent.futures.ThreadPoolExecutor(2) as pool:
    for (gpu, wide), count in zip(runs, pool.map(lambda run: play(*run), runs)):
        print(f"OK: {gpu}, {wide} wide: {count} frames, every pixel the CPU's")
