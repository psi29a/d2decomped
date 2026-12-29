#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's arena table load, FUN_006649b0.

    cd tools/emu
    .venv/bin/python arena_table_load.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006649b0

unnamed-frontier.md:512 lists this as `experience_loss_txt_load` and describes an "arena
column"; what follows is the disassembly at 0x6649b0..0x664aa5 (`RET`, no stack arguments)
with the column entries it builds read back out of its own frame, so a case can say exactly
what the loader hands to CompileTxt and where the answer lands.

Entry: ECX carries whatever `FUN_00619300`'s caller handed it (the table load passes its own
first argument on), and that word is pushed as the first argument of `FUN_006122f0`. The body
zeroes 25 words of its frame, fills eight 0x14-byte column entries at `[ebp-0xa0]`, pushes
the record size, a null row count pointer, that array, the table's name and ECX, calls
CompileTxt once and stores its answer at `[0x96d608]`.

```asm
          xor eax, eax / push 0x1c / push eax        ; record size 28, no rows out
          mov edx, 2                                 ; the type word of every column below
          25 dwords of the frame zeroed ([ebp-0x98] .. [ebp-4])
          lea eax, [ebp - 0xa0]                      ; eight entries of 0x14 bytes:
             0x6ee64c "Suicide"            type 2 size 0 offset 0    link 0
             0x6ee640 "PlayerKill"         type 2 size 0 offset 4    link 0
             0x6ee62c "PlayerKillPercent"  type 2 size 0 offset 8    link 0
             0x6ee620 "MonsterKill"        type 2 size 0 offset 0xc   link 0
             0x6ee614 "PlayerDeath"        type 2 size 0 offset 0x10  link 0
             0x6ee600 "PlayerDeathPercent" type 2 size 0 offset 0x14  link 0
             0x6ee5f0 "MonsterDeath"       type 2 size 0 offset 0x18  link 0
             0x6d9060 "end"                the terminator entry, its four words left zero
          push eax (that array) / push 0x6ee654 "arena" / push ecx
00664a98  call 0x6122f0                              ; CompileTxt(pool, name, columns, 0, 28)
00664a9d  mov [0x96d608], eax                        ; the table's records
00664aa2  mov esp, ebp / pop ebp / ret               ; the five words are not popped by anyone
```

The addresses above are the ones in the listing; the store sits at 0x664a9d. `[0x96d608]` is
what `table_element_pointer` (FUN_00664ab0) indexes at 0x1c a row and `table_96d608_free`
frees, which is why the record size here is 28. The eight strings were read out of the
image's .rdata at those addresses; "arena" is the name CompileTxt is given, and table-loaders.md
records the entry layout it expects (name, type, size, record offset, link, ended by `end`).

Every claim a case can bend is listed below as a planted defect, so one that game.exe does
not actually make shows up as a difference in the recorded call.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6649B0

COMPILE_TXT = 0x6122F0                  # (pool, name, column list, &rows, record size)
TABLE_GLOBAL = 0x96D608                 # the records this stores its answer at

NAME_ARENA = 0x6EE654                   # "arena"
END_NAME = 0x6D9060                     # "end"
COLUMN_NAMES = (0x6EE64C, 0x6EE640, 0x6EE62C, 0x6EE620, 0x6EE614, 0x6EE600, 0x6EE5F0)
COLUMN_TEXT = ("Suicide", "PlayerKill", "PlayerKillPercent", "MonsterKill", "PlayerDeath",
               "PlayerDeathPercent", "MonsterDeath")

ENTRY_SIZE = 0x14                       # a column entry: name, type, size, offset, link
COLUMNS = len(COLUMN_NAMES) + 1         # the seven columns and the `end` terminator
RECORD_SIZE = 0x1C                      # what the loader pushes as the record size
COLUMN_TYPE = 2                         # every column is a dword number
COLUMN_OFFSET_STEP = 4
FRAME_WORDS = 8 * ENTRY_SIZE // 4       # the 40 words the entries occupy
FRAME_BYTES = FRAME_WORDS * 4           # and the 0xa0 bytes `sub esp` makes room for

PATTERN = 0xCDCDCDCD                    # what an untouched frame word still reads as
ANSWER_TABLE = 0x5A5A_0000              # what CompileTxt answers with
POOL_IN, ESI_IN, EDI_IN, EBX_IN, EBP_IN = 0x1357_9BDF, 0x7172_7374, 0x8182_8384, 0x6162_6364, 0x4142_4344
CALL_LIMIT = 400

CLAIMS = (
    "record_size_word",                 # 0x20 pushed instead of 0x1c
    "rows_out_word",                    # the column array's address pushed as the row count pointer
    "table_name_other",                 # a column's name pushed instead of "arena"
    "pool_not_passed",                  # zero pushed where ECX arrives
    "first_two_columns_swapped",        # PlayerKill before Suicide
    "column_type_three",                # type 3 (a word) instead of 2 (a dword)
    "column_offsets_stride_eight",      # offsets step by 8, so the record would hold gaps
    "column_sizes_not_zeroed",          # the size field left as it was found
    "column_links_written",             # the record size written into each link instead of zero
    "terminator_missing",               # no `end` entry at the end
    "terminator_name_zero",              # the terminator's name written as null
    "columns_base_higher",              # the array handed on from one word further up
    "answer_store_dropped",             # [0x96d608] left as it was
    "answer_store_moved",               # stored at +4 of where it belongs
    "answer_stored_constant",           # a constant stored instead of CompileTxt's answer
)


class CaseFailure(Exception):
    pass


def written_words(claim=None):
    """The frame's words as the loader writes them, by slot: entry k starts at word `5k`.

    Each entry holds its name pointer, its type, its size, its record offset and its link, in
    the order table-loaders.md names. A claim writes different values here; anything a claim
    leaves out reads back as the pattern the frame was filled with.
    """
    words = {}

    def put(slot, value):
        words[slot] = value & 0xFFFFFFFF

    names = list(COLUMN_NAMES)
    if claim == "first_two_columns_swapped":
        names[0], names[1] = names[1], names[0]
    for index, name in enumerate(names):
        base = index * ENTRY_SIZE // 4
        put(base, name)                                             # the name pointer
        kind = 3 if claim == "column_type_three" else COLUMN_TYPE
        put(base + 1, kind)                                          # its type
        put(base + 2, PATTERN if claim == "column_sizes_not_zeroed" else 0)   # its size
        step = 2 * COLUMN_OFFSET_STEP if claim == "column_offsets_stride_eight" \
            else COLUMN_OFFSET_STEP
        put(base + 3, index * step)                                  # its record offset
        put(base + 4, RECORD_SIZE if claim == "column_links_written" else 0)   # its link

    terminator = COLUMNS - 1
    base = terminator * ENTRY_SIZE // 4
    put(base, 0 if claim == "terminator_name_zero" else END_NAME)
    if claim != "terminator_missing":
        for field in range(1, 5):                                   # and its four zero words
            put(base + field, 0)
    return words


def model(case, claim=None):
    """The recorded calls and the answer this case must give."""
    log = []
    pool = 0 if claim == "pool_not_passed" else case["pool"]
    name = COLUMN_NAMES[0] if claim == "table_name_other" else NAME_ARENA
    rows_out = (COLUMNS - 1) * ENTRY_SIZE if claim == "rows_out_word" else 0
    record_size = 0x20 if claim == "record_size_word" else RECORD_SIZE
    base = case["frame_base"] + (ENTRY_SIZE if claim == "columns_base_higher" else 0)

    columns = []
    written = written_words(claim)
    for index in range(COLUMNS):
        fields = []
        for field in range(5):
            slot = (base - case["frame_base"]) // 4 + index * 5 + field
            fields.append(written.get(slot, PATTERN))
        columns.append((resolve(fields[0]),) + tuple(fields[1:]))
    log.append(("compile_txt", pool, name, base, rows_out, record_size))
    log.extend(columns)

    # The store itself is not a call: verify reads [0x96d608] and the word above it.
    return log, (ANSWER_TABLE if claim == "answer_stored_constant" else case["answer"])


def read_entries(machine, base, count):
    """The column entries at a frame address, as raw words with any name resolved."""
    columns = []
    for index in range(count):
        fields = [machine.r32(base + index * ENTRY_SIZE + field * 4) for field in range(5)]
        columns.append(tuple(resolve(field) if position == 0 else field
                             for position, field in enumerate(fields)))
    return columns


def resolve(word):
    """A name pointer as its text, so a case can say which string it holds; 0 when unknown."""
    for address, text in zip(COLUMN_NAMES, COLUMN_TEXT):
        if word == address:
            return text
    if word == END_NAME:
        return "end"
    if word == NAME_ARENA:
        return "arena"
    return 0


class World:
    """The frame's contents after the load, and everything it recorded."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.case = None
        machine.hook(COMPILE_TXT, self.on_compile_txt, 0)      # nobody pops its five words

    def build(self, case):
        """Fill the frame's ground with the pattern and put a known word in the global."""
        self.case = case
        machine = self.machine
        base = entry_stack() - 4 - FRAME_BYTES          # past the pushed EBP
        for slot in range(-8, FRAME_WORDS + 8):
            machine.w32(base + slot * 4, PATTERN)
        machine.w32(TABLE_GLOBAL, case["previous"])
        machine.w32(TABLE_GLOBAL + 4, 0)
        case["frame_base"] = base

    def note(self, name, args):
        """Record one call with its arguments as words."""
        self.calls.append((name,) + tuple(word & 0xFFFFFFFF for word in args))

    def on_compile_txt(self, callee):
        """CompileTxt: the pool, the table's name, its column list, a row count pointer and
        the record size, with the entries themselves read back out of that frame."""
        base = callee.arg(2)
        self.note("compile_txt", (callee.arg(0), callee.arg(1), base, callee.arg(3), callee.arg(4)))
        for column in read_entries(callee, base, COLUMNS):
            self.calls.append(column)
        return self.case["answer"]

    def frame_after(self, case):
        """Where the answer went: the global and the word above it."""
        return [self.machine.r32(TABLE_GLOBAL), self.machine.r32(TABLE_GLOBAL + 4)]


def store_wanted(case, claim, answer):
    """What [0x96d608] and the word above it hold once the load has run."""
    if claim == "answer_store_dropped":              # nothing written: the old table stays
        return [case["previous"] & 0xFFFFFFFF, 0]
    if claim == "answer_store_moved":                # stored one word further up
        return [case["previous"] & 0xFFFFFFFF, answer & 0xFFFFFFFF]
    value = ANSWER_TABLE if claim == "answer_stored_constant" else answer
    return [value & 0xFFFFFFFF, 0]


def entry_stack():
    """The ESP the callee starts with: its magic return address and no stack arguments."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def describe(case):
    """A line saying which case failed."""
    return f"pool {case['pool']:#x}, previous {case['previous']:#x}, answer {case['answer']:#x}"


def make(**overrides):
    """One case over the shared shape."""
    case = {"pool": POOL_IN, "previous": 0x1111_1111, "answer": ANSWER_TABLE}
    case.update(overrides)
    return case


def fixed_cases():
    """A fresh global, one already holding a table, and two pools."""
    return [
        ("a table loaded into an empty global", make()),
        ("the global still holding a previous table", make(previous=0xDEAD_BEEF)),
        ("a null pool", make(pool=0, answer=0x5A5A_0111)),
        ("a pool that looks like a heap pointer", make(pool=emu.HEAP + 0x4000, answer=0x5A5A_0222)),
    ]


def random_cases(rng, count):
    """Random pools, previous tables and answers."""
    cases = []
    for number in range(count):
        case = make(pool=rng.choice([0, rng.randrange(0x1000, 0x40_0000)]),
                    previous=rng.choice([0, rng.randrange(0x2000_0000)]),
                    answer=rng.randrange(0x4000_0000))
        cases.append((f"random {number}", case))
    return cases


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent one when a claim is given."""
    world.calls.clear()
    entry = entry_stack()
    world.build(case)
    calls, want_answer = model(case, claim)
    answer = machine.call(ADDR, limit=CALL_LIMIT, ecx=case["pool"],
                          regs={"esi": ESI_IN, "edi": EDI_IN, "ebx": EBX_IN, "ebp": EBP_IN})
    diffs = []
    if world.calls != calls:
        for index, (got, want) in enumerate(zip(world.calls, calls)):
            if got != want:
                diffs.append(f"call {index} {got} wants {want}")
                break
        else:
            diffs.append(f"{len(world.calls)} words recorded, the model wants {len(calls)}")
    stored = world.frame_after(case)
    want_store = store_wanted(case, claim, want_answer)
    if stored != want_store:
        diffs.append(f"[{TABLE_GLOBAL:#x}] and the word above hold {stored[0]:#x}, "
                     f"{stored[1]:#x}; the model wants {want_store[0]:#x}, {want_store[1]:#x}")
    if answer != (want_answer & 0xFFFFFFFF):
        diffs.append(f"the answer was {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != entry + 4:
        diffs.append(f"ESP left at {left:#x}, the model wants {entry + 4:#x}")
    for register, want_value in ((UC_X86_REG_ECX, case["pool"] & 0xFFFFFFFF),
                                 (UC_X86_REG_ESI, ESI_IN), (UC_X86_REG_EDI, EDI_IN),
                                 (UC_X86_REG_EBX, EBX_IN), (UC_X86_REG_EBP, EBP_IN)):
        if machine.mu.reg_read(register) != want_value:
            diffs.append(f"register {register:#x} moved (wanted {want_value:#x})")
    if diffs:
        raise CaseFailure(f"{describe(case)}: " + "; ".join(diffs))


def main():
    parser = argparse.ArgumentParser(description="the arena table load of game.exe")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    world = World(machine)
    fixed = fixed_cases()
    cases = fixed + random_cases(random.Random(args.seed), max(0, args.count - len(fixed)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_006649b0 arena_table_load")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except CaseFailure as err:
                    found = f"case {number} {name}: {err}"
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_006649b0.{claim} — {found}")
        print("mutants ok")


if __name__ == "__main__":
    main()