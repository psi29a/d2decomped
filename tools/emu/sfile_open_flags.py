# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's sfile_open_flags, FUN_00418b50.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u sfile_open_flags.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00418b50

FUN_00418b50 (`sfile_open_flags`) takes no arguments and a plain `RET` (46
bytes, 0x418b50..0x418b7d; storm-file.md's FUN_00418b50 row): EDX :=
DAT_00779058, the open flags FUN_00415f70 stores from game.exe's command line,
and EAX starts at zero. Bit 0 goes in when DAT_00779058's bit 0 is set and
bit 1 when its bit 1 is set, each through its own TEST/JZ pair, so the answer
carries exactly those two bits of that word.

Then the archive head decides a third time: ECX := DAT_0070835c, the first
archive record of Storm's list. A head greater than zero (JLE not taken) with
a nonzero DAT_00779058 leaves the answer as it is. A head of zero or negative
falls to the second test, and there a zero DAT_00779058 ORs bit 0 in as well:
a build with no archive open reads loose files whatever the flags word says.
The two tests share one target, so a nonzero head with a zero flags word also
lands there and ORs bit 0 in.

Five callers ask it (XrefsTo, measured 2026-12-19): FUN_00419980 (SFileOpenFile)
at 0x419987, FUN_0041b650 at 0x41b659, FUN_00418b80 at 0x418b83 and
FUN_0041bca0 twice (0x41bcc8, 0x41bd2b).

The oracle presets the two globals and checks EAX, ESP after the return and
that neither global changed. The mutants drop either bit, read the wrong bit
of the flags word, invert the head test, drop the loose-file OR and OR the
wrong bit. Checks game.exe only: d2d has no Storm counterpart yet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x418B50
FLAGS_WORD = 0x779058                   # DAT_00779058: the open flags FUN_00415f70 stores
ARCHIVE_HEAD = 0x70835C                 # DAT_0070835c: Storm's first archive record
KEEP = 0xA5A5A5A5                       # the preset of a global the call must leave alone
MASK = 0xFFFFFFFF


class CaseFailure(Exception):
    pass


class Case:
    """One call: the two globals as they stand."""

    def __init__(self, flags, head):
        self.flags = flags & MASK
        self.head = head & MASK


def model(case, claim=None):
    """The flags EAX comes back with, from the two globals alone."""
    value = 0
    if case.flags & 1:
        value |= 1
    if case.flags & 2:
        value |= 2
    if claim == "bit_zero_dropped":
        value &= ~1
    if claim == "bit_one_dropped":
        value &= ~2
    if claim == "bit_one_taken_from_bit_zero":
        value = (value & ~2) | (1 if case.flags & 1 else 0)

    # JLE 0x418b76 / JNZ 0x418b7d: a head above zero falls to the JNZ, whose flags
    # still come from TEST ECX,ECX, so it is taken and the answer stands as it is.
    head_open = 0 < case.head <= 0x7FFFFFFF
    if claim == "head_test_inverted":
        head_open = not head_open
    if head_open:
        return value
    # the head is zero or negative: a nonzero flags word leaves the answer, a zero one
    # ORs bit 0 in so a build with no archive open reads loose files
    if case.flags != 0:
        return value
    if claim == "loose_or_dropped":
        return value
    if claim == "loose_or_wrong_bit":
        return value | 2
    return value | 1


def fixed_cases():
    """(flags, head): the four flag combinations against an open and a closed list."""
    return [Case(0, 1), Case(1, 1), Case(2, 1), Case(3, 1),
            Case(0, 0), Case(1, 0), Case(2, 0), Case(3, 0),
            Case(0, 0xFFFFFFFF), Case(3, 0x80000000),
            Case(0xFFFFFFFC, 1), Case(0xFFFFFFFC, 0)]


def random_case(rng):
    flags = rng.choice([0, 1, 2, 3, 0xFFFFFFFC, 0x80000000, 0x7FFFFFFF,
                        rng.getrandbits(32)])
    head = rng.choice([0, 1, 0xFFFFFFFF, 0x80000000, 0x7FFFFFFF, rng.getrandbits(32)])
    return Case(flags, head)


def describe(case):
    return f"flags={case.flags:#x} head={case.head:#x}"


def verify(machine, case, entry_sp, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    machine.w32(FLAGS_WORD, case.flags)
    machine.w32(ARCHIVE_HEAD, case.head)
    eax = machine.call(ADDR, limit=200)
    want = model(case, claim)
    if eax != want:
        raise CaseFailure(f"{describe(case)}: EAX {eax:#x}, model says {want:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{describe(case)}: the call did not return")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != entry_sp + 4:
        raise CaseFailure(f"{describe(case)}: ESP {sp:#x}, the plain RET wants {entry_sp + 4:#x}")
    if machine.r32(FLAGS_WORD) != case.flags:
        raise CaseFailure(f"{describe(case)}: DAT_00779058 changed under the call")
    if machine.r32(ARCHIVE_HEAD) != case.head:
        raise CaseFailure(f"{describe(case)}: DAT_0070835c changed under the call")
    return eax


CLAIMS = (
    "bit_zero_dropped",
    "bit_one_dropped",
    "bit_one_taken_from_bit_zero",
    "head_test_inverted",
    "loose_or_dropped",
    "loose_or_wrong_bit",
)


def main():
    parser = argparse.ArgumentParser(description="Storm's open flags")
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE") or os.environ.get("D2D_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 4       # the return word, no argument
    cases = fixed_cases()
    cases += [random_case(rng) for _ in range(max(0, args.count - len(cases)))]

    for number, case in enumerate(cases):
        try:
            verify(machine, case, entry_sp)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} sfile_open_flags")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, case, entry_sp, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{ADDR:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()