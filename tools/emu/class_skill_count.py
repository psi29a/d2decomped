#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00646140: the per-class skill count word, verified on local game.exe 1.14d.

Run: uv run python class_skill_count.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 00646140

The reading (capstone over the raw bytes, re-run 2026-12-25) of
0x646140..0x646162, stdcall one word and `ret 4`: it compares the argument
with 6 unsigned (`cmp eax,6` / `ja` at 0x646146), and for an argument above
it returns 0. In range it takes DAT_00744304 (the game pointer), reads the
array pointer at +0xba4 and returns that array's n-th dword. Nothing else
runs: no calls, no writes. The docs treat the result as a class's skill
count: pet-ai.md:367 walks "each skill of the owner's class (FUN_00451f60,
FUN_00646140 / FUN_006460f0)", player-frontier.md:98 and :159 say "one byte
per class skill (`FUN_00646140` count, `FUN_006460f0` the id)", and
shadow_init.py hooks it as `len(skills)` for the owner's class. The sibling
FUN_006460f0 compares an index against this same array word
(`cmp ecx,[esi+edx*4]` at 0x64610e) and reads +0xba8 and +0xbac beside it;
datatbls.md:1007 lists the function among "a loaded table's row n ... with a
bounds check", whose d2d side reads tables into its own containers
(components/txt, gamedata_load) — nothing to port. Nine call sites in
game-calls.tsv include FUN_004ab7e0 and FUN_005696f0 (d2s_skills_write). The
function is unnamed in names.tsv, so this doc names it `class_skill_count`
for what it does. Checks game.exe only; mutants are planted in the model.

Re-check with:

    cd tools/emu && .venv/bin/python class_skill_count.py \
        --exe /path/to/game.exe --mutation-check
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "bound_allows_seven",
    "gate_signed",
    "offset_from_plus_ba8",
    "index_scale_wrong",
    "miss_returns_minus_one",
    "value_truncated_to_byte",
    "array_from_next_global",
)

FUNC = 0x646140
NAME = "class_skill_count"
GAME_POINTER_GLOBAL = 0x744304                    # DAT_00744304, the game pointer the read starts from
NEIGHBOUR_GLOBAL = 0x744308                       # the next data word: a mutant takes its array from here
POINTER_OFFSET = 0xBA4                            # [game + 0xba4]: pointer to the per-class count array
OTHER_POINTER_OFFSET = 0xBA8                      # [game + 0xba8]: d2s_skills_write's total-skill field
ARRAY_BASE = 0x600                                # where the planted arrays live inside the block
OTHER_ARRAY_BASE = 0x700                          # the second array, clear of the first
ARRAY_WORDS = 16                                  # how many dwords get planted at each array
BLOCK_SIZE = 0xC00                                # room for pointers and both arrays


class CaseFailure(Exception):
    pass


def s32(value):
    value &= 0xFFFFFFFF
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


class Case:
    """One call: the index argument and the words planted behind the game pointer."""

    def __init__(self, index, count_words, other_words=None, neighbour_words=None, below_word=None):
        self.index = index & 0xFFFFFFFF
        self.count_words = list(count_words)
        self.other_words = list(other_words) if other_words is not None else []
        self.neighbour_words = list(neighbour_words) if neighbour_words is not None else []
        self.below_word = below_word


class World:
    """The rig: plant a fake game block behind DAT_00744304; nothing is hooked."""

    def __init__(self, machine):
        self.machine = machine
        self.planted = {}                        # every word written, for the model and the checks
        self.addresses = {}                      # array name -> its base address this case

    def plant(self, case):
        machine = self.machine
        block = machine.alloc(BLOCK_SIZE)
        neighbour_block = machine.alloc(BLOCK_SIZE)
        count_base = block + ARRAY_BASE
        other_base = block + OTHER_ARRAY_BASE
        neighbour_count_base = neighbour_block + ARRAY_BASE
        self.addresses = {"count": count_base, "other": other_base, "neighbour": neighbour_count_base}
        # [game + 0xba4] holds the array pointer, exactly as game.exe reads it
        pointers = {block + POINTER_OFFSET: count_base,
                    block + OTHER_POINTER_OFFSET: other_base,
                    neighbour_block + POINTER_OFFSET: neighbour_count_base}
        self.planted = {GAME_POINTER_GLOBAL: block, NEIGHBOUR_GLOBAL: neighbour_block}
        self.planted.update(pointers)
        for address, value in pointers.items():
            machine.w32(address, value)
        machine.w32(GAME_POINTER_GLOBAL, block)
        machine.w32(NEIGHBOUR_GLOBAL, neighbour_block)
        for name, values in (("count", case.count_words), ("other", case.other_words),
                             ("neighbour", case.neighbour_words)):
            base = self.addresses[name]
            for slot, value in enumerate(values):
                machine.w32(base + 4 * slot, value)
                self.planted[base + 4 * slot] = value
        if case.below_word is not None:          # the word just under the array: gate_signed's target
            address = count_base - 4
            machine.w32(address, case.below_word)
            self.planted[address] = case.below_word
        return block


def expected(world, case, claim=None):
    """What the function returns for this index; a bent model answers differently.

    Reads go through `world.planted`, so an address nobody planted reads 0 —
    exactly what a far-away index would find in the real game.exe too, except
    that the mutant never runs there: the model only has to disagree once.
    """
    signed_index = s32(case.index)
    bound = 7 if claim == "bound_allows_seven" else 6
    in_range = signed_index >= 0 and case.index <= bound
    if claim == "gate_signed":
        in_range = signed_index < 7
    read_index = signed_index if claim == "gate_signed" else case.index
    step = (8 if claim == "index_scale_wrong" else 4) * read_index
    if claim == "offset_from_plus_ba8":
        base_address = world.addresses["other"]
    elif claim == "array_from_next_global":
        base_address = world.addresses["neighbour"]
    else:
        base_address = world.addresses["count"]
    if in_range:
        value = world.planted.get(base_address + step, 0)
        return value & 0xFF if claim == "value_truncated_to_byte" else value
    return 0xFFFFFFFF if claim == "miss_returns_minus_one" else 0


def entry_stack():
    """The ESP machine.call starts FUN_00646140 at (before its return word)."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when claimed."""
    world.plant(case)
    want = expected(world, case, claim)
    diffs = []
    answer = machine.call(FUNC, case.index, limit=100_000)
    mu = machine.mu
    if answer != want & 0xFFFFFFFF:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want & 0xFFFFFFFF:#x}")
    for address, value in sorted(world.planted.items()):
        if machine.r32(address) != value:       # the read must write nothing
            diffs.append(f"the call wrote at {address:#x}: now {machine.r32(address):#x}, planted {value:#x}")
            break
    for name, register in (("EBP", UC_X86_REG_EBP), ("ESI", UC_X86_REG_ESI)):
        got = mu.reg_read(register)
        if got:
            diffs.append(f"{name} left at {got:#x}, the model wants 0x0")
    left = mu.reg_read(UC_X86_REG_ESP)
    if left != entry_stack():
        diffs.append(f"ESP left at {left:#x}, the model wants {entry_stack():#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading, including every mutant's witness."""
    count = [0] * ARRAY_WORDS
    for slot in range(ARRAY_WORDS):
        count[slot] = 0x1000_0000 + slot          # a distinct value per index
    count[3] = 0x12345678                          # bytes above the low one differ: truncation's witness
    other = [value ^ 0x5A5A_5A5A for value in count]
    neighbour = [value ^ 0xA5A5_A55A for value in count]

    def sentinels(words):
        words[1], words[2], words[7] = 0x11111111, 0x22222222, 0x77777777
        return words

    return [
        Case(7, sentinels(list(count)), other_words=sentinels(list(other))),          # bound_allows_seven
        Case(0xFFFFFFFF, count, below_word=0x0BADF00D),                               # gate_signed, and a miss
        Case(2, count, other_words=other, neighbour_words=neighbour),                 # the two array sources
        Case(1, count),                                                               # index_scale_wrong
        Case(8, count),                                                               # miss_returns_minus_one
        Case(3, count),                                                               # value_truncated_to_byte
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        index = rng.choice((rng.randrange(0, 16), rng.randrange(0, 0x7FFF_FFFE),
                            rng.randrange(0x8000_0000, 0x1_0000_0000)))
        words = [rng.randrange(1, 0x7FFF_FFFE) for _ in range(ARRAY_WORDS)]
        if rng.random() < 0.3:
            words[rng.randrange(ARRAY_WORDS)] = rng.randrange(0x8000_0000, 0x1_0000_0000)
        case = Case(index, words)
        if rng.random() < 0.5:
            case.other_words = [rng.randrange(1, 0x7FFF_FFFE) for _ in range(ARRAY_WORDS)]
        if rng.random() < 0.5:
            case.neighbour_words = [rng.randrange(1, 0x7FFF_FFFE) for _ in range(ARRAY_WORDS)]
        if rng.random() < 0.3:
            case.below_word = rng.randrange(1, 0x7FFF_FFFE)
        cases.append(case)
    return cases


def describe(case):
    """One line naming the case, for a failure message."""
    return f"index {case.index:#x}, {len(case.count_words)} planted words"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from exc
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()