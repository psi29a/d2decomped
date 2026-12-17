# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's guarded state bit test, FUN_0063a460.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u state_bit_test.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 0063a460

FUN_0063a460 is stdcall with one stack argument, the bit index: `ret 4`.  It
answers 0 for a negative index and for an index at or above the bound at
[DAT_00744304] + 0xc4, and otherwise the dword at [[DAT_00744304] + 0xfc] +
(index >> 5) * 4 masked by the table at 0x6ce268, whose entry i is 1 << i.  So
the answer is the bit of that bitmap, kept as its mask value.

The oracle points DAT_00744304 at a block it builds, so the bound and the bitmap
come from the case, runs the real code and checks the answer, both blocks and
the stack the `ret 4` leaves.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBP
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESI
from unicorn.x86_const import UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x63A460
TABLES = 0x744304              # the global that holds the data tables pointer
BOUND = 0xC4                   # the bound inside that block
WORDS = 0xFC                   # the pointer to the bitmap inside that block
MASKS = 0x6CE268               # 32 dwords, entry i is 1 << i
BLOCK = 0x120                  # bytes of the fake block the oracle builds
PAST = None                    # a bent model reads a word holding the bit it tests


class CaseFailure(Exception):
    pass


class Case:
    """One test: the bitmap, the bound and the index."""

    def __init__(self, words, bound, index):
        self.words = words
        self.bound = bound
        self.index = index


def words_for(bound, filler):
    """A bitmap with one dword per 32 indices, the tail filled with `filler`."""
    count = max(1, (bound + 31) // 32)
    return [filler] * count


def as_u32(value):
    return value & 0xFFFFFFFF


def word_at(case, index, claim=None):
    """The bitmap dword the call reads at `index`.

    A slot the case did not build answers with the bit under test, which is what
    a model that indexes the bitmap wrongly ends up reading.
    """
    slot = index >> (4 if claim == "word_index_wrong" else 5)
    if claim == "words_offset_wrong" or not 0 <= slot < len(case.words):
        return 1 << (index & 31)
    return case.words[slot]


def model(case, claim=None):
    """The answer, computed from the case alone."""
    index = case.index
    if index < 0 and claim != "negative_check_dropped":
        return 0
    bound = 0 if claim == "bound_offset_wrong" else case.bound
    if claim == "bound_check_dropped":
        pass
    elif claim == "bound_off_by_one":
        if index > bound:
            return 0
    elif index >= bound:
        return 0
    word = as_u32(word_at(case, index, claim))
    mask = 1 << (index & (15 if claim == "mask_index_wrong" else 31))
    if claim == "returns_bit_number":
        return (index & 31) if word & mask else 0
    return word & mask


CLAIMS = (
    "negative_check_dropped",
    "bound_off_by_one",
    "bound_check_dropped",
    "bound_offset_wrong",
    "words_offset_wrong",
    "word_index_wrong",
    "mask_index_wrong",
    "returns_bit_number",
)


def fixed_cases():
    """(name, Case): each announced boundary of the two guards."""
    return [
        ("first_bit", Case([0x00000001], 8, 0)),
        ("bit_set", Case([0x00000008], 8, 3)),
        ("bit_clear", Case([0x00000008], 8, 4)),
        ("low_bit_of_the_second", Case([0, 0x00000001], 64, 32)),
        ("top_bit", Case([0, 0x80000000], 64, 63)),
        ("negative_index", Case([0xFFFFFFFF], 8, -1)),
        ("at_the_bound", Case([0xFFFFFFFF] * 8, 64, 64)),
        ("past_the_bound", Case([0xFFFFFFFF] * 8, 64, 65)),
        ("empty_bound", Case([0xFFFFFFFF], 0, 0)),
        # a negative index with a bitmap that would answer for it
        ("negative_in_set_bitmap", Case([0x80000000], 32, -32)),
        # bit 1 of the second dword is clear, so a wrong word index reads past it
        ("second_word_bit_clear", Case([0xFFFFFFFF, 0x00000000], 64, 33)),
        # bit 16 set and bit 0 clear, so a wrong mask index answers 1
        ("bit_four_apart", Case([0x00010000], 32, 16)),
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        bound = rng.choice([0, 1, 8, 32, 33, 64])
        words = [rng.getrandbits(32) for _ in words_for(bound, 0)]
        index = rng.randrange(-3, bound + 3)
        cases.append(("random", Case(words, bound, index)))
    return cases


def describe(case):
    return (f"index={case.index} bound={case.bound} "
            f"words={[hex(w) for w in case.words]}")


def verify(machine, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    block = machine.alloc(BLOCK)
    bitmap = machine.alloc(4 * len(case.words))
    machine.w32(block + BOUND, case.bound & 0xFFFFFFFF)
    machine.w32(block + WORDS, bitmap)
    for slot, word in enumerate(case.words):
        machine.w32(bitmap + 4 * slot, as_u32(word))
    machine.w32(TABLES, block)
    entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * 2      # the sentinel and the argument
    answer = machine.call(ADDR, case.index & 0xFFFFFFFF, ecx=0x1234, edx=0x5678, limit=200,
                          regs={"esi": 0x6162, "ebp": 0x4142})
    want = model(case, claim) & 0xFFFFFFFF
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{describe(case)}: the call did not return")
    if answer != want:
        raise CaseFailure(f"{describe(case)}: EAX {answer:#x}, model wants {want:#x}")
    if machine.read(bitmap, 4 * len(case.words)) != \
            b"".join(as_u32(word).to_bytes(4, "little") for word in case.words):
        raise CaseFailure(f"{describe(case)}: the bitmap changed")
    if machine.r32(block + BOUND) != case.bound & 0xFFFFFFFF or machine.r32(block + WORDS) != bitmap:
        raise CaseFailure(f"{describe(case)}: the block changed")
    if machine.mu.reg_read(UC_X86_REG_ESP) != entry_sp + 8:
        raise CaseFailure(f"{describe(case)}: ESP after the ret 4 is "
                          f"{machine.mu.reg_read(UC_X86_REG_ESP):#x}, wanted {entry_sp + 8:#x}")
    if machine.mu.reg_read(UC_X86_REG_EBP) != 0x4142:
        raise CaseFailure(f"{describe(case)}: EBP came back changed")
    if machine.mu.reg_read(UC_X86_REG_ESI) != 0x6162:
        raise CaseFailure(f"{describe(case)}: ESI moved")
    return answer


def main():
    parser = argparse.ArgumentParser(description="the guarded state bit test")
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
    print(f"ok: {len(cases)} cases for FUN_0063a460 state_bit_test")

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
            print(f"caught FUN_0063a460.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()