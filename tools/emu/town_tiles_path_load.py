# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00641f60 (town_tiles_path_load) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python town_tiles_path_load.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00641f60

`FUN_00641F60` (`0x641f60..0x642007`, one thiscall pointer in `ECX`, plain `RET`; cited at
drlg.md:45 among the act's start-up calls) picks an act's town tile-set path from its kind
byte and hands it on. Read from `Disasm.java 0x641f60..0x642010` on 2026-12-22:

    00641f8b  FUN_00681ef0 zeroes a 0x103-byte buffer at [EBP-0x107], after clearing
              the byte at [EBP-0x108]
    00641f90  the byte at [ECX+0x480]: 0 takes the path string at 0x6eb280, 1 the one at
              0x6eb2a0 and 2 the one at 0x6eb2c0; any other value skips the call below
    00641fe0  wsprintfA (the import at [0x6cc468]) writes that string with "DATA\\GLOBAL"
              (0x6d4118) as its %s into the buffer at [EBP-0x108]
    00641ff4  FUN_00604a40, first argument the act's words at [ECX+0xc] and second that
              buffer: it takes the first clear of those 32 words and calls FUN_00600790 on
              its address with the path

The three strings are `%s\\Tiles\\Act1\\Town\\Floor.dt1`, `%s\\Tiles\\Act2\\Town\\Ground.dt1`
and `%s\\Tiles\\ACT3\\Kurast\\sets.dt1`, read from game.exe at those addresses, so this opens
the town's tile set of acts 1 to 3. The kind byte is the act number: `XrefsTo` on 2026-12-22
lists one caller, `0x642f1c` inside `FUN_00642da0`, which stores its `DL` argument at
`[act+0x480]` (0x642df6) and passes the same byte to `FUN_00678ad0` at 0x642f2c, the act's
layout choice drlg.md reads. Its callee is the helper datatbls.md shows per lvltypes row: a
null table or name, or a full table of 32, takes an error path through `FUN_00408090` and
`FUN_00408a60` (the lines it pushes are 0x1c, 0x1d and 0x2a).

## The oracle

Everything runs as stock code except `FUN_00600790`, which is hooked to record the word it
was handed as a table index and the path string beside it, and wsprintfA, which Emu routes
to its own formatter; the buffer's bytes therefore do not verify the native formatter. A case
varies the kind byte and which of those 32 words are clear, and the model names the
path each kind takes along with the index the search lands on. Twelve defects are
planted in that model and each has to be caught: `the_kind_byte_comes_from_another_offset`,
`the_case_for_two_does_nothing`, `the_case_for_one_uses_the_act1_path`,
`the_archive_name_is_another_string`, `the_table_starts_at_another_offset`,
`the_table_count_is_one_shorter`, `the_first_clear_entry_is_taken_from_the_end`,
`the_search_takes_the_first_entry_whatever_it_holds`, `the_loader_goes_without_the_path`,
`the_call_is_made_for_every_kind`, `the_dispatch_takes_any_nonzero_byte_as_one_case`
and `the_buffer_length_is_another_number`.

Six fixed cases cover kind 0 with a clear first word, kinds 1 and 2 each behind
a different table, kind 3 and 255 which take nothing, and a table whose only clear word
is the last; the clearing at the top of the function is compared in each. Random cases draw those shapes: 1000 by default and `--seed 7 --count 4000`.

Run it with `cd tools/emu && ./.venv/bin/python town_tiles_path_load.py --exe /path/to/game.exe`.
d2d's camp takes its tiles from `load_town` (components/game/gamedata/gamedata_load.cpp),
which reads the DT1s the town's DS1 names; no counterpart of this call is in d2d, so this is
what one would be compared against.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x641F60            # town_tiles_path_load: one thiscall pointer, plain RET
KIND_AT = 0x480            # the act's kind byte: which act's town tiles to load
PATHS_AT = (0x6EB280, 0x6EB2A0, 0x6EB2C0)     # one format string per act
ARCHIVE_AT = 0x6D4118      # "DATA\\GLOBAL", the %s those strings take
ARCHIVE_OTHER_AT = 0x6D57BC                # another game.exe string, for a planted defect
ACT_TABLE_AT = 0xC         # its level-table words, the first clear one is used
TABLE_ENTRIES = 0x20
LOADER = 0x600790          # records (index, path); everything else runs stock
CLEAR = 0x681EF0           # the memset thunk, whose length the buffer's size shows
BUFFER_LENGTH = 0x103      # what FUN_00681ef0 clears before wsprintfA writes into it
ACT_BLOCK = 0x4C0
CALL_LIMIT = 20_000


class CaseFailure(RuntimeError):
    """A run could not produce its calls."""


class Rig:
    """Runs FUN_00641f60 with FUN_00600790 recorded and answered with 0."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.clears = []
        self.table_at = 0

    def install(self):
        def loader(e):
            slot, path = e.arg(0), e.arg(1)
            index = (slot - self.table_at) // 4 if self.table_at else -1
            self.calls.append((index, e.cstr(path)))
            return 0

        def clear(e):                      # the thunk's callers pop their own words
            self.clears.append((e.arg(1), e.arg(2)))
            return e.arg(0)

        self.machine.hook(LOADER, loader, 2)
        self.machine.hook(CLEAR, clear, 0)


def seed(machine, case):
    """Builds an act whose level-table words the case has set or left clear."""
    act = machine.alloc(ACT_BLOCK)
    machine.mu.mem_write(act + KIND_AT, bytes([case["kind"]]))
    for index, taken in enumerate(case["taken"]):
        if taken:
            machine.w32(act + ACT_TABLE_AT + 4 * index, 0x1000 + index)
    return act


def model(machine, case, claim=None):
    """The (index, path) and the clearing this reading says the function produces."""
    kind_at = KIND_AT + 4 \
        if claim == "the_kind_byte_comes_from_another_offset" else KIND_AT
    byte = machine.read(case["act"] + kind_at, 1)[0]

    paths = list(PATHS_AT)
    if claim == "the_case_for_one_uses_the_act1_path":
        paths[1] = PATHS_AT[0]
    index_of = {0: 0, 1: 1, 2: 2}.get(byte)
    if claim == "the_case_for_two_does_nothing" and byte == 2:
        index_of = None
    if claim == "the_call_is_made_for_every_kind":
        index_of = 0 if index_of is None else index_of
    if claim == "the_dispatch_takes_any_nonzero_byte_as_one_case" and byte:
        index_of = 0

    archive = machine.cstr(ARCHIVE_OTHER_AT) \
        if claim == "the_archive_name_is_another_string" else machine.cstr(ARCHIVE_AT)
    path = machine.cstr(paths[index_of]) % archive if index_of is not None else ""
    calls = [] if index_of is None else [(slot_index(machine, case, claim), path)]

    length = BUFFER_LENGTH - 3 \
        if claim == "the_buffer_length_is_another_number" else BUFFER_LENGTH
    clears = [] if claim == "the_loader_goes_without_the_path" else [(0, length)]
    return calls, clears


def slot_index(machine, case, claim):
    """Which of the act's level-table words the first clear one is."""
    table_at = ACT_TABLE_AT - 4 \
        if claim == "the_table_starts_at_another_offset" else ACT_TABLE_AT
    entries = TABLE_ENTRIES - 1 \
        if claim == "the_table_count_is_one_shorter" else TABLE_ENTRIES
    words = [machine.r32(case["act"] + table_at + 4 * index) for index in range(entries)]
    clear = [offset for offset, word in enumerate(words) if not word]

    if claim == "the_search_takes_the_first_entry_whatever_it_holds":
        return 0
    if claim == "the_first_clear_entry_is_taken_from_the_end":
        return clear[-1] if clear else -1
    return clear[0] if clear else -1


def check(machine, rig, case, claim):
    """Runs one case and diffs what FUN_00600790 was handed against the model."""
    act = seed(machine, case)
    case = dict(case, act=act)
    rig.table_at = act + (ACT_TABLE_AT - 4
                          if claim == "the_table_starts_at_another_offset" else ACT_TABLE_AT)
    rig.calls.clear()
    rig.clears.clear()
    machine.call(FUNC, regs={"ecx": act}, limit=CALL_LIMIT)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"FUN_{FUNC:08x} did not return within the budget")

    want_calls, want_clears = model(machine, case, claim)
    if rig.clears != want_clears:
        return (f"kind={case['kind']}: the clearing is {rig.clears} "
                f"where the model says {want_clears}")
    if rig.calls != want_calls:
        position = next((index for index in range(max(len(want_calls), len(rig.calls)))
                         if index >= len(want_calls) or index >= len(rig.calls)
                         or want_calls[index] != rig.calls[index]), 0)
        return (f"kind={case['kind']} taken={sum(case['taken'])}: "
                f"call {position} is {fmt(rig.calls[position] if position < len(rig.calls) else None)} "
                f"where the model says "
                f"{fmt(want_calls[position] if position < len(want_calls) else None)}")
    return None


def fmt(call):
    if call is None:
        return "none"
    index, path = call
    return f"({index}, {path!r})"


MUTATIONS = ("the_kind_byte_comes_from_another_offset", "the_case_for_two_does_nothing",
             "the_case_for_one_uses_the_act1_path", "the_archive_name_is_another_string",
             "the_table_starts_at_another_offset", "the_table_count_is_one_shorter",
             "the_first_clear_entry_is_taken_from_the_end",
             "the_search_takes_the_first_entry_whatever_it_holds",
             "the_loader_goes_without_the_path", "the_call_is_made_for_every_kind",
             "the_dispatch_takes_any_nonzero_byte_as_one_case",
             "the_buffer_length_is_another_number")


def make_case(rng):
    taken = [rng.random() < 0.5 for _ in range(TABLE_ENTRIES)]
    return {"kind": rng.choice((0, 0, 1, 1, 2, 2, 3, 4, 0xFF)), "taken": taken}


def fixed_cases():
    """Cases whose kind or table make one model defect show."""

    def case(**overrides):
        base = {"kind": 0, "taken": [False] * TABLE_ENTRIES}
        base.update(overrides)
        return base

    return [
        case(),                                                            # kind 0, word 0 clear
        case(kind=1, taken=[True] + [False] * (TABLE_ENTRIES - 1)),   # kind 1, word 1
        case(kind=2),                                                # kind 2, all clear
        case(kind=3),                                                # nothing taken
        case(kind=0xFF),                                             # nothing taken, high byte
        case(taken=[True] * (TABLE_ENTRIES - 1) + [False]),      # the last word is the clear one
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")

    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    cases = list(fixed_cases())
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    def run(claim):
        for index, case in enumerate(cases):
            try:
                difference = check(machine, rig, case, claim)
            except CaseFailure as err:
                return f"case {index}: {err}"
            if difference:
                return f"case {index}: {difference}"
        return None

    difference = run(None)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} (town_tiles_path_load, "
          f"{len(fixed_cases())} of them fixed)")

    if not args.mutation_check:
        return
    for mutation in MUTATIONS:
        caught = run(mutation)
        if not caught:
            raise SystemExit(f"FAIL mutation {mutation} was not caught")
        print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:150]}")
    print(f"ok: {len(MUTATIONS)} mutations for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()