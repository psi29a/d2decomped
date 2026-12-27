#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004c40d0 (item_locate_dispatch) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python item_locate_dispatch.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c40d0

FUN_004c40d0 takes the packet unit in ECX (90 bytes, 0x4c40d0..0x4c4129).
items.md calls it a wrapper dispatch: a located unit in mode 0 goes to
FUN_004c3f60, mode 4 to FUN_004c3e00. Measured body:

1. It parses the packet with FUN_0062e410(unit + 8, byte[+2] - 8, 0, &buf),
   a four-argument call into a local buffer; the parse hook writes a marker
   there so the dispatch calls prove they forward that same buffer.
2. It looks the unit up with ([unit + 4], 4) — no stack argument. A missing
   record ends it; otherwise the word at [record + 0x10] decides: 0 pushes
   the unit and calls FUN_004c3f60 with the buffer in EAX, 4 calls
   FUN_004c3e00 with the unit in ECX and the buffer in EAX, anything else
   ends it.

## The oracle

Each case seeds the packet byte, whether the lookup finds a record, the
record's two candidate mode words and both branch answers; four callees are
hooked to record and answer. The observations are EAX and the recorded
calls. Mutants `mode_other_goes_to_inventory`, `ground_mode_is_five`,
`inventory_branch_skipped`, `unit_field_plus_eight`, `byte_minus_seven` and
`record_mode_offset_plus_four` plant model faults; each is caught at the
default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, \
    UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4C40D0
NAME = "item_locate_dispatch"
PARSE = 0x62E410                 # the packet parser, four stack arguments
LOOKUP = 0x463990                # (ECX unit word, EDX 4), no stack argument
TO_INVENTORY = 0x4C3F60          # mode 0's branch: the unit pushed, buffer in EAX
TO_GROUND = 0x4C3E00             # mode 4's branch: ECX unit, EAX buffer
MARKER = 0xC0DEBEEF              # what the parse writes into its buffer
UNIT_WORD = 0x12345678           # what [unit + 4] holds in every case
OTHER_WORD = 0x9ABCDEF0          # and what [unit + 8] holds, for one mutant
RECORD_WORDS = 0x40
UNIT_WORDS = 0x40
LIMIT = 20000
STOCK = ("55" "8b ec" "83 ec 18" "56" "8b f1" "0f b6 4e 02" "8d 45 e8" "50"
         "6a 00" "83 e9 08" "51" "8d 56 08" "52" "e8 20 a3 16 00" "8b 4e 04"
         "ba 04 00 00 00" "e8 93 f8 f9 ff" "85 c0" "74 24" "8b 40 10" "85 c0"
         "75 0e" "56" "8d 45 e8" "e8 4f fe ff ff" "5e" "8b e5" "5d" "c3"
         "83 f8 04" "75 0a" "8d 45 e8" "8b ce" "e8 db fc ff ff" "5e"
         "8b e5" "5d" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator with the parser, the lookup and both branches hooked."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.unit = machine.alloc(UNIT_WORDS)
        self.record = machine.alloc(RECORD_WORDS)
        machine.w32(self.unit + 4, UNIT_WORD)
        machine.w32(self.unit + 8, OTHER_WORD)
        self.calls = []
        self.has_record = False
        self.inventory_answer = 0
        self.ground_answer = 0

        def on_parse(e):
            self.calls.append(("parse", e.arg(0), e.arg(1), e.arg(2)))
            machine.w32(e.arg(3), MARKER)
            return 0

        def on_lookup(e):
            self.calls.append(("lookup", e.mu.reg_read(UC_X86_REG_ECX),
                               e.mu.reg_read(UC_X86_REG_EDX)))
            return self.record if self.has_record else 0

        def on_inventory(e):
            forwarded = machine.r32(e.mu.reg_read(UC_X86_REG_EAX))
            self.calls.append(("to_inventory", e.arg(0), forwarded))
            return self.inventory_answer

        def on_ground(e):
            forwarded = machine.r32(e.mu.reg_read(UC_X86_REG_EAX))
            self.calls.append(("to_ground", e.mu.reg_read(UC_X86_REG_ECX), forwarded))
            return self.ground_answer

        machine.hook(PARSE, on_parse, 4)
        machine.hook(LOOKUP, on_lookup, 0)
        machine.hook(TO_INVENTORY, on_inventory, 1)
        machine.hook(TO_GROUND, on_ground, 0)

    def run(self, case):
        (packet_byte, has_record, mode_word, alt_word, inventory_answer, ground_answer) = case
        machine = self.machine
        self.calls = []
        self.has_record = has_record
        self.inventory_answer = inventory_answer
        self.ground_answer = ground_answer
        machine.mu.mem_write(self.unit + 2, bytes([packet_byte & 0xFF]))
        machine.w32(self.record + 0x10, mode_word & 0xFFFFFFFF)
        machine.w32(self.record + 0x14, alt_word & 0xFFFFFFFF)
        result = machine.call(ADDR, ecx=self.unit, limit=LIMIT)
        return {"eax": result & 0xFFFFFFFF,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "calls": tuple(self.calls)}


def model(rig, case, mutation=None):
    """What FUN_004c40d0 should answer: the branch's answer or the mode word."""
    (packet_byte, has_record, mode_word, alt_word, inventory_answer, ground_answer) = case
    byte_minus = 7 if mutation == "byte_minus_seven" else 8
    calls = (("parse", rig.unit + 8, (packet_byte - byte_minus) & 0xFFFFFFFF, 0),)
    unit_word = OTHER_WORD if mutation == "unit_field_plus_eight" else UNIT_WORD
    calls += (("lookup", unit_word, 4),)
    result = 0
    if has_record:
        result = mode_word & 0xFFFFFFFF
        mode = (alt_word if mutation == "record_mode_offset_plus_four" else mode_word) & 0xFFFFFFFF
        to_inventory = mode == 0 or (mutation == "mode_other_goes_to_inventory" and mode != 4)
        to_ground = mode == 4 or mutation == "ground_mode_is_five"
        if to_inventory and not (mutation == "inventory_branch_skipped" and mode == 0):
            calls += (("to_inventory", rig.unit, MARKER),)
            result = inventory_answer & 0xFFFFFFFF
        elif to_ground:
            calls += (("to_ground", rig.unit, MARKER),)
            result = ground_answer & 0xFFFFFFFF
    return {"eax": result & 0xFFFFFFFF, "eip": emu.RET_MAGIC,
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000, "calls": calls}


def fixed_cases():
    """(packet byte, a record?, [record+0x10], [record+0x14], both branch answers)."""
    return [
        (0x20, True, 0, 4, 0x1111_1111, 0x2222_2222),       # mode 0: the inventory path
        (0x03, True, 4, 0, 0x3333_3333, 0x4444_4444),       # a wrapped byte and mode 4
        (0x08, True, 7, 0, 0x5555_5555, 0x6666_6666),       # another mode: nothing runs
        (0xFF, False, 0, 4, 0x7777_7777, 0x8888_8888),      # no record: nothing runs
        (0x00, True, 4, 0, 0x9999_9999, 0xAAAA_AAAA),       # mode 4 with a wrapped byte
    ]


def random_case(rng):
    return (rng.getrandbits(8), rng.random() < 0.8,
            rng.choice((0, 0, 4, 7, rng.getrandbits(32))),
            rng.choice((0, 4, 9, rng.getrandbits(32))),
            rng.getrandbits(32), rng.getrandbits(32))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "eip", "esp", "calls"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("mode_other_goes_to_inventory", "ground_mode_is_five",
             "inventory_branch_skipped", "unit_field_plus_eight", "byte_minus_seven",
             "record_mode_offset_plus_four")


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