# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00443540 (join_name_char_allowed) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python join_name_char_allowed.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00443540

FUN_00443540 takes (a, b, character pointer; `ret 0xc`) and answers EAX
(72 bytes, 0x443540..0x443588). chatdlg.md:238 and :360 list it as the join
name's character filter. Measured body:

1. The third stack argument is dereferenced; MOVSX makes its byte signed,
   `ADD -0x20` then an unsigned compare against 0x3f sends everything
   outside 0x20..0x5f to the range checks below.
2. Inside that range the byte table at 0x443590 (read from the machine here,
   one entry per character) picks a jump-table entry at 0x443588: 0 answers
   1 (space, quote, hyphen and underscore in stock), 1 falls to the range
   checks.
3. The range checks accept digits, uppercase and — reachable only past the
   table range — lowercase; anything else answers 0.

Callers `FUN_004450a0` (tail jump 0x4450b2, the join box's change filter)
and a pointer passed at 0x44614f in `FUN_00445ff0`.

## The oracle

Each case plants one character byte and calls; the event log is empty (the
body makes no calls), so the observations are EAX, EIP, ESP. The model reads
the same table and jump-table bytes from the machine and mirrors the
dispatch. The 72-byte body is compared byte for byte before any case runs.
Mutants `range_checks_skipped`, `lowercase_rejected`, `hyphen_not_allowed`,
`table_offset_wrong`, `answer_inverted` and `table_never_consulted` plant
model faults; each is caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x443540
NAME = "join_name_char_allowed"
TABLE = 0x443590             # the byte table, one entry per character 0x20..0x5f
JUMP_TABLE = 0x443588        # two dwords in stock: 0 -> 0x443561 (answer 1), 1 -> the range checks
RET_ONE = 0x443561
RET_RANGE = 0x44356A
LIMIT = 100                  # no calls, no loop
STOCK = ("558bec" "8b4510" "8a00" "0fbec8" "83c1e0" "83f93f" "7717"
         "0fb68990354400" "ff248d88354400" "b801000000" "5d" "c20c00"
         "3c30" "7c04" "3c39" "7eef" "3c41" "7c04" "3c5a" "7ee7"
         "3c61" "7c04" "3c7a" "7edf" "33c0" "5d" "c20c00")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK)
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; each case plants one character byte and calls."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        stock_bytes(self.machine)
        self.buffer = self.machine.alloc(8)

    def run(self, case):
        (seed, character) = case
        machine = self.machine
        machine.w32(self.buffer, 0)
        machine.mu.mem_write(self.buffer, bytes([character]))
        # Two dummy dwords stand in for the first stack arguments; the third is
        # the character pointer. `ret 0xc` pops all three.
        result = machine.call(ADDR, 0x11110000 + seed, (seed << 3) & 0xFFFFFFFF,
                              self.buffer, limit=LIMIT)
        return {"eax": result,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP)}


def jump_target(machine, index):
    """The word the body jumps to for a table value; read from the machine."""
    return int.from_bytes(machine.read(JUMP_TABLE + 4 * index, 4), "little")


def model(rig, case, mutation=None):
    """What FUN_00443540 should answer, reading the same tables as the body."""
    (seed, character) = case
    machine = rig.machine
    signed = character - 0x100 if character >= 0x80 else character
    in_table = (signed - 0x20) & 0xFFFFFFFF <= 0x3F
    table_address = TABLE + 1 if mutation == "table_offset_wrong" else TABLE
    table_value = machine.read(table_address + ((signed - 0x20) & 0xFF), 1)[0]

    # hyphen_lost claims '-' is not one of the table's four zeros, so it too
    # falls to the range checks below.
    hyphen_lost = mutation == "hyphen_not_allowed" and character == 0x2D
    if in_table and not (mutation == "table_never_consulted"):
        if mutation == "range_checks_skipped":
            answer = 1
        elif jump_target(machine, table_value) == RET_ONE and not hyphen_lost:
            answer = 1
        else:
            allowed = 0x30 <= character <= 0x39 or 0x41 <= character <= 0x5A
            answer = int(allowed)
    else:
        allowed = (0x30 <= signed <= 0x39 or 0x41 <= signed <= 0x5A
                   or (not mutation == "lowercase_rejected" and 0x61 <= signed <= 0x7A))
        answer = int(allowed)

    if mutation == "answer_inverted":
        answer ^= 1
    return {"eax": answer,
            "eip": emu.RET_MAGIC,
            # `ret 0xc` pops the return word and the three arguments, leaving
            # ESP at the call's entry base.
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000}


def fixed_cases():
    """(seed, character): one per decision path, edge characters included."""
    return [(seed, character) for seed, character in enumerate((
        0x00, 0x0B, 0x1F,               # below the table: control characters answer 0
        0x20,                            # space: a table zero, answers 1
        0x21,                            # "!": table one, range checks refuse
        0x26, 0x27,                      # "&" then quote: the quote is a table zero
        0x2C, 0x2D, 0x2E,                # ",", hyphen (table zero), "."
        0x2F, 0x30, 0x39,                # "/", "0" and "9": the digit range
        0x40, 0x41, 0x5A, 0x5B,          # "@", "A", "Z", "[": the uppercase range
        0x5E, 0x5F,                      # "^" then underscore: the last table zero
        0x60, 0x61, 0x7A, 0x7B,          # backtick, "a", "z", "{": lowercase range
        0x7F, 0x80, 0xC3, 0xFF))]        # above the table: signed-negative bytes answer 0


def random_case(rng):
    character = rng.choice((rng.getrandbits(8), rng.getrandbits(8),
                            rng.choice(range(0x20, 0x60)), rng.randrange(256)))
    return (rng.getrandbits(16), character)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "eip", "esp"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} character=0x{case[1]:02x} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("range_checks_skipped", "lowercase_rejected", "hyphen_not_allowed",
             "table_offset_wrong", "answer_inverted", "table_never_consulted")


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