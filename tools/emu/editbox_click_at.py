# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004fe710 (editbox_click_at) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python editbox_click_at.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fe710

FUN_004fe710 is a stdcall with one stack argument (the editbox record) and RET 4.
It reads a sub-pointer from [record]; that pointer must be present (fatal message
id 0x7e5 otherwise) and its kind word at +0 must be 1 (fatal 0x7e6 otherwise),
which this oracle does not exercise. It then forms two coordinates from the mouse
globals and the sub-record's fields:

    x = [DAT_007d55a4] - [sub + 0x40] - [sub + 0xc]
    y = [sub + 0x18] - [sub + 0x44] - [sub + 0x10] + [DAT_007d55a8]

and calls FUN_004fe3b0(record, x, y) with the three values pushed.

The oracle writes the two mouse globals, builds the record and sub-record, hooks
FUN_004fe3b0 to log its three arguments, and calls the function with the record on
the stack. The single observable is the logged (record, x, y) triple.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4FE710               # editbox_click_at itself
CALL_TARGET = 0x4FE3B0        # FUN_004fe3b0: hooked, logs (record, x, y)
MOUSE_X = 0x7D55A4            # DAT_007d55a4
MOUSE_Y = 0x7D55A8            # DAT_007d55a8
RECORD_BLOCK = 0x10
SUB_BLOCK = 0x50
LIMIT = 2000


def wrap32(value):
    return value & 0xFFFFFFFF


class Rig:
    """One case: the call hook and the log."""

    def __init__(self, machine):
        self.log = []
        machine.hook(CALL_TARGET, self.on_call, 3)

    def on_call(self, e):
        sp = e.mu.reg_read(UC_X86_REG_ESP)
        record = e.r32(sp + 4)
        x = e.r32(sp + 8)
        y = e.r32(sp + 0xc)
        self.log.append((record, x, y))
        return 0


def build_case(machine, case):
    """Lay out the record, its sub-record and the mouse globals."""
    sub = machine.alloc(SUB_BLOCK)
    machine.mu.mem_write(sub, bytes(SUB_BLOCK))
    machine.w32(sub + 0x0, 1)
    machine.w32(sub + 0xc, case["fc"])
    machine.w32(sub + 0x10, case["f10"])
    machine.w32(sub + 0x18, case["f18"])
    machine.w32(sub + 0x40, case["f40"])
    machine.w32(sub + 0x44, case["f44"])
    record = machine.alloc(RECORD_BLOCK)
    machine.mu.mem_write(record, bytes(RECORD_BLOCK))
    machine.w32(record + 0x0, sub)
    machine.w32(MOUSE_X, case["mx"])
    machine.w32(MOUSE_Y, case["my"])
    case["record"] = record
    return record


def coordinates(case):
    x = wrap32(case["mx"] - case["f40"] - case["fc"])
    y = wrap32(case["f18"] - case["f44"] - case["f10"] + case["my"])
    return x, y


def predict(case):
    """The expected log, from inputs only."""
    x, y = coordinates(case)
    return [(case["record"], x, y)]


def mutated_predict(name, case):
    """What a bent model would log; each bend must diverge somewhere."""
    record = case["record"]
    x, y = coordinates(case)
    if name == "x_sign_flipped":
        x = wrap32(case["mx"] + case["f40"] + case["fc"])
    elif name == "y_drops_mouse_y":
        y = wrap32(case["f18"] - case["f44"] - case["f10"])
    elif name == "x_y_swapped":
        return [(record, y, x)]
    elif name == "mouse_globals_swapped":
        x = wrap32(case["my"] - case["f40"] - case["fc"])
        y = wrap32(case["f18"] - case["f44"] - case["f10"] + case["mx"])
    elif name == "f44_added_in_y":
        y = wrap32(case["f18"] + case["f44"] - case["f10"] + case["my"])
    elif name == "args_are_zero":
        return [(record, 0, 0)]
    return [(record, x, y)]


MUTATIONS = {
    "x_sign_flipped": "the two padding fields are added instead of subtracted from x",
    "y_drops_mouse_y": "the mouse Y is left out of y",
    "x_y_swapped": "the x and y arguments are swapped",
    "mouse_globals_swapped": "the mouse X and Y globals are used the wrong way round",
    "f44_added_in_y": "the +0x44 field is added in y instead of subtracted",
    "args_are_zero": "the called function receives zero coordinates",
}


def make_case(rng):
    def val():
        return rng.choice([0, 1, rng.randrange(0, 0x100), rng.randrange(1 << 32)])
    return {"mx": val(), "my": val(), "fc": val(), "f10": val(),
            "f18": val(), "f40": val(), "f44": val()}


FIXED_CASES = [
    {"mx": 100, "my": 200, "fc": 10, "f10": 5, "f18": 50, "f40": 20, "f44": 3},
    {"mx": 0, "my": 0, "fc": 0, "f10": 0, "f18": 0, "f40": 0, "f44": 0},
    {"mx": 0xfffffff0, "my": 16, "fc": 0x10, "f10": 0x20, "f18": 0x30,
     "f40": 0x40, "f44": 0x50},
    {"mx": 0x1234, "my": 0x5678, "fc": 1, "f10": 2, "f18": 3, "f40": 4, "f44": 5},
]


def check_case(machine, case):
    build_case(machine, case)
    want = predict(case)
    rig = Rig(machine)
    machine.call(FUNC, case["record"], limit=LIMIT)
    got = list(rig.log)
    if got != want:
        raise SystemExit(f"case {case}: log is {got}, the model says {want}")


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    build_case(machine, case)
    bent = mutated_predict(name, case)
    rig = Rig(machine)
    machine.call(FUNC, case["record"], limit=LIMIT)
    got = list(rig.log)
    if got == bent:
        return None
    return f"the real run logged {got}, the bent model says {bent}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} editbox_click_at")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, name, case)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()