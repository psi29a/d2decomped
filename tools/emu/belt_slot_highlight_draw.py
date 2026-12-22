#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004978d0: Draw a 29x29 highlight box over a belt slot unless ESI == 2.

    cd tools/emu && .venv/bin/python belt_slot_highlight_draw.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004978d0
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004978D0
HUD_INIT = 0x004972B0
BELT_RECT = 0x00660D10
GFX_DRAW = 0x0046EFD0
G_722354 = 0x00722354
G_7A5218 = 0x007A5218
COL_TABLE = 0x007BEF6C
CALL_LIMIT = 20000

CLAIMS = (
    "draw_when_esi_2",
    "skip_hud_init",
    "wrong_box_size",
    "wrong_rect_y_field",
    "wrong_colour_byte",
    "swap_belt_globals",
)


def model(esi_idx, slot, g1, g2, rect_vals, col_byte, defect=None):
    events = []
    if defect != "skip_hud_init":
        events.append(("hud_init",))
    if esi_idx == 2 and defect != "draw_when_esi_2":
        return tuple(events)
    a1, a2 = (g2, g1) if defect == "swap_belt_globals" else (g1, g2)
    events.append(("rect", a1, a2, slot))
    w = 0x1E if defect == "wrong_box_size" else 0x1D
    y = rect_vals[1] if defect == "wrong_rect_y_field" else rect_vals[2]
    cb = (col_byte ^ 1) & 0xFF if defect == "wrong_colour_byte" else (col_byte & 0xFF)
    events.append(("draw", rect_vals[0], y, w, 0x1D, cb, 0))
    return tuple(events)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4978D0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "rect": (0, 0, 0, 0)}

    def on_hud(e):
        state["events"].append(("hud_init",))
        return 0

    def on_rect(e):
        state["events"].append(("rect", e.arg(0), e.arg(1), e.arg(3)))
        e.mu.mem_write(e.arg(2), struct.pack("<4I", *state["rect"]))
        return 0

    def on_draw(e):
        state["events"].append((
            "draw",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
            e.arg(2),
            e.arg(3),
        ))
        return 0

    machine.hook(HUD_INIT, on_hud, 0)
    machine.hook(BELT_RECT, on_rect, 4)
    machine.hook(GFX_DRAW, on_draw, 4)

    rng = random.Random(args.seed)
    cases = [
        (2, 0, 0x11, 0x22, (10, 20, 30, 40), 0xAB),
        (0, 3, 0x11, 0x22, (10, 20, 30, 40), 0x55),
        (1, 7, 0x33, 0x44, (100, 200, 300, 400), 0xFF),
        (3, 15, 0x55, 0x66, (1, 2, 3, 4), 0x00),
    ]
    for _ in range(args.count):
        esi_idx = rng.choice((0, 1, 2, 3, 4, 5))
        rect_vals = tuple(rng.getrandbits(32) for _ in range(4))
        cases.append((esi_idx, rng.randint(0, 15), rng.getrandbits(32), rng.getrandbits(32), rect_vals, rng.randint(0, 255)))

    actuals = []
    for esi_idx, slot, g1, g2, rect_vals, col_byte in cases:
        machine.w32(G_722354, g1)
        machine.w32(G_7A5218, g2)
        machine.mu.mem_write(COL_TABLE + esi_idx, bytes([col_byte]))
        state["events"].clear()
        state["rect"] = rect_vals
        machine.call(FUNC, slot, regs={"esi": esi_idx}, limit=CALL_LIMIT)
        actuals.append(tuple(state["events"]))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
