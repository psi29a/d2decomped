#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00451100 (sgamedata_table_ctor) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sgamedata_table_ctor.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00451100

FUN_00451100 takes the object in ECX (96 bytes, 0x451100..0x45115f) and
returns it. net-join.md names it TSHashTableReuse<SGAMEDATA,HASHKEY_NONE,0>'s
constructor: FUN_004506b0 first, then vtable 0x6d5e70 at +0, the reuse list
sentinel at +0x28 (its link pair {self, ~self} written twice around a call
to empty the list, FUN_0044f8e0, and the magic word set to 4), and the
second sentinel at +0x3c with its size words +0x34 and +0x38 = 0x10.

## The oracle

Each case pre-fills the observed words with a pattern, puts one preset in
the magic word, then runs game.exe's own constructor over a freshly
planted block; both callees are hooked to record and answer. The
observations are EAX (the object), the eight observed words afterwards and
the recorded calls. Mutants `vtable_is_base`, `magic_check_uses_preset`,
`complement_dropped`, `size_words_are_zero`, `base_ctor_not_called` and
`self_link_points_to_head` plant model faults; each is caught at the
default count and at `--count 1`. A preset of 4 catches the last one only
through its skipped call: the body rewrites the magic before comparing it.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x451100
NAME = "sgamedata_table_ctor"
BASE_CTOR = 0x4506B0               # TSHashTable's constructor, no stack argument
EMPTY_LIST = 0x44F8E0              # empties the ECX Storm list head, plain RET
VTABLE_REUSE = 0x6D5E70            # this class; the base installs 0x6d5e5c
PRESET = 0xA5A5A5A5                # what every observed word holds before the call
OBJ_WORDS = 0x80
OBSERVED = (0x0, 0x28, 0x2C, 0x30, 0x34, 0x38, 0x3C, 0x40)
LIMIT = 20000
STOCK = ("56" "57" "8b f1" "e8 a7 f5 ff ff" "c7 06 70 5e 6d 00" "8d 7e 28"
         "33 c9" "89 4f 08" "8d 47 04" "89 00" "f7 d0" "89 47 08"
         "c7 07 dd dd dd dd" "89 4e 40" "8d 46 3c" "89 00" "b9 10 00 00 00"
         "f7 d0" "89 4e 38" "89 46 40" "89 4e 34" "83 3f 04" "74 17"
         "8b cf" "e8 95 e7 ff ff" "8d 47 04" "89 00" "f7 d0" "c7 07 04 00 00 00"
         "89 47 08" "5f" "8b c6" "5e" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator with both callees hooked and one planted object block."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.obj = machine.alloc(OBJ_WORDS)
        self.calls = []

        def on_base(e):
            self.calls.append(("base_ctor",))
            return 0

        def on_empty(e):
            self.calls.append(("empty_list", e.mu.reg_read(UC_X86_REG_ECX)))
            return 0

        machine.hook(BASE_CTOR, on_base, 0)
        machine.hook(EMPTY_LIST, on_empty, 0)

    def run(self, case):
        (magic_preset,) = case
        machine = self.machine
        self.calls = []
        for offset in OBSERVED:
            machine.w32(self.obj + offset, PRESET)
        machine.w32(self.obj + 0x28, magic_preset & 0xFFFFFFFF)
        result = machine.call(ADDR, ecx=self.obj, limit=LIMIT)
        words = tuple(machine.r32(self.obj + offset) for offset in OBSERVED)
        return {"eax": result & 0xFFFFFFFF, "words": words, "calls": tuple(self.calls),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP)}


def model(rig, case, mutation=None):
    """What FUN_00451100 should leave: the object, its words and the calls."""
    (magic_preset,) = case
    skip = magic_preset == 4 and mutation == "magic_check_uses_preset"
    calls = []
    if mutation != "base_ctor_not_called":
        calls.append(("base_ctor",))
    if not skip:
        calls.append(("empty_list", rig.obj + 0x28))
    first_self = (rig.obj + 0x28) if mutation == "self_link_points_to_head" \
        else rig.obj + 0x2C
    second_self = rig.obj + 0x3C
    complement = (lambda value: value) if mutation == "complement_dropped" \
        else (lambda value: ~value & 0xFFFFFFFF)
    size = 0 if mutation == "size_words_are_zero" else 0x10
    values = {0x0: (0x6D5E5C if mutation == "vtable_is_base" else VTABLE_REUSE),
              0x28: magic_preset & 0xFFFFFFFF,
              0x2C: first_self & 0xFFFFFFFF,
              0x30: complement(first_self) & 0xFFFFFFFF,
              0x34: size, 0x38: size,
              0x3C: second_self & 0xFFFFFFFF,
              0x40: complement(second_self) & 0xFFFFFFFF}
    if not skip:
        values[0x28] = 4           # the body sets the magic once the list ran
    words = tuple(values[offset] for offset in OBSERVED)
    return {"eax": rig.obj & 0xFFFFFFFF, "words": words, "calls": tuple(calls),
            "eip": emu.RET_MAGIC, "esp": emu.STACK + emu.STACK_SIZE - 0x1000}


def fixed_cases():
    """(the preset in the magic word before the call)."""
    return [
        (PRESET,),                 # any preset but 4 takes the full path
        (4,),                      # a preset of 4: the body still rewrites it first
        (0,),                      # and zero too
        (0xDDDDDDDD,),             # the magic the body itself writes
    ]


def random_case(rng):
    return (rng.getrandbits(32),)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "words", "calls", "eip", "esp"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("vtable_is_base", "magic_check_uses_preset", "complement_dropped",
             "size_words_are_zero", "base_ctor_not_called", "self_link_points_to_head")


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