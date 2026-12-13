# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0047e770 (minipanel_anchor_draw) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python minipanel_anchor_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0047e770

FUN_0047e770 takes the selector in ESI and dispatches one anchored mini-panel draw
through the driver table. A null selector returns immediately; any other value first
zeroes a 0x48 scratch on its frame with the fill helper at FUN_00681ef0, overwrites one
dword of it (offsets 52..55) with the panel pointer read from [0x7bc960], and then —
only for selector 1..3 — computes one anchor from
the screen globals 0x71146c (width W) and 0x711470 (height H) around their midpoint,
shifted by constants the single-player flag at 0x7bc978 picks between:

| Selector | x                                       | y          |
|----------|-----------------------------------------|------------|
| 1        | mid(W) − 0xcd                           | H − 0x2f   |
| 2        | mid(W) − (flag ? 0x4a : 0x54) − 3       | H − 0x2f   |
| 3        | mid(W) + (flag ? 0x38 : 0x23) − 2       | H − 0x2f   |

and pushes the scratch, that x, that y, −1, 5 and 0 into FUN_004f6480, which relays six
stack arguments to slot +0x84 of the table at DAT_007c8cc0 (video-drivers.md). The two
flagged anchors match the mini-panel row description in frontier-ring.md (`W/2 + 0x38` /
`+ 0x23`, `W/2 − 0x4a − 3` / `− 0x54 − 3`). XrefsTo for the entry came back empty
(measured 2026-12-10), so no caller pins it further.

## The oracle

The body itself runs for real — it is arithmetic plus one helper call, and neither path
reaches an import. Two callees get hooked: FUN_00681ef0, the zero fill of the scratch,
because unicorn leaves its STOSD.REP unrolled (measured 2026-12-10 — one dword stored
where eighteen belong), so the hook performs the fill in Python with the same dst / val /
n reading; and FUN_004f6480, whose slot +0x84 relay would start drawing textures,
recorded with its six stack arguments. Each case sets W, H and the flag, calls with one
selector and checks the recorded x / y / constants against a Python model of the
midpoint rule (sign-extended CDQ included), that the scratch came back filled with
zeroes, and that selectors outside 1..3 record no call. The scratch check models the
whole byte string: zeroes from the fill plus one dword the dead store at 0x47e799
writes over offsets 52..55 with the panel pointer it read from [0x7bc960]. Mutants
`flag_ignored`, `swap_selectors`, `scratch_half_zeroed` and `anchor_off_by_two` plant
the flag-blind offsets, a selector swap, a half-size zero fill and a two-pixel anchor
slip; each is caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x47E770
ZERO_FILL = 0x681EF0     # dst/val/n zero fill (e.arg reading, see docstring); hooked here
DRAW_AT = 0x4F6480       # relays six stack args to driver-table slot +0x84; hooked here
WIDTH = 0x71146C
HEIGHT = 0x711470
SINGLE_PLAYER = 0x7BC978
PANEL_PTR = 0x7BC960     # read into a dead slot; a nonzero value keeps the load honest
SCRATCH = 0x48


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _s32(v):
    return v - 0x100000000 if v >= 0x80000000 else v


def midpoint(width_u):
    """The disasm's CDQ/SUB/SAR chain on [0x71146c], bit for bit."""
    edx = -1 if _s32(width_u) < 0 else 0
    return _s32(_u32(width_u - edx)) >> 1     # Python >> matches SAR on the signed view


def anchor(selector, flag, width_u, height_u):
    """(x, y) for selectors 1..3; None when the selector draws nothing."""
    mid = midpoint(width_u)
    if selector == 1:
        x = _u32(mid - 0xCD)
    elif selector == 2:
        x = _u32(mid - (0x4A if flag else 0x54) - 3)
    elif selector == 3:
        x = _u32(mid + (0x38 if flag else 0x23) - 2)
    else:
        return None
    return x, _u32(height_u - 0x2F)


def pick_case(rng):
    """One (selector, W, H, flag) combination, biased to cover both flags."""
    selector = rng.choice((0, 1, 2, 3, rng.randrange(4, 64)))
    width = rng.choice((800, -800, 640, -1))
    height = rng.choice((600, -600, 480, 1))
    flag = rng.randrange(2)
    return selector, _u32(width), _u32(height), flag


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.fills = []

    def install(self):
        m = self.machine

        def on_fill(e):
            dst, val, n = _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))
            self.fills.append((dst, val, n))
            if n:                              # the game's STOSD.REP is unrolled by unicorn
                m.mu.mem_write(dst, bytes((val & 0xFF,) * min(n, 0x48)))
            return _u32(val)                   # the real one answers with the fill byte

        def on_draw(e):
            self.calls.append(tuple(_u32(e.arg(i)) for i in range(6)))
            return 1                           # the real one returns a cull-ish answer; unused

        m.hook(ZERO_FILL, on_fill, 0)          # bare RET; the caller does ADD ESP,0xc
        m.hook(DRAW_AT, on_draw, 6)


def build(machine, rng):
    selector, width, height, flag = pick_case(rng)
    machine.w32(WIDTH, width)
    machine.w32(HEIGHT, height)
    machine.w32(SINGLE_PLAYER, flag)
    panel_ptr = _u32(machine.alloc(0x48))      # the dead store lands this in the scratch
    machine.w32(PANEL_PTR, panel_ptr)
    return dict(selector=selector, width=width, height=height, flag=flag,
                panel_ptr=panel_ptr)


def verify(machine, rig, cfg, claim=None):
    rig.calls.clear()
    rig.fills.clear()
    machine.call(FUNC, limit=2000, regs={"esi": cfg["selector"]})   # eax carries no meaning here

    if cfg["selector"] == 0:                   # a null selector returns before anything
        if rig.calls or rig.fills:
            raise CaseFailure(f"selector 0 recorded {len(rig.calls)} call(s), "
                              f"{len(rig.fills)} fill(s)")
        return

    # each non-null selector fills the scratch first; only 1..3 dispatch
    if len(rig.fills) != 1 or _u32(rig.fills[0][1]) != 0 or _u32(rig.fills[0][2]) != SCRATCH:
        raise CaseFailure(f"zero fill recorded {rig.fills}, want one (val 0, n 0x48)")
    if cfg["selector"] not in (1, 2, 3):       # out of range: the fill ran, nothing dispatched
        if rig.calls:
            raise CaseFailure(f"selector {cfg['selector']} recorded {len(rig.calls)} call(s)")
        return
    if len(rig.calls) != 1:
        raise CaseFailure(f"selector {cfg['selector']} recorded {len(rig.calls)} call(s), want 1")
    buf, x, y, c3, c4, c5 = rig.calls[0]

    flag = cfg["flag"]
    if claim == "flag_ignored":                # plant the flag-blind offsets
        flag = 0
    if claim == "swap_selectors" and cfg["selector"] in (2, 3):   # plant 2 and 3 swapped
        selector = {2: 3, 3: 2}[cfg["selector"]]
    else:
        selector = cfg["selector"]

    want_x, want_y = anchor(selector, flag, cfg["width"], cfg["height"])
    if claim == "anchor_off_by_two":           # plant a two-pixel slip on the anchor
        want_x = _u32(want_x + 2)

    if (x, y) != (_u32(want_x), _u32(want_y)):
        raise CaseFailure(f"anchor x=0x{x:08x} y=0x{y:08x}, "
                          f"want 0x{_u32(want_x):08x}/0x{_u32(want_y):08x}")
    if c3 != _u32(-1) or c4 != 5 or c5 != 0:
        raise CaseFailure(f"tail args 0x{c3:08x},0x{c4:x},0x{c5:x} want 0xffffffff,5,0")

    # the fill zeroes 0x48 bytes, then 0x47e799's dead store overwrites offsets 52..55
    # with the panel pointer read from [0x7bc960]
    want_scratch = bytearray(SCRATCH)
    want_scratch[52:56] = struct.pack("<I", cfg["panel_ptr"] & 0xFFFFFFFF)
    scratch = machine.read(buf, SCRATCH)       # the hooked fill's real work
    if claim == "scratch_half_zeroed":         # plant a zero fill of only half the buffer
        want_scratch[SCRATCH // 2:] = bytes((0xA5,) * (SCRATCH - SCRATCH // 2))
        want_scratch[52:56] = struct.pack("<I", cfg["panel_ptr"] & 0xFFFFFFFF)
    if scratch != bytes(want_scratch):
        raise CaseFailure("scratch does not match the fill plus the dead-store dword")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261278)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    rng = random.Random(args.seed)
    made = 0
    while made < args.count:
        cfg = build(machine, rng)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (seed {args.seed}, case {made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_0047e770 minipanel_anchor_draw")

    if args.mutation_check:
        claims = ("flag_ignored", "swap_selectors", "scratch_half_zeroed", "anchor_off_by_two")
        claim_rng = random.Random(args.seed + 1)
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 400:
                cfg = build(machine, claim_rng)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_0047e770.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()