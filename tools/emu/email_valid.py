#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00436c10 (email_valid) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python email_valid.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00436c10

FUN_00436c10 takes the text pointer in EBX (93 bytes, 0x436c10..0x436c6c).
frontend-mainmenus.md calls it the email test: 1 when the text has an `@`
that is not first, a `.` after that `@`, and at least one character after
the `.`; null text answers 0. Measured body:

1. Empty text (EBX zero) answers 0 without another call.
2. str_find_char(text, '@') (FUN_00413490); a miss ends it with 0.
3. str_find_char(result, '.') then `cmp edi, ebx / jbe`: the `@` must not
   sit at the text's first byte, and `add edi,1 / cmp esi,edi / jbe`: the
   `.` must not sit right after the `@`.
4. FUN_00413750 (the length helper, RET 4) on the text; it answers
   length > dot_offset + 1, so at least one character follows the `.`.

## The oracle

Each case plants an ASCII string and runs game.exe's own body; both callees
are hooked to record their arguments and answer faithfully (a byte walk for
the searches, a NUL scan for the length). The observations are EAX, the
return registers and the recorded calls. Mutants `at_may_be_first`,
`dot_adjacent_ok`, `len_check_uses_ge`, `dot_search_from_start`,
`always_true` and `tail_needs_two` plant model faults; each is caught at
the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x436C10
NAME = "email_valid"
FIND = 0x413490                  # str_find_char: (string, byte), stdcall RET 8
LENGTH = 0x413750                # the length helper, stdcall RET 4
TEXT_BYTES = 128                 # every case's buffer; padded with NULs
LIMIT = 20000
AT = 0x40
DOT = 0x2E
STOCK = ("55" "8b ec" "51" "85 db" "75 06" "33 c0" "8b e5" "5d c3"
         "57" "6a 40" "53" "c7 45 fc 00 00 00 00" "e8 62 c8 fd ff" "8b f8"
         "85 ff" "74 31" "56" "6a 2e" "57" "e8 53 c8 fd ff" "8b f0"
         "85 f6" "74 21" "3b fb" "76 1d" "83 c7 01" "3b f7" "76 16"
         "53" "e8 fc ca fd ff" "2b f3" "83 c6 01" "3b c6" "7e 07"
         "c7 45 fc 01 00 00 00" "5e" "8b 45 fc" "5f" "8b e5" "5d" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator with both callees hooked and answered faithfully."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.text = machine.alloc(TEXT_BYTES)
        self.calls = []

        def on_find(e):
            start = e.arg(0)
            want = e.arg(1) & 0xFF
            self.calls.append(("find", start, want))
            data = bytes(e.mu.mem_read(start, TEXT_BYTES))
            found = data.find(want)
            return start + found if found >= 0 else 0

        def on_length(e):
            self.calls.append(("length", e.arg(0)))
            data = bytes(e.mu.mem_read(e.arg(0), TEXT_BYTES))
            return data.find(0)

        machine.hook(FIND, on_find, 2)
        machine.hook(LENGTH, on_length, 1)

    def run(self, case):
        machine = self.machine
        self.calls = []
        data = case.encode("ascii")
        machine.mu.mem_write(self.text, data + b"\x00" * (TEXT_BYTES - len(data)))
        result = machine.call(ADDR, regs={"EBX": self.text}, limit=LIMIT)
        return {"eax": result & 0xFFFFFFFF,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "calls": tuple(self.calls)}


def model(rig, case, mutation=None):
    """What FUN_00436c10 should answer: the two searches then the length check."""
    data = case.encode("ascii")
    ptr = rig.text
    calls = [("find", ptr, AT)]
    answer = 0
    i_at = data.find(AT)
    if i_at >= 0:
        calls.append(("find", ptr + i_at, DOT))
        dot_from = 0 if mutation == "dot_search_from_start" else i_at
        i_dot = data.find(DOT, dot_from)
        if i_dot >= 0:
            first_ok = i_at > 0 or mutation == "at_may_be_first"
            gap_ok = i_dot > i_at + 1 or mutation == "dot_adjacent_ok"
            if first_ok and gap_ok:
                calls.append(("length", ptr))
                need = 2 if mutation == "tail_needs_two" else 1
                if len(data) > i_dot + need:
                    answer = 1
                elif mutation == "len_check_uses_ge" and len(data) >= i_dot + need:
                    answer = 1
    if mutation == "always_true":
        answer = 1
    return {"eax": answer & 0xFFFFFFFF, "eip": emu.RET_MAGIC,
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000, "calls": tuple(calls)}


def fixed_cases():
    """The strings each mutant is separated on, plus the edges."""
    return [
        "a@b.c",                 # valid: one character after the dot
        "@a.b.c",                # the @ sits first
        "a@.bc",                 # the . sits right after the @
        "ab@c.",                 # nothing after the dot
        ".b@c.d",                # a dot before the @, a valid one after it
        "no at here",            # no @ at all
        "",                      # empty text: no search finds anything
    ]


def random_case(rng):
    alphabet = "@@..ab.cX1"      # weighted so @ and . placements vary
    return "".join(rng.choice(alphabet) for _ in range(rng.randrange(0, 15)))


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


MUTATIONS = ("at_may_be_first", "dot_adjacent_ok", "len_check_uses_ge",
             "dot_search_from_start", "always_true", "tail_needs_two")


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