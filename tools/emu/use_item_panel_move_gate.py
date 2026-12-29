# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00489060 (use_item_panel_move_gate) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python use_item_panel_move_gate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00489060

FUN_00489060 takes one stack argument, a message record, and returns with
`ret 4` (78 bytes, 0x489060..0x4890aa). act1-end.md:212 gives it in the
use-item panel's move handler: it keeps the mouse globals and, inside one
rectangle, hands the message on. Measured body:

1. x = zero-extended word `[record+0xc]`, y = zero-extended word
   `[record+0xe]`; both go to `DAT_007bca4c` and `DAT_007bcbd8`, written
   whatever the box tests answer.
2. The hit needs signed `DAT_007bcaa0 <= x < DAT_007bcaa4` and
   `DAT_007bcaa8 <= y <= DAT_007bcaac` (JL on the low bounds, JGE/JG on the
   high ones — box A of cube_screen_region_pick.md). A hit calls
   `FUN_004873a0(record)` and answers 1; a miss answers 0.

## The oracle

Each case plants the four bound globals and a sentinel in the two mouse
globals, then calls with a record holding one coordinate pair;
`FUN_004873a0` is hooked (one stack word) to record its argument. The
observations are EAX, EIP, ESP, both mouse globals and the call trace against
a model from the disassembly. Mutants `upper_x_inclusive`, `y_lower_exclusive`,
`y_upper_exclusive`, `bounds_unsigned`, `store_only_on_hit` and
`coords_sign_extended` plant model faults; each is caught at the default count
and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x489060
NAME = "use_item_panel_move_gate"
BOX_TABLE = 0x4873A0           # FUN_004873a0, one stack word: the record
X_GLOBAL = 0x7BCA4C            # where the record's x lands whatever the tests say
Y_GLOBAL = 0x7BCBD8            # ... and y
BOX_BOUNDS = (0x7BCAA0, 0x7BCAA4, 0x7BCAA8, 0x7BCAAC)  # x lo, x hi, y lo, y hi
SENTINEL = 0xC0FFEE00          # what the two mouse globals hold before the call
REC_SIZE = 48                  # the record's watched size
LIMIT = 200                    # a straight line plus one hooked call
STOCK = ("55" "8bec" "8b5508" "0fb7420c" "3b05a0ca7b00" "0fb74a0e"
         "a34cca7b00" "890dd8cb7b00" "7c27" "3b05a4ca7b00" "7d1f"
         "3b0da8ca7b00" "7c17" "3b0dacca7b00" "7f0f" "52" "e801e3ffff"
         "b801000000" "5d" "c20400" "33c0" "5d" "c20400")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK)
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; each case plants the bounds and hooks the box walker."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.record_block = machine.alloc(REC_SIZE + 32)
        self.calls = []
        machine.hook(BOX_TABLE, lambda current: self.calls.append(
            current.arg(0)) or 0, 1)

    def run(self, case):
        (seed, bounds, cursor_x, cursor_y) = case
        machine = self.machine
        for index, bound in enumerate(bounds):
            machine.w32(BOX_BOUNDS[index], bound & 0xFFFFFFFF)
        machine.w32(X_GLOBAL, SENTINEL)
        machine.w32(Y_GLOBAL, SENTINEL)
        record = self.record_block + 16
        machine.w32(record, 0)
        machine.w32(record + 0xC, cursor_x & 0xFFFF)
        machine.w32(record + 0xE, cursor_y & 0xFFFF)
        self.calls = []
        result = machine.call(ADDR, record, limit=LIMIT)
        return {"eax": result,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "gx": machine.r32(X_GLOBAL),
                "gy": machine.r32(Y_GLOBAL),
                "calls": tuple(self.calls)}


def model(rig, case, mutation=None):
    """What FUN_00489060 should answer: the box tests and their writes."""
    (seed, bounds, cursor_x, cursor_y) = case
    x_min, x_max, y_min, y_max = (bound & 0xFFFFFFFF for bound in bounds)
    point_x, point_y = cursor_x & 0xFFFF, cursor_y & 0xFFFF
    if mutation == "coords_sign_extended":
        def sign(word):
            return word - 0x10000 if word >= 0x8000 else word
        point_x, point_y = sign(point_x), sign(point_y)
    if mutation == "bounds_unsigned":
        low_x = point_x >= x_min
        high_x = point_x < x_max
        low_y = point_y >= y_min
        high_y = point_y <= y_max
    else:
        def signed(value):
            return value - 0x100000000 if value >= 0x80000000 else value
        px, py = point_x, point_y
        low_x = signed(px) >= signed(x_min)
        high_x = signed(px) < signed(x_max) if mutation != "upper_x_inclusive" \
            else signed(px) <= signed(x_max)
        low_y = signed(py) > signed(y_min) if mutation == "y_lower_exclusive" \
            else signed(py) >= signed(y_min)
        high_y = signed(py) < signed(y_max) if mutation == "y_upper_exclusive" \
            else signed(py) <= signed(y_max)
    hit = low_x and high_x and low_y and high_y
    stored_x, stored_y = (point_x, point_y)
    if mutation == "store_only_on_hit" and not hit:
        stored_x, stored_y = SENTINEL, SENTINEL
    return {"eax": int(hit),
            "eip": emu.RET_MAGIC,
            # RET 4 pops the word; ESP ends at the call base.
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000,
            "gx": stored_x & 0xFFFFFFFF,
            "gy": stored_y & 0xFFFFFFFF,
            "calls": (rig.record_block + 16,) if hit else ()}


def fixed_cases():
    """(seed, bounds, cursor_x, cursor_y): one per edge test and mutant."""
    plain = (100, 200, 300, 400)
    return [
        (0, plain, 150, 350),                          # inside: hit
        (1, plain, 200, 350),                          # x at the exclusive high bound
        (2, plain, 99, 350),                           # below the low x bound
        (3, plain, 100, 350),                          # at the inclusive low bound
        (4, plain, 150, 300),                          # y at the inclusive low bound
        (5, plain, 150, 400),                          # y at the inclusive high bound
        (6, plain, 150, 401),                          # above the high y bound
        (7, (60000, 70000, 300, 400), 65535, 350),     # a word that sign-extends negative
        (8, (100, 0x80000000, 300, 400), 150, 350),    # high bound with its top bit set
    ]


def random_case(rng):
    def bound():
        return rng.choice((rng.getrandbits(8) + 50, rng.getrandbits(32)))
    return (rng.getrandbits(16),
            tuple(bound() for _ in range(4)),
            rng.choice((rng.getrandbits(16), rng.getrandbits(8))),
            rng.getrandbits(16))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "eip", "esp", "gx", "gy", "calls"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("upper_x_inclusive", "y_lower_exclusive", "y_upper_exclusive",
             "bounds_unsigned", "store_only_on_hit", "coords_sign_extended")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()