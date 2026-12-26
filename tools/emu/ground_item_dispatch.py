#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004c45c0 (ground_item_dispatch) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python ground_item_dispatch.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c45c0

FUN_004c45c0 takes the packet unit in ECX (91 bytes, 0x4c45c0..0x4c461a).
items.md calls it a ground-item packet dispatcher by unit mode: mode 2 uses
FUN_004c44d0, mode 4 FUN_004c43e0. Measured body, the same wrapper as
FUN_004c40d0 with different branches:

1. It parses the packet with FUN_0062e410(unit + 8, byte[+2] - 8, 0, &buf),
   a four-argument call into a local buffer; the parse hook writes a marker
   there so the dispatch calls prove they forward that same buffer.
2. It looks the unit up with ([unit + 4], 4) — no stack argument. A missing
   record ends it; otherwise the word at [record + 0x10] decides: 2 pushes
   the buffer and the unit for FUN_004c44d0, 4 pushes the unit with the
   buffer in EAX for FUN_004c43e0, anything else ends it.

## The oracle

Each case seeds the packet byte, whether the lookup finds a record, the
record's two candidate mode words and both branch answers; four callees are
hooked to record and answer. The observations are EAX and the recorded
calls. Mutants `mode_two_is_three`, `handlers_swapped`,
`other_mode_goes_to_two`, `byte_minus_seven`, `unit_field_plus_eight` and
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
ADDR = 0x4C45C0
NAME = "ground_item_dispatch"
PARSE = 0x62E410                 # the packet parser, four stack arguments
LOOKUP = 0x463990                # (ECX unit word, EDX 4), no stack argument
TO_TWO = 0x4C44D0                # mode 2's handler: buffer and unit on the stack
TO_FOUR = 0x4C43E0               # mode 4's handler: unit pushed, buffer in EAX
MARKER = 0xC0DEBEEF              # what the parse writes into its buffer
UNIT_WORD = 0x12345678           # what [unit + 4] holds in every case
OTHER_WORD = 0x9ABCDEF0          # and what [unit + 8] holds, for one mutant
RECORD_WORDS = 0x40
UNIT_WORDS = 0x40
LIMIT = 20000
STOCK = ("55" "8b ec" "83 ec 18" "56" "8b f1" "0f b6 4e 02" "8d 45 e8" "50"
         "6a 00" "83 e9 08" "51" "8d 56 08" "52" "e8 30 9e 16 00" "8b 4e 04"
         "ba 04 00 00 00" "e8 a3 f3 f9 ff" "85 c0" "74 25" "8b 40 10"
         "83 f8 02" "75 0f" "8d 45 e8" "50" "56" "e8 cd fe ff ff" "5e"
         "8b e5" "5d" "c3" "83 f8 04" "75 09" "56" "8d 45 e8"
         "e8 ca fd ff ff" "5e" "8b e5" "5d" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator with the parser, the lookup and both handlers hooked."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.unit = machine.alloc(UNIT_WORDS)
        self.record = machine.alloc(RECORD_WORDS)
        machine.w32(self.unit + 4, UNIT_WORD)
        machine.w32(self.unit + 8, OTHER_WORD)
        self.calls = []
        self.has_record = False
        self.answer_two = 0
        self.answer_four = 0

        def on_parse(e):
            self.calls.append(("parse", e.arg(0), e.arg(1), e.arg(2)))
            machine.w32(e.arg(3), MARKER)
            return 0

        def on_lookup(e):
            self.calls.append(("lookup", e.mu.reg_read(UC_X86_REG_ECX),
                               e.mu.reg_read(UC_X86_REG_EDX)))
            return self.record if self.has_record else 0

        def on_two(e):
            forwarded = machine.r32(e.arg(1))
            self.calls.append(("to_two", e.arg(0), forwarded))
            return self.answer_two

        def on_four(e):
            forwarded = machine.r32(e.mu.reg_read(UC_X86_REG_EAX))
            self.calls.append(("to_four", e.arg(0), forwarded))
            return self.answer_four

        machine.hook(PARSE, on_parse, 4)
        machine.hook(LOOKUP, on_lookup, 0)
        machine.hook(TO_TWO, on_two, 2)
        machine.hook(TO_FOUR, on_four, 1)

    def run(self, case):
        (packet_byte, has_record, mode_word, alt_word, answer_two, answer_four) = case
        machine = self.machine
        self.calls = []
        self.has_record = has_record
        self.answer_two = answer_two
        self.answer_four = answer_four
        machine.mu.mem_write(self.unit + 2, bytes([packet_byte & 0xFF]))
        machine.w32(self.record + 0x10, mode_word & 0xFFFFFFFF)
        machine.w32(self.record + 0x14, alt_word & 0xFFFFFFFF)
        result = machine.call(ADDR, ecx=self.unit, limit=LIMIT)
        return {"eax": result & 0xFFFFFFFF,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "calls": tuple(self.calls)}


def model(rig, case, mutation=None):
    """What FUN_004c45c0 should answer: the handler's answer or the mode word."""
    (packet_byte, has_record, mode_word, alt_word, answer_two, answer_four) = case
    byte_minus = 7 if mutation == "byte_minus_seven" else 8
    calls = (("parse", rig.unit + 8, (packet_byte - byte_minus) & 0xFFFFFFFF, 0),)
    unit_word = OTHER_WORD if mutation == "unit_field_plus_eight" else UNIT_WORD
    calls += (("lookup", unit_word, 4),)
    result = 0
    if has_record:
        result = mode_word & 0xFFFFFFFF
        mode = (alt_word if mutation == "record_mode_offset_plus_four" else mode_word) & 0xFFFFFFFF
        if mutation == "mode_two_is_three":
            to_two, to_four = mode == 3, mode == 4
        elif mutation == "handlers_swapped":
            to_two, to_four = mode == 4, mode == 2
        elif mutation == "other_mode_goes_to_two":
            to_two, to_four = (mode != 4), False
        else:
            to_two, to_four = mode == 2, mode == 4
        if to_two:
            calls += (("to_two", rig.unit, MARKER),)
            result = answer_two & 0xFFFFFFFF
        elif to_four:
            calls += (("to_four", rig.unit, MARKER),)
            result = answer_four & 0xFFFFFFFF
    return {"eax": result & 0xFFFFFFFF, "eip": emu.RET_MAGIC,
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000, "calls": calls}


def fixed_cases():
    """(packet byte, a record?, [record+0x10], [record+0x14], both handler answers)."""
    return [
        (0x20, True, 2, 4, 0x1111_1111, 0x2222_2222),       # mode 2: the first handler
        (0x03, True, 4, 2, 0x3333_3333, 0x4444_4444),       # a wrapped byte and mode 4
        (0x08, True, 7, 0, 0x5555_5555, 0x6666_6666),       # another mode: nothing runs
        (0xFF, False, 2, 4, 0x7777_7777, 0x8888_8888),      # no record: nothing runs
        (0x00, True, 3, 0, 0x9999_9999, 0xAAAA_AAAA),       # mode 3 is not a mode here
    ]


def random_case(rng):
    return (rng.getrandbits(8), rng.random() < 0.8,
            rng.choice((0, 2, 2, 4, 7, rng.getrandbits(32))),
            rng.choice((0, 2, 4, 9, rng.getrandbits(32))),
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


MUTATIONS = ("mode_two_is_three", "handlers_swapped", "other_mode_goes_to_two",
             "byte_minus_seven", "unit_field_plus_eight", "record_mode_offset_plus_four")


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