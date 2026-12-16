# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's exact stat-list key search, FUN_00624b90.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u stat_list_exact_index.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00624b90

FUN_00624b90 (`stat_list_exact_index`) takes the stat list in EAX and the key in
EDI.  The list's +0 is the entry array, its +4 a signed 16-bit count, and the
entries are 8 bytes with the key in the first dword.  It walks the array by
binary search and answers the index of the entry whose key equals EDI, and -1
when the key is absent, when the count is 0 or negative, and when the count word
sign-extends to a negative number.  It reads the list and the array and writes
neither.

The oracle builds a list and an entry array per case, runs the real search and
checks the answer, both blocks byte for byte and EBX/ESI/EDI across the pushes.
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x624B90
ENTRY = 8                        # bytes per entry: the key dword and the value dword
FILL_KEY = 0x70000000           # the keys the model puts past a case's list
VALUE_BASE = 0x5100             # the value dword of entry i, so a 4-byte stride shows
GUARD = 0xC0C0                  # the bytes past the last entry, which nothing may touch
ECX_IN = 0x1234                 # a register the search does not read as the key


class CaseFailure(Exception):
    pass


def as_u16(value):
    return value & 0xFFFF


def as_u32(value):
    return value & 0xFFFFFFFF


def as_s16(value):
    value = as_u16(value)
    return value - 0x10000 if value >= 0x8000 else value


def as_s32(value):
    value = as_u32(value)
    return value - 0x100000000 if value >= 0x80000000 else value


class Case:
    """One search: the list's keys, the key looked for and the count word."""

    def __init__(self, keys, key, count=None, count_hi=0):
        self.keys = keys             # ascending, read as signed dwords
        self.key = key
        self.count = count           # the word at list +4; None means len(keys)
        self.count_hi = count_hi     # the two bytes above it, which the search ignores

    @property
    def count_field(self):
        return len(self.keys) if self.count is None else self.count


def entry_key(case, index):
    """The key dword at `index`: the case's entries first, then filler."""
    if index < len(case.keys):
        return case.keys[index]
    return FILL_KEY + (index - len(case.keys))


def entry_value(index):
    return VALUE_BASE + index


def entry_at(case, index, claim=None):
    """The dword the search reads at `index`, which a wrong stride moves."""
    if claim == "stride_four":
        return entry_key(case, index // 2) if index % 2 == 0 else entry_value(index // 2)
    return as_s32(entry_key(case, index))


class Scene:
    """The list header, the entry array and guard bytes past the last entry."""

    def __init__(self, machine, case):
        self.machine = machine
        count = as_s16(case.count_field)
        self.slots = max(len(case.keys), count)
        self.array = machine.alloc(ENTRY * max(self.slots, 1) + 16)
        for index in range(self.slots):
            machine.w32(self.array + ENTRY * index, as_u32(entry_key(case, index)))
            machine.w32(self.array + ENTRY * index + 4, as_u32(entry_value(index)))
        for offset in range(ENTRY * self.slots, ENTRY * self.slots + 16, 2):
            machine.mu.mem_write(self.array + offset, struct.pack("<H", GUARD))
        self.list = machine.alloc(8)
        machine.w32(self.list, self.array)
        machine.mu.mem_write(self.list + 4, struct.pack("<HH", as_u16(case.count_field),
                                                        as_u16(case.count_hi)))

    @property
    def bytes_read(self):
        """The array and the list as bytes, before and after the call."""
        self.array_image = self.machine.read(self.array, ENTRY * max(self.slots, 1) + 16)
        self.list_image = self.machine.read(self.list, 8)
        return (self.array_image, self.list_image)


def model(case, claim=None):
    """The index the search answers, computed from the case alone."""
    count = as_s16(case.count_field)
    if claim == "count_unsigned":
        count = as_u16(case.count_field)
    elif claim == "count_dword":
        count = as_s32(as_u16(case.count_field) | (as_u16(case.count_hi) << 16))
    elif claim == "count_off_by_one":
        count = as_s16(case.count_field) + 1
    if count <= 0:
        return 0 if claim == "empty_returns_zero" else -1
    key = as_s32(case.key)
    low, high = 0, count
    while low < high:
        mid = low + (high - low) // 2
        entry = entry_at(case, mid, claim)
        if claim == "unsigned_compare":
            left, right = as_u32(key), as_u32(entry)
        else:
            left, right = key, entry
        if left > right:
            low = mid + 1
        elif left == right:
            return mid
        else:
            high = mid
    return low if claim == "absent_returns_lo" else -1


CLAIMS = (
    "count_unsigned",
    "count_dword",
    "count_off_by_one",
    "empty_returns_zero",
    "stride_four",
    "unsigned_compare",
    "absent_returns_lo",
)


def fixed_cases():
    """(name, Case): each announced boundary of the search."""
    return [
        ("found_first", Case([1, 2, 3], 1)),
        ("found_middle", Case([1, 2, 3, 4, 5], 3)),
        ("found_last", Case([1, 2, 3], 3)),
        ("absent_between", Case([1, 3, 5], 4)),
        ("absent_below", Case([10, 20], 5)),
        ("absent_above", Case([10, 20], 30)),
        ("empty_list", Case([], 1)),
        # the count word sign-extends to a negative number
        ("negative_count", Case([1, 2], 1, count=0x8000)),
        # the two bytes above the count word are stale, so a dword read is negative
        ("stale_high_half", Case([7, 8, 9], 8, count=3, count_hi=0x8000)),
        # a key above every entry: only a one-entry-long count reaches the filler
        ("key_past_the_end", Case([1, 2, 3], FILL_KEY)),
        # keys above 0x7fffffff sort below zero, which an unsigned compare gets wrong
        ("negative_key", Case([-2, -1, 0, 1], -1)),
        # a count below the array: the search stops at the count
        ("count_below_array", Case([1, 2, 3, 4], 4, count=2)),
        # a key that is entry 0's value, so a 4-byte stride reads it as a key
        ("key_equals_a_value", Case([1, 2, 3], VALUE_BASE)),
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        size = rng.randrange(0, 9)
        keys = sorted(rng.sample(range(-4, 40), size)) if size else []
        roll = rng.random()
        if roll < 0.4 and keys:
            key = rng.choice(keys)
        elif roll < 0.5:
            key = -1 - rng.randrange(0, 3)          # a key below all of them
        else:
            key = rng.randrange(-4, 41)
        field = None
        if rng.random() < 0.2:
            field = rng.choice([0, 1, len(keys), 0xFFFF, 0x7FFF])
        cases.append(("random", Case(keys, key, count=field, count_hi=rng.choice([0, 0, 0, 2]))))
    return cases


def describe(case):
    keys = " ".join(f"{k & 0xFFFFFFFF:x}" for k in case.keys)
    return (f"keys=[{keys}] key={case.key & 0xFFFFFFFF:x} "
            f"count={case.count_field & 0xFFFF:x} count_hi={case.count_hi & 0xFFFF:x}")


def verify(machine, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    scene = Scene(machine, case)
    before = scene.bytes_read
    answer = machine.call(ADDR, ecx=ECX_IN, edx=0x5678, limit=4000,
                          regs={"eax": scene.list, "edi": as_u32(case.key),
                                "ebx": 0x5150, "esi": 0x6162})
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise CaseFailure(f"{describe(case)}: did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise CaseFailure(f"{describe(case)}: left ESP at 0x{esp:08x}")
    after = scene.bytes_read
    if after != before:
        raise CaseFailure(f"{describe(case)}: the list or the array changed")
    mu = machine.mu
    if mu.reg_read(UC_X86_REG_EBP) != 0:
        raise CaseFailure(f"{describe(case)}: EBP moved")
    if mu.reg_read(UC_X86_REG_EBX) != 0x5150:
        raise CaseFailure(f"{describe(case)}: EBX came back changed")
    if mu.reg_read(UC_X86_REG_ESI) != 0x6162:
        raise CaseFailure(f"{describe(case)}: ESI came back changed")
    if mu.reg_read(UC_X86_REG_EDI) != as_u32(case.key):
        raise CaseFailure(f"{describe(case)}: EDI moved")
    want = model(case, claim) & 0xFFFFFFFF
    if answer != want:
        raise CaseFailure(f"{describe(case)}: EAX {answer:#x}, model wants {want:#x}")
    return answer


def main():
    parser = argparse.ArgumentParser(description="the exact stat-list key search")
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
    print(f"ok: {len(cases)} cases for FUN_00624b90 stat_list_exact_index")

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
            print(f"caught FUN_00624b90.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()