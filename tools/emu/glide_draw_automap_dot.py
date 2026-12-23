#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0050bd30: Draw an 8-pixel Glide automap dot at (EBX, EDI) with color EAX.

    cd tools/emu && .venv/bin/python glide_draw_automap_dot.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0050bd30
"""

import argparse
import hashlib
import random
import struct
import sys
from pathlib import Path

import emu

if not __debug__:
    sys.exit("glide_draw_automap_dot.py requires assertions; do not use python -O")

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0050BD30
G_FN_COLOR = 0x0087EFA0
G_FN_POINT = 0x0087EAA0
DX = (1, 2, 0, 1, 2, 3, 1, 2)
DY = (0, 0, 1, 1, 1, 1, 2, 2)
CALL_LIMIT = 20000

CLAIMS = (
    "skip_color_call",
    "wrong_point_count_seven",
    "swap_x_and_y_offsets",
    "omit_base_x",
    "omit_base_y",
    "wrong_first_offset",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def f32(i):
    return struct.unpack("<f", struct.pack("<f", float(s32(i))))[0]


def fixed_cases():
    return [
        (0xFFFFFFFF, 0, 0),
        (0xFF00FF00, 100, 200),
        (0x80123456, -10, -20),
        (0x00000000, 640, 480),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (rng.getrandbits(32), rng.randint(-1000, 2000), rng.randint(-1000, 2000))
        for _ in range(count)
    ]


def model(color, x, y, defect=None):
    ev = []
    if defect != "skip_color_call":
        ev.append(("color", color & 0xFFFFFFFF))
    n = 7 if defect == "wrong_point_count_seven" else 8
    dxs = DY if defect == "swap_x_and_y_offsets" else DX
    dys = DX if defect == "swap_x_and_y_offsets" else DY
    bx = 0 if defect == "omit_base_x" else x
    by = 0 if defect == "omit_base_y" else y
    for i in range(n):
        ox = 0 if (defect == "wrong_first_offset" and i == 0) else dxs[i]
        oy = dys[i]
        ev.append(("point", f32(bx + ox), f32(by + oy)))
    return tuple(ev)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x50BD30)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": []}

    def on_color(e):
        state["events"].append(("color", e.arg(0)))
        return 0

    def on_point(e):
        p = e.arg(0)
        fx, fy = struct.unpack("<ff", e.read(p, 8))
        state["events"].append(("point", fx, fy))
        return 0

    st_c = emu.STUB + 16 * (len(machine.slots) + 1)
    machine.slots[st_c] = ("grConstantColorValue", lambda e: (on_color(e), 1))
    st_p = emu.STUB + 16 * (len(machine.slots) + 1)
    machine.slots[st_p] = ("grDrawPoint", lambda e: (on_point(e), 1))
    machine.w32(G_FN_COLOR, st_c)
    machine.w32(G_FN_POINT, st_p)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for color, x, y in cases:
        state["events"] = []
        machine.call(
            FUNC,
            regs={"eax": color & 0xFFFFFFFF, "ebx": x & 0xFFFFFFFF, "edi": y & 0xFFFFFFFF},
            limit=CALL_LIMIT,
        )
        act = tuple(state["events"])
        actuals.append(act)
        exp = model(color, x, y)
        assert act == exp, f"mismatch {(color, x, y)}: got {act}, exp {exp}"

    if args.mutation_check:
        for claim in CLAIMS:
            caught = any(
                model(*c, defect=claim) != act
                for c, act in zip(cases, actuals)
            )
            assert caught, f"mutation not caught: {claim}"
        print(f"OK {len(cases)} cases, {len(CLAIMS)}/{len(CLAIMS)} mutations caught")
    else:
        print(f"OK {len(cases)} cases")


if __name__ == "__main__":
    main()
