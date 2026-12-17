# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's sell tab record, FUN_00487e60.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u store_tab_sell_set.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00487e60

FUN_00487e60 takes a tab index in EAX and writes the sell button's five fields
into that tab's 20-byte record in the table at 0x7bc9e0: the dword at +0 is 1,
the word at +8 is 0xd08, the dword at +0xa is 3, the word at +0xe is 4 and the
dword at +0x10 is 4.  It reads nothing and returns the byte offset it computed.

The oracle fills the table with a filler byte, calls the function for each of
eight tab indices and compares the whole table with the model, so a write that
lands in the wrong slot or on the wrong field shows.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x487E60
TABLE = 0x7BC9E0               # the store tab table, inside game.exe's .data (0x705000..)
SLOT = 20                      # bytes per tab
SLOTS = 8                      # the four the docs name, plus four more
FILL = 0x5A                    # the filler byte the table starts as
ACTIVE = 1                     # +0x0: 1 for both button records
GLYPH = 0xD08                  # +0x8: the string the button shows (store.md: 0xd07 buy, 0xd08 sell)
STATE = 3                      # +0xa: menu.md's store-state value, read by FUN_00488b00/FUN_00488f10
SELECT = 4                     # +0xe: the id FUN_00488e10 (tabs_select_by_id) compares
LAST = 4                       # +0x10: 3 for the buy record, 4 for this one


class CaseFailure(Exception):
    pass


class Case:
    """One call: the tab index."""

    def __init__(self, index):
        self.index = index


def writes(claim=None):
    """The five (offset, width, value) the function stores, in its own order."""
    table = (
        (0x00, 4, ACTIVE),
        (0x08, 2, GLYPH),
        (0x0a, 4, STATE),
        (0x0e, 2, SELECT),
        (0x10, 4, LAST),
    )
    if claim == "state_and_select_swapped":
        table = ((0x00, 4, ACTIVE), (0x08, 2, GLYPH), (0x0a, 4, SELECT),
                 (0x0e, 2, STATE), (0x10, 4, LAST))
    elif claim == "active_not_set":
        table = table[1:]
    elif claim == "glyph_off_by_one":
        table = (table[0], (0x08, 2, GLYPH + 1)) + table[2:]
    elif claim == "last_not_set":
        table = table[:4]
    elif claim == "select_not_set":
        table = (table[0], table[1], table[2], table[4])
    return table


def model(case, claim=None):
    """The table bytes after the call, computed from the index alone."""
    stride = SLOT
    base = case.index * stride
    if claim == "index_not_scaled":
        base = case.index
    elif claim == "stride_ten":
        base = case.index * 10
    image = bytearray([FILL]) * (SLOT * SLOTS)
    for offset, width, value in writes(claim):
        at = base + offset
        if 0 <= at and at + width <= len(image):
            image[at:at + width] = value.to_bytes(width, "little")
    return bytes(image)


CLAIMS = (
    "index_not_scaled",
    "stride_ten",
    "active_not_set",
    "glyph_off_by_one",
    "state_and_select_swapped",
    "select_not_set",
    "last_not_set",
)


def fixed_cases():
    """(name, Case): the indices the opener passes, plus the rest of the table."""
    return [("tab_%d" % index, Case(index)) for index in range(SLOTS)]


def random_cases(rng, count):
    return [("random", Case(rng.randrange(0, SLOTS))) for _ in range(count)]


def describe(case):
    return f"index={case.index}"


def verify(machine, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    machine.mu.mem_write(TABLE, bytes([FILL]) * (SLOT * SLOTS))
    answer = machine.call(ADDR, ecx=0x1234, edx=0x5678, limit=200,
                          regs={"eax": case.index, "ebx": 0x5150, "esi": 0x6162,
                                "edi": 0x7172})
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise CaseFailure(f"{describe(case)}: did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise CaseFailure(f"{describe(case)}: left ESP at 0x{esp:08x}")
    got = machine.read(TABLE, SLOT * SLOTS)
    want = model(case, claim)
    if got != want:
        first = next(i for i in range(len(got)) if got[i] != want[i])
        raise CaseFailure(f"{describe(case)}: the table differs at +{first:#x} of the table: "
                          f"got {got[first:first + 8].hex(' ')}, model wants "
                          f"{want[first:first + 8].hex(' ')}")
    mu = machine.mu
    if answer != case.index * SLOT:
        raise CaseFailure(f"{describe(case)}: EAX {answer:#x}, the offset would be "
                          f"{case.index * SLOT:#x}")
    if mu.reg_read(UC_X86_REG_ECX) != 4:      # the constant the function loads into ECX
        raise CaseFailure(f"{describe(case)}: ECX came back {mu.reg_read(UC_X86_REG_ECX):#x}")
    if mu.reg_read(UC_X86_REG_EDX) != 0x5678:
        raise CaseFailure(f"{describe(case)}: EDX moved")
    if mu.reg_read(UC_X86_REG_EBX) != 0x5150:
        raise CaseFailure(f"{describe(case)}: EBX moved")
    if mu.reg_read(UC_X86_REG_ESI) != 0x6162:
        raise CaseFailure(f"{describe(case)}: ESI moved")
    if mu.reg_read(UC_X86_REG_EDI) != 0x7172:
        raise CaseFailure(f"{describe(case)}: EDI moved")
    return answer


def main():
    parser = argparse.ArgumentParser(description="the store sell tab record")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = fixed_cases()
    extra = max(0, args.count - len(cases))
    cases += random_cases(rng, extra)

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_00487e60 store_tab_sell_set")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                try:
                    verify(machine, case, claim)
                except CaseFailure as err:
                    found = (number, name, str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, name, note = found
            print(f"caught FUN_00487e60.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()