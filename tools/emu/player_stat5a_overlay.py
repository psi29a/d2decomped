#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004609a0 (player_stat5a_overlay) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python player_stat5a_overlay.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004609a0

FUN_004609a0 takes the unit in ECX and the stat value in EDX (79 bytes,
0x4609a0..0x4609ee). Its only caller is `player_stat_change_hook`
(FUN_004609f0) for stat 0x5a (unit-player-trace.md); the +0 dword must be a
player (0) or a monster (1, structs.tsv's unit type). Measured body:

1. A null unit leaves at once; a unit whose +0 is neither 0 nor 1 leaves too,
   with EAX left holding that type.
2. The object at [unit + 0x64] (the light/player sub-object FUN_00460bf0
   stores there) goes to `unit_overlay_bytes_set` (FUN_00474390). A zero
   value passes all three bytes as 0xff; any other value's EDX is reused as
   scratch, so DL ends up the value's bits 16..23 and the two stack bytes its
   bits 8..15 then its low byte. A null [unit + 0x64] calls nothing; EAX then
   still holds the unit type.

## The oracle

Each case plants a unit word (+0), an object pointer or none at +0x64 and
calls with a marker in EAX, hooking FUN_00474390 to record what it is handed:
its ECX, DL and the two stack bytes, plus EAX, EIP and ESP. Mutants
`type_gate_open`, `obj_slot_wrong`, `swap_low_high`,
`zero_value_uses_zero_bytes`, `dl_from_low_byte` and `wrong_overlay_return`
plant model faults; each is caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4609A0
NAME = "player_stat5a_overlay"
OVERLAY = 0x474390             # unit_overlay_bytes_set: ECX object, DL byte0, two stack bytes
OVERLAY_RET = 0x167            # what the hooked callee leaves in EAX (the assert line's number)
EAX_MARKER = 0xC0DEC0DE        # an EAX no path computes, to catch untouched-EAX answers
UNIT_WORDS = 0x80              # enough of a unit for +0 and +0x64
LIMIT = 5000
STOCK = ("55" "8b ec" "83 ec 08" "85 c9" "74 41" "8b 01" "85 c0" "74 05"
         "83 f8 01" "75 36" "56" "8b 71 64" "85 f6" "74 2d" "85 d2" "b0 ff"
         "88 45 f8" "88 45 fc" "74 10" "8b c2" "8b ca" "c1 f8 10" "c1 f9 08"
         "88 4d f8" "88 55 fc" "8b 55 fc" "8b 4d f8" "52" "51" "8a d0"
         "8b ce" "e8 a6 39 01 00" "5e" "8b e5" "5d" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator with the callee hooked; each case plants a unit and a value."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.obj = machine.alloc(UNIT_WORDS)
        self.units = [machine.alloc(UNIT_WORDS) for _ in range(8)]
        self.record = None

        def on_overlay(e):
            self.record = {"ecx": e.mu.reg_read(UC_X86_REG_ECX),
                           "dl": e.mu.reg_read(UC_X86_REG_EDX) & 0xFF,
                           "b1": e.arg(0) & 0xFF,
                           "b2": e.arg(1) & 0xFF}
            return OVERLAY_RET

        machine.hook(OVERLAY, on_overlay, 2)

    def run(self, case):
        (unit_kind, unit_type, has_obj, value) = case
        machine = self.machine
        self.record = None
        index = abs(hash((unit_kind, unit_type, has_obj, value))) % len(self.units)
        unit = self.units[index]
        if unit_kind == "unit":
            machine.w32(unit, unit_type & 0xFFFFFFFF)
            machine.w32(unit + 0x64, self.obj if has_obj else 0)
            ecx = unit
        else:
            ecx = 0
        result = machine.call(ADDR, ecx=ecx, edx=value & 0xFFFFFFFF,
                              regs={"EAX": EAX_MARKER}, limit=LIMIT)
        return {"eax": result & 0xFFFFFFFF,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "call": dict(self.record) if self.record else None}


def model(rig, case, mutation=None):
    """What FUN_004609a0 should answer: EAX and the overlay call it makes."""
    (unit_kind, unit_type, has_obj, value) = case
    value &= 0xFFFFFFFF
    record = None
    if unit_kind != "unit":
        return {"eax": EAX_MARKER,            # a null unit leaves EAX untouched
                "eip": emu.RET_MAGIC,
                "esp": emu.STACK + emu.STACK_SIZE - 0x1000,
                "call": None}
    type_ok = (unit_type & 0xFFFFFFFF) in (0, 1) or mutation == "type_gate_open"
    calls = type_ok and has_obj and mutation != "obj_slot_wrong"
    answer = unit_type & 0xFFFFFFFF           # EAX left holding the type otherwise
    if calls:
        if value == 0 and mutation != "zero_value_uses_zero_bytes":
            dl, b1, b2 = 0xFF, 0xFF, 0xFF     # a zero value passes three 0xff bytes
        else:
            dl = (value >> 16) & 0xFF         # EDX is scratch before the call: only its
            b1 = (value >> 8) & 0xFF          # bits 16..23, 8..15 and 0..7 survive
            b2 = value & 0xFF
        if mutation == "swap_low_high":
            b1, b2 = b2, b1
        if mutation == "dl_from_low_byte":
            dl = b2
        record = {"ecx": rig.obj, "dl": dl, "b1": b1, "b2": b2}
        answer = OVERLAY_RET if mutation != "wrong_overlay_return" else 0
    return {"eax": answer & 0xFFFFFFFF,
            "eip": emu.RET_MAGIC,
            # The pushes and pops balance; ESP ends at the call base.
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000,
            "call": record}


def fixed_cases():
    """(kind, type, has_obj, value): every branch, with low and high halves distinct."""
    return [
        ("unit", 0, True, 0),                    # a player, a zero value: all three 0xff
        ("unit", 1, True, 0x1234),               # a monster: bits 8..15 then the low byte
        ("unit", 1, True, 0xAABBCC),             # all three bytes distinct, DL = 0xAA
        ("unit", 1, True, 0xFFFFFFFF),           # an all-ones value: DL takes bit 16+ as 0
        ("unit", 2, True, 0xFF00),               # an object unit: the type gate refuses it
        ("unit", 5, False, 7),                   # a warp unit with no sub-object
        ("unit", 0, False, 5),                   # a player with no sub-object: EAX stays the type
        ("null", None, None, 9),                 # a null unit: EAX untouched, nothing called
    ]


def random_case(rng):
    kind = "null" if rng.random() < 0.15 else "unit"
    unit_type = rng.choice((rng.getrandbits(32), 0, 1, 2, 5)) & 0xFFFFFFFF
    has_obj = rng.choice((True, False, True))
    value = rng.choice((0, rng.getrandbits(8), rng.getrandbits(16),
                        rng.getrandbits(32), 0x100FF, 0xFFFFFF00)) & 0xFFFFFFFF
    return (kind, unit_type, has_obj, value)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "eip", "esp", "call"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("type_gate_open", "obj_slot_wrong", "swap_low_high",
             "zero_value_uses_zero_bytes", "dl_from_low_byte", "wrong_overlay_return")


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