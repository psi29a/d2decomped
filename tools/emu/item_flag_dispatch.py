#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004c3920 (item_flag_dispatch) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python item_flag_dispatch.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c3920

FUN_004c3920 takes the packet unit in ECX (94 bytes, 0x4c3920..0x4c397d).
items.md calls it a dispatcher to the two item-packet handlers: it goes to
FUN_004c35f0 when the parsed flag word has 0x40, or to the hand-equipment
handler FUN_004c3760 when it has 0x80. Measured body:

1. It parses with FUN_0062e410(unit + 0xd, byte[+2] - 0xd, 0, &buf), the
   same saved-header parser as FUN_004c45c0; the parse hook writes a marker
   at the buffer and the flag word at buffer + 0xc, the field this function
   reads back.
2. The mask helper FUN_006287a0(a, b) is the bitwise AND (items.md). If
   buf[+0xc] & 0x40 it pushes the buffer and the unit for FUN_004c35f0;
   otherwise if the word & 0x80 it pushes the unit with the buffer in EAX
   for FUN_004c3760. Neither bit dispatches nothing, and the answer is the
   handler's return value (0 when nothing ran).

## The oracle

Each case seeds the packet byte, the flag word the parse writes at
buffer + 0xc, a decoy word it writes at buffer + 0x10 and both handler
answers; the parser and both handlers are hooked to record and answer. The
observations are EAX, the return registers and the recorded calls. Mutants
`flags_offset_plus_four`, `and_is_or`, `hand_branch_first`,
`both_masks_are_hand`, `answers_swapped` and `parse_length_minus_twelve`
plant model faults; each is caught at the default count and at
`--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4C3920
NAME = "item_flag_dispatch"
PARSE = 0x62E410                  # the saved-header parser, four stack arguments
TO_FLAGS = 0x4C35F0               # the 0x40 handler: unit and buffer on the stack
TO_HAND = 0x4C3760                # the 0x80 handler: unit pushed, buffer in EAX
MARKER = 0xC0DEBEEF               # what the parse writes at the buffer
FLAG_OFFSET = 0xC                 # and the flag word this function reads back
DECOY_OFFSET = 0x10               # a second planted word, for one mutant
UNIT_WORDS = 0x40
LIMIT = 20000
STOCK = ("55" "8b ec" "83 ec 18" "56" "8b f1" "0f b6 4e 02" "8d 45 e8"
         "50" "6a 00" "83 e9 0d" "51" "8d 56 0d" "52" "e8 d0 aa 16 00"
         "8b 45 f4" "6a 40" "50" "e8 55 4e 16 00" "85 c0" "74 0f"
         "8d 4d e8" "51" "56" "e8 97 fc ff ff" "5e" "8b e5" "5d" "c3"
         "8b 55 f4" "68 80 00 00 00" "52" "e8 34 4e 16 00" "85 c0" "74 09"
         "56" "8d 45 e8" "e8 e7 fd ff ff" "5e" "8b e5" "5d" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator with the parser and both handlers hooked."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.unit = machine.alloc(UNIT_WORDS)
        self.calls = []
        self.flag_word = 0
        self.decoy_word = 0
        self.answer_flags = 0
        self.answer_hand = 0

        def on_parse(e):
            self.calls.append(("parse", e.arg(0), e.arg(1), e.arg(2)))
            machine.w32(e.arg(3), MARKER)
            machine.w32(e.arg(3) + FLAG_OFFSET, self.flag_word)
            machine.w32(e.arg(3) + DECOY_OFFSET, self.decoy_word)
            return 0

        def on_flags(e):
            forwarded = machine.r32(e.arg(1))
            self.calls.append(("to_flags", e.arg(0), forwarded))
            return self.answer_flags

        def on_hand(e):
            forwarded = machine.r32(e.mu.reg_read(UC_X86_REG_EAX))
            self.calls.append(("to_hand", e.arg(0), forwarded))
            return self.answer_hand

        machine.hook(PARSE, on_parse, 4)
        machine.hook(TO_FLAGS, on_flags, 2)
        machine.hook(TO_HAND, on_hand, 1)

    def run(self, case):
        (packet_byte, flag_word, decoy_word, answer_flags, answer_hand) = case
        machine = self.machine
        self.calls = []
        self.flag_word = flag_word & 0xFFFFFFFF
        self.decoy_word = decoy_word & 0xFFFFFFFF
        self.answer_flags = answer_flags & 0xFFFFFFFF
        self.answer_hand = answer_hand & 0xFFFFFFFF
        machine.mu.mem_write(self.unit + 2, bytes([packet_byte & 0xFF]))
        result = machine.call(ADDR, ecx=self.unit, limit=LIMIT)
        return {"eax": result & 0xFFFFFFFF,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "calls": tuple(self.calls)}


def model(rig, case, mutation=None):
    """What FUN_004c3920 should answer: a handler's return or the last mask."""
    (packet_byte, flag_word, decoy_word, answer_flags, answer_hand) = case
    length = packet_byte - (12 if mutation == "parse_length_minus_twelve" else 13)
    calls = [("parse", rig.unit + 0xD, length & 0xFFFFFFFF, 0)]
    val = ((decoy_word if mutation == "flags_offset_plus_four"
            else flag_word) & 0xFFFFFFFF)
    mask_flags, mask_hand = (0x80, 0x80) if mutation == "both_masks_are_hand" \
        else (0x40, 0x80)
    order = [(mask_hand, "hand"), (mask_flags, "flags")] \
        if mutation == "hand_branch_first" else [(mask_flags, "flags"), (mask_hand, "hand")]
    answer = val & order[-1][0]
    for mask, which in order:
        hit = bool(val | mask) if mutation == "and_is_or" else bool(val & mask)
        if hit:
            if which == "flags":
                calls.append(("to_flags", rig.unit, MARKER))
                answer = (answer_hand if mutation == "answers_swapped"
                          else answer_flags) & 0xFFFFFFFF
            else:
                calls.append(("to_hand", rig.unit, MARKER))
                answer = (answer_flags if mutation == "answers_swapped"
                          else answer_hand) & 0xFFFFFFFF
            break
    return {"eax": answer & 0xFFFFFFFF, "eip": emu.RET_MAGIC,
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000, "calls": tuple(calls)}


def fixed_cases():
    """(packet byte, [buf+0xc], [buf+0x10], both handler answers)."""
    return [
        (0x20, 0x40, 0x80, 0x1111_1111, 0x2222_2222),        # flag 0x40: the first handler
        (0x35, 0x80, 0xC0, 0x3333_3333, 0x4444_4444),        # a wrapped byte and flag 0x80
        (0x50, 0xC0, 0x00, 0x5555_5555, 0x6666_6666),        # both flags: the first wins
        (0x60, 0x00, 0x80, 0x7777_7777, 0x8888_8888),        # no flag bit: nothing runs
        (0x00, 0x40, 0x40, 0x9999_9999, 0xAAAA_AAAA),        # a zero length byte still parses
    ]


def random_case(rng):
    return (rng.getrandbits(8), rng.choice((0, 0x40, 0x80, 0xC0, rng.getrandbits(32))),
            rng.choice((0, 0x40, 0x80, 0xC0, rng.getrandbits(32))),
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


MUTATIONS = ("flags_offset_plus_four", "and_is_or", "hand_branch_first",
             "both_masks_are_hand", "answers_swapped", "parse_length_minus_twelve")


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