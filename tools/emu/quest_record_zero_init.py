# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058fb80 (quest_record_zero_init) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest_record_zero_init.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0058fb80

Row 0's initializer of the quest init table at 0x731510, called by FUN_00545d80
(thiscall: ECX = a fresh zeroed record, ret plain) with no +0xc8 hook and quest
number +0xe0 left at 0 (quests.md's init-table section).

The stock body, seen in the disassembly of 0x58fb80..0x58fbdd: memset the
callback block from +0xa0, 0x3c bytes to zero; +0xa0 := 0x58fad0; bytes +0xc and
+0xb := 0; dword +0x18 := 0; dword +0xe0 := 0; +0xcc := 0x58fa90 (the "message
was heard" gate, which tests word 0x9b); dword +0xdc := 0x736460 (its message
table); byte +0xa := 1 (open); +0xe8 := 0x58fb40 (plain ret 0xc, always false);
+0xec := 0x58fb50 (quest_record_bit0_gate). The oracle hooks the memset thunk at
0x681ef0 as a recorder, so no CRT runs.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x58FB80
MEMSET = 0x681EF0                 # the memset thunk FUN_0058fb80 calls (pushes, caller pops)

# Every field the stock body writes: offset -> value it holds after.
STORES = {
    0xa0: 0x58FAD0,               # generic block handler, first dword of the cleared block
    0xcc: 0x58FA90,               # message-heard gate (word 0x9b)
    0xdc: 0x736460,               # its message table
    0xe8: 0x58FB40,               # plain ret 0xc, always false
    0xec: 0x58FB50,               # quest_record_bit0_gate (its own doc)
}
ZERO_BYTES = (0xb, 0xc)           # the two zeroed state bytes
ZERO_DWORDS = (0x18, 0xe0)        # plus these two dwords
OPEN_BYTE = 0xa                   # set to 1


class CaseFailure(Exception):
    pass


def check_case(machine, record):
    machine.call(ADDR, ecx=record)
    got_open = machine.r32(record + OPEN_BYTE) & 0xFF
    if got_open != 1:
        raise CaseFailure(f"the open byte is {got_open}, the model says 1")
    for off in list(STORES) + list(ZERO_DWORDS):       # dwords at their value or zero
        want = STORES.get(off, 0)
        got = machine.r32(record + off)
        if got != want:
            raise CaseFailure(f"+{off:#x} holds {got:#x}, the model says {want:#x}")
    for off in ZERO_BYTES:                             # bytes cleared to zero
        got = machine.r32(record + off) & 0xFF
        if got != 0:
            raise CaseFailure(f"byte +{off:#x} holds {got:#x}, the model says 0")
    for off in range(0xA0, 0xDC, 4):                   # everything else in the block is zero
        if off not in STORES and machine.r32(record + off) & 0xFFFFFFFF != 0:
            raise CaseFailure(f"+{off:#x} inside the cleared block is not zero")


def mutated_check(machine, record, name):
    """One bent-expectation run against the real function; None when it matches."""
    machine.call(ADDR, ecx=record)
    if name == "table_is_sibling":                     # +0xcc gets the act5 sibling's gate
        got = machine.r32(record + 0xcc)
        if got != 0x58F870:
            return f"+0xcc holds {got:#x}, the bend says 0x58f870"
    elif name == "open_flag_zero":                     # the open byte stays 0
        got = machine.r32(record + OPEN_BYTE) & 0xFF
        if got != 0:
            return f"the open byte is {got}, the bend says 0"
    elif name == "clear_one_short":                    # the block clear stopped one dword short
        got = machine.r32(record + 0xD8)
        if got == 0:
            return "+0xd8 holds 0, the bend says the clear left junk there"
    return None


MUTATIONS = {
    "table_is_sibling": "the +0xcc slot gets the act5 record's handler instead",
    "open_flag_zero": "the open byte at +0xa stays 0",
    "clear_one_short": "the block clear stops one dword short of its end",
}

REC = 0x2A100000                   # a fresh record page per call


def make_record(machine, rng):
    """A fresh record filled with junk that no expected value can match by luck."""
    machine.mu.mem_write(REC, bytes(rng.randrange(0x100) ^ 0x5A for _ in range(0xF8)))
    return REC


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261213)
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
    calls = []

    def clear(current):
        """Record the memset thunk's arguments and zero its destination."""
        calls.append((current.arg(0), current.arg(1), current.arg(2)))
        current.mu.mem_write(current.arg(0), bytes([current.arg(1) & 0xFF]) * current.arg(2))

    machine.hook(MEMSET, clear, 0)                     # the caller pops its own stack words

    rng = random.Random(args.seed)
    for index in range(args.count):
        record = make_record(machine, rng)
        calls.clear()
        try:
            check_case(machine, record)
        except CaseFailure as e:
            raise SystemExit(f"case {index}: FAIL: {e}") from None
        if calls != [(REC + 0xA0, 0, 0x3C)]:
            raise SystemExit(f"case {index}: the memset thunk got {calls}, one zeroing of +0xa0 was expected")

    print(f"ok: {args.count} calls of FUN_0058fb80")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index in range(args.count):
            record = make_record(machine, rng)
            problem = mutated_check(machine, record, name)
            if problem is not None:
                caught_at = f"case {index} ({reason}): {problem}"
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