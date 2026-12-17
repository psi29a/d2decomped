# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00422140 (sbig_normalize) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sbig_normalize.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00422140

FUN_00422140 is the SBig normaliser: ECX a number, no stack argument, a plain
RET (`0x422140..0x4221a2`). A number keeps its entry count at +0, used count at
+4, dword buffer at +8, grow step at +0xc and first digit index at +0x10
(source-sbig.md); the used count minus that index is the live span. At a zero
span nothing runs; otherwise each round probes `sbig_last_entry` (FUN_00420fe0,
the address of digits[count-1], 0 when the count is 0) and while the probed
digit reads 0 the used count drops by one — a trailing-zero strip. The walk ends
at a non-zero probe or once the probed index reaches the base, which leaves the
used count at the base. The resize block at 0x42216a..0x422190 runs only from a
round whose used count is 0; the cases below keep it above 0 throughout (an
entry with +4 < +0x10 would walk down to that state and then read through
sbig_last_entry's NULL at absolute address 0, which this emulator does not map).
The answer left in EAX is the probe's address on a non-zero stop, the
pre-decrement used count on a base stop and 0 when nothing was live; callers
drop it (source-frontier.md:64 records `sbig_cmp_digit_dword` dropping it).

The oracle scripts the number block and a pattern-filled digit buffer into game
memory and runs the function as-is — `sbig_last_entry` is a pure reader, so no
hook is needed. It compares the used count and the whole number block against a
Python model of the walk, the digit buffer untouched with its guard behind it,
the number block's sentinel tail, ESI/EDI/EBX preserved, EAX per exit kind and
the ESP after the plain RET. Six fixed cases cover an empty no-op, a base equal
to the used count, a strip stopping at a non-zero digit, a strip down to an
empty range with its integer EAX, a base above 0 and a non-zero top that exits
on the first probe; random padding covers the rest up to 60. Six planted
defects — a probe one entry past the end, a stop above the base, a skipped
first probe, the wrong EAX kind on a base stop, a store that keeps the used
count and an ignored zero-span test — each diverge on a fixed case. Checks
game.exe only; d2d has no counterpart yet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x422140
CAP, USED, BUFFER, STEP, FIRST = 0x0, 0x4, 0x8, 0xC, 0x10
NUMBER_BLOCK = 0x20           # the five fields +0..+0x13, then a sentinel tail
BUFFER_DWORDS = 48            # far more than any case's used count reaches
GUARD = 0x40                  # bytes behind each block that nothing may touch
CALL_LIMIT = 100000
MASK = 0xFFFFFFFF

MUTATIONS = ("probe_one_past", "stop_above_base", "first_probe_skipped",
             "base_stop_eax_pointer", "store_keeps_count", "zero_span_ignored")

mutation = None


class CaseFailure(Exception):
    pass


def fixed_cases():
    """No-ops, the strip to a non-zero digit, the strip down to empty and two bases."""
    return [
        {"first": 0, "count": 0, "words": []},
        {"first": 3, "count": 3, "words": [0x11110001] * 7},
        {"first": 0, "count": 3, "words": [0xD00D0001, 0, 0]},
        {"first": 0, "count": 3, "words": [0, 0, 0]},
        {"first": 2, "count": 4, "words": [0x5A5A0000, 0x5A5A0001, 0xD00D0002, 0]},
        {"first": 1, "count": 4, "words": [0, 0, 0x5A5A0002, 0xD00D0003]},
    ]


def random_case(rnd):
    """Random bases, counts and a mixed zero/non-zero used range."""
    first = rnd.randint(0, 4)
    count = first + rnd.randint(1, 9)
    words = []
    for _ in range(first):
        words.append((rnd.randrange(1, 256) << 24) | rnd.randrange(1, 0x10000))
    for _ in range(count - first):
        words.append(rnd.choice([0, (rnd.randrange(1, 256) << 24) | rnd.randrange(1, 0x10000)]))
    return {"first": first, "count": count, "words": words}


def model(case, buf_ptr):
    """The walk's outcome: the final used count and EAX, per the disassembly."""
    first = case["first"]
    words = case["words"]

    def probe(index):
        if mutation == "probe_one_past":
            index = (index + 1) & MASK
        return 0 if not 0 <= index < len(words) else words[index]

    live = (case["count"] - first) & MASK
    used = case["count"]
    eax = live
    if live == 0 and mutation != "zero_span_ignored":
        return used, eax
    stop_target = first + 1 if mutation == "stop_above_base" else first
    first_round = True
    for _ in range(live + (case["count"] - first) + 32):
        index = (used - 1) & MASK
        if not (first_round and mutation == "first_probe_skipped"):
            if probe(index):
                eax = buf_ptr + index * 4
                break
        first_round = False
        old = used
        if mutation != "store_keeps_count":
            used = index
        if index == stop_target:
            eax = buf_ptr + index * 4 if mutation == "base_stop_eax_pointer" else old
            break
    return used, eax


def check_one(machine, state, case):
    """Script one number, run the function and compare each observable."""
    buf = state["buf"]
    for index, value in enumerate(case["words"]):
        machine.w32(buf + index * 4, value)
    machine.w32(state["num"] + CAP, max(case["count"] + 3, case["first"] + 4))
    machine.w32(state["num"] + USED, case["count"])
    machine.w32(state["num"] + BUFFER, buf)
    machine.w32(state["num"] + STEP, 0x40)
    machine.w32(state["num"] + FIRST, case["first"])
    machine.w32(state["num"] + 0x14, 0xDEADBEEF)
    machine.w32(state["num"] + 0x18, 0xFEEDFACE)
    block_before = bytes(machine.read(state["num"], NUMBER_BLOCK))
    buffer_before = bytes(machine.read(buf, BUFFER_DWORDS * 4))
    used_expected, eax_expected = model(case, buf)
    machine.call(FUNC, ecx=state["num"], limit=CALL_LIMIT,
                 regs={"EBX": 0x12345678, "ESI": 0x9ABCDEF0, "EDI": 0x2468ACE0})
    used_after = machine.r32(state["num"] + USED)
    if used_after != used_expected:
        raise CaseFailure(f"case {case!r}: used count {used_after:#x}, expected {used_expected:#x}")
    block_after = bytearray(block_before)
    block_after[USED:USED + 4] = (used_expected & MASK).to_bytes(4, "little")
    if bytes(machine.read(state["num"], NUMBER_BLOCK)) != bytes(block_after):
        raise CaseFailure(f"case {case!r}: the number block changed beyond the used count")
    if bytes(machine.read(buf, BUFFER_DWORDS * 4)) != buffer_before:
        raise CaseFailure(f"case {case!r}: the digit buffer changed")
    for address in (state["num"] + NUMBER_BLOCK, buf + BUFFER_DWORDS * 4):
        if bytes(machine.read(address, GUARD)) != b"\x00" * GUARD:
            raise CaseFailure(f"case {case!r}: a guard behind a block changed")
    for name, reg, value in (("EBX", UC_X86_REG_EBX, 0x12345678), ("ESI", UC_X86_REG_ESI, 0x9ABCDEF0),
                             ("EDI", UC_X86_REG_EDI, 0x2468ACE0)):
        got = machine.mu.reg_read(reg)
        if got != value:
            raise CaseFailure(f"case {case!r}: {name} came back as {got:#x}")
    eax_after = machine.mu.reg_read(UC_X86_REG_EAX)
    if eax_after != eax_expected:
        raise CaseFailure(f"case {case!r}: EAX {eax_after:#x}, expected {eax_expected:#x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise CaseFailure(f"case {case!r}: post-call ESP {esp:#x}")


def check(machine, count):
    """Fill the blocks once, run the fixed cases and random padding up to count."""
    state = {"num": machine.alloc(NUMBER_BLOCK + GUARD), "buf": machine.alloc(BUFFER_DWORDS * 4 + GUARD)}
    rnd = random.Random(20261217)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rnd))
    for entry in cases:
        check_one(machine, state, entry)
    return len(cases)


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then each defect)."""
    global mutation
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.exe is None:
        env = os.environ.get("D2_GAME_EXE")
        args.exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    count = max(args.count, len(fixed_cases()))
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {check(emu.Emu(str(args.exe)), count)} cases for FUN_00422140 sbig_normalize")
    if args.mutation_check:
        for name in MUTATIONS:
            mutation = name
            try:
                check(emu.Emu(str(args.exe)), count)
            except CaseFailure as err:
                print(f"caught: {name} ({err})")
            else:
                print(f"NOT CAUGHT: {name}")
                raise SystemExit(1)


if __name__ == "__main__":
    main()