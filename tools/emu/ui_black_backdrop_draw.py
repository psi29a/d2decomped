# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00494eb0 (ui_black_backdrop_draw) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python ui_black_backdrop_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00494eb0

FUN_00494eb0 takes no arguments (plain RET). It calls black_index_init
(FUN_00499e30), loads palette byte DAT_007beef8 and screen dimensions
DAT_0071146c (width) and DAT_00711470 (height), and calls gfx_rect_size_draw
(FUN_0046efd0) at (0, 0) with size (width, height - 0x31), color byte, and
blend mode 1.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x494EB0
BLACK_INIT = 0x499E30
DRAW_RECT = 0x46EFD0
DAT_W = 0x71146C
DAT_H = 0x711470
DAT_COL = 0x7BEEF8
LIMIT = 1000


class Rig:
    def __init__(self, machine, col_after_init):
        self.reset(col_after_init)
        machine.hook(BLACK_INIT, self.on_init, 0)
        machine.hook(DRAW_RECT, self.on_draw, 4)

    def reset(self, col_after_init):
        self.col_after_init = col_after_init
        self.log = []

    def on_init(self, e):
        self.log.append(("init",))
        e.mu.mem_write(DAT_COL, bytes([self.col_after_init & 0xFF]))
        return 0

    def on_draw(self, e):
        self.log.append((
            "draw",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
            e.arg(2),
            e.arg(3),
        ))
        return 0


def predict(case):
    return [
        ("init",),
        ("draw", 0, 0, case["w"], (case["h"] - 0x31) & 0xFFFFFFFF, case["col"] & 0xFF, 1),
    ]


MUTATIONS = {
    "skips_init": "does not call black_index_init before drawing",
    "no_height_sub": "passes full height without subtracting 0x31",
    "wh_swapped": "swaps width and height",
    "blend_zero": "passes blend mode 0 instead of 1",
    "color_sign_ext": "sign-extends color byte instead of zero-extending",
}


def mutated_predict(name, case):
    log = [] if name == "skips_init" else [("init",)]
    h = case["h"] if name == "no_height_sub" else ((case["h"] - 0x31) & 0xFFFFFFFF)
    w = case["w"]
    if name == "wh_swapped":
        w, h = h, w
    col = case["col"] & 0xFF
    if name == "color_sign_ext" and (col & 0x80):
        col |= 0xFFFFFF00
    blend = 0 if name == "blend_zero" else 1
    log.append(("draw", 0, 0, w, h, col, blend))
    return log


FIXED_CASES = [
    {"w": 800, "h": 600, "col": 0x00},
    {"w": 640, "h": 480, "col": 0x85},
]


def make_case(rng):
    return {
        "w": rng.choice([640, 800, 1024, rng.randrange(100, 2000)]),
        "h": rng.choice([480, 600, 768, rng.randrange(100, 2000)]),
        "col": rng.randrange(0, 256),
    }


def run_case(machine, case):
    machine.w32(DAT_W, case["w"])
    machine.w32(DAT_H, case["h"])
    machine.mu.mem_write(DAT_COL, bytes([0]))
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case["col"])
        machine._oracle_rig = rig
    else:
        rig.reset(case["col"])
    machine.call(FUNC, limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return rig.log


def check_exe(path):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe sha256: {digest}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=64)
    ap.add_argument("--seed", type=int, default=0x494EB0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    check_exe(args.exe)

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES) + [make_case(rng) for _ in range(args.count)]
    machine = emu.Emu(args.exe)

    for i, case in enumerate(cases):
        got = run_case(machine, case)
        want = predict(case)
        if got != want:
            raise SystemExit(f"case {i} mismatch: got={got} want={want} case={case}")

    if args.mutation_check:
        for name, desc in MUTATIONS.items():
            killed = False
            for case in cases:
                if run_case(machine, case) != mutated_predict(name, case):
                    killed = True
                    break
            if not killed:
                raise SystemExit(f"mutation survived: {name} ({desc})")
        print(f"PASS: {len(cases)} cases, {len(MUTATIONS)}/{len(MUTATIONS)} mutations killed")
    else:
        print(f"PASS: {len(cases)} cases")


if __name__ == "__main__":
    main()
