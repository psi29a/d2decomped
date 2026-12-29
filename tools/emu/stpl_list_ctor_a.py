# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00641f60's neighbour, FUN_006104a0 (stpl_list_ctor_a), in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python stpl_list_ctor_a.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006104a0

`FUN_006104A0` (`0x6104a0..0x61054a`, one thiscall pointer in `ECX`, bare `RET`, the pointer
returned) gives a Storm hash-table sub-object its empty form. Read from
`Disasm.java 0x6104a0..0x610560` on 2026-12-22:

    006104a9  [obj] takes the function-pointer table at 0x6e62b4
    006104bc  the master list header at obj + 4 is written {0xdddddddd, obj+8, ~(obj+8)}
    006104d8  that header's first word read against 0xc: it reads the marker just stored, so
              FUN_0060e820 (the drain h-lists.md documents) runs on it, then the header takes
              {0xc, obj+8, ~(obj+8)}
    006104ca  obj + 0x10 and the four descriptor words at obj + 0x14..0x20 are cleared
    006104f4  FUN_0060f9d0 on the descriptor at obj + 0x14 with the word 4, after
              [obj+0x24] takes 3
    00610510  for each of those 3 + 1 records of the arena: a record whose first word does not
              read 4 is drained and takes {4, rec+4, ~(rec+4)}; one that reads 4 is left alone

`XrefsTo 0x6104a0` on 2026-12-22 lists two call sites, both in `FUN_00611200`: the sub-object
at +4 (0x611245) and the one at +0x2c (0x61124d), which then initialises the third at +0x54
through `FUN_00610b30`. That twin stores the table at 0x6e62c8 — five slots on, the same table
from its slot 5 — and differs only in answering with `FUN_0060ecb0` and `FUN_006100b0` instead.

## The oracle

The object arrives pre-filled, and so does an arena of eight records that the case places where
the emulator puts it. Both callees are hooked: the drain is recorded, and the grow hands over
that arena and records the descriptor and its word, which stands in for what stock
`FUN_0060f9d0` allocates (h-lists.md and stpl_hash_rehash.py describe it; unnamed-frontier.md:373).
The model predicts the object's bytes from the offsets above, the call log, and every arena
byte: a record the walk reaches and finds unmarked is rewritten, a settled one keeps its old
links, and the records past the mask keep theirs. Twelve defects are planted in that model and
each has to be caught: `the_table_pointer_is_another_address`, `the_master_offset_is_four`,
`the_master_link_is_the_header_itself`, `the_complement_is_left_plain`,
`the_bucket_offset_is_twelve`, `the_mask_is_one_more`, `the_last_bucket_is_skipped`,
`the_bucket_stride_is_eight`, `the_walk_starts_at_the_second_record`,
`the_drain_of_a_settled_bucket_runs`, `the_grow_takes_three_records` and
`the_descriptor_words_are_left_alone`.

Six fixed cases fill the object one way and the arena another: no record settled, one settled
with junk links of its own, half of them settled, records past the mask marked so a longer walk
shows, every record settled, and an empty object with an untouched arena. Random cases draw
those shapes, 1000 by default and `--seed 7 --count 4000`.

Run it with `cd tools/emu && ./.venv/bin/python stpl_list_ctor_a.py --exe /path/to/game.exe`.
d2d has no Battle.net hash table of this shape, so there is nothing to compare a port against;
the two calls its callers make are what a port would have to reproduce.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6104A0            # stpl_list_ctor_a: one thiscall pointer, bare RET, the pointer back
OBJECT_SIZE = 0x30        # what it writes, plus a tail no store may reach
TABLE_AT = 0x6E62B4       # the function-pointer table stored at [obj]
TABLE_OTHER_AT = 0x6E62C8                      # the same table five slots on (stpl_list_ctor_b)
DRAIN = 0x60E820          # stpl_list_unlink_all: thiscall, no stack word (h-lists.md)
GROW = 0x60F9D0           # grows the descriptor at +0x14, one stack word, RET 4
MASTER_AT = 0x4           # the object's own list header
DESCRIPTOR_AT = 0x14      # the descriptor: four words, the third its arena pointer
CLEARED_AT = (0x10, 0x14, 0x18, 0x1C, 0x20)     # what the prologue clears before the grow
ARENA_WORD = DESCRIPTOR_AT + 8
MASK_AT = 0x24            # buckets minus one
MARKER = 0xDDDDDDDD       # what a fresh record and a fresh master header carry
SETTLED = 4               # a bucket whose first word reads this is left alone
MASTER_OFFSET = 0xC       # the master header's link offset once set
RECORD = 0xC              # a bucket's size
ARENA_RECORDS = 8         # more records than the mask asks for, so a longer walk shows
CALL_LIMIT = 20_000
JUNK = 0x5A5AA5A5


class CaseFailure(RuntimeError):
    """A run could not produce its observations."""


class Rig:
    """Runs FUN_006104a0 with both callees recorded and the arena handed over by the grow."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.arena = 0

    def install(self):
        def drain(e):                          # a plain RET: no word for it to pop
            self.calls.append(("drain", e.arg(0) if False else self.ecx()))
            return 0

        def grow(e):
            descriptor, count = self.ecx(), e.arg(0)
            self.machine.w32(descriptor + 8, self.arena)
            self.calls.append(("grow", descriptor, count))
            return 0

        self.machine.hook(DRAIN, drain, 0)
        self.machine.hook(GROW, grow, 1)

    def ecx(self):
        return self.machine.mu.reg_read(emu.UC_X86_REG_ECX)


def seed(machine, case):
    """An object full of junk and an arena whose records the case marks."""
    obj = machine.alloc(OBJECT_SIZE)
    machine.mu.mem_write(obj, bytes(pattern(OBJECT_SIZE)))
    arena = machine.alloc(RECORD * ARENA_RECORDS)
    for index, state in enumerate(case["records"]):
        word, links = state
        machine.w32(arena + RECORD * index, word)
        machine.w32(arena + RECORD * index + 4, links)
        machine.w32(arena + RECORD * index + 8, (links ^ JUNK) & 0xFFFFFFFF)
    for index in range(len(case["records"]), ARENA_RECORDS):
        word, links = pattern(RECORD), JUNK + index
        machine.w32(arena + RECORD * index, int.from_bytes(word[:4], "little"))
        machine.w32(arena + RECORD * index + 4, links)
        machine.w32(arena + RECORD * index + 8, (links ^ JUNK) & 0xFFFFFFFF)
    return obj, arena


def model(machine, case, claim=None):
    """What the function should leave behind: its object's bytes, the calls and the arena."""
    obj, arena = case["obj"], case["arena"]
    mask = 4 if claim == "the_mask_is_one_more" else 3
    table = TABLE_OTHER_AT if claim == "the_table_pointer_is_another_address" else TABLE_AT
    master_offset = 4 if claim == "the_master_offset_is_four" else MASTER_OFFSET
    link = obj + MASTER_AT if claim == "the_master_link_is_the_header_itself" else obj + MASTER_AT + 4
    complement = (obj + MASTER_AT + 4) if claim == "the_complement_is_left_plain" else ~link

    written = {0: table, MASTER_AT: master_offset, MASTER_AT + 4: link,
               MASTER_AT + 8: complement & 0xFFFFFFFF}
    for offset in CLEARED_AT:
        written[offset] = arena if offset == ARENA_WORD else 0
    written[MASK_AT] = mask
    if claim == "the_descriptor_words_are_left_alone":
        for offset in CLEARED_AT:
            del written[offset]

    first = RECORD if claim == "the_walk_starts_at_the_second_record" else 0
    stride = 8 if claim == "the_bucket_stride_is_eight" else RECORD
    stops = mask - 1 if claim == "the_last_bucket_is_skipped" else mask
    walked = [arena + first + stride * step for step in range(stops + 1)]

    calls = [("drain", obj + MASTER_AT), ("grow", obj + DESCRIPTOR_AT,
                                             3 if claim == "the_grow_takes_three_records" else 4)]
    before = case["arena_before"]
    arena_after = bytearray(before)
    for address in walked:
        at = address - arena
        settled = int.from_bytes(bytes(before[at:at + 4]), "little") == SETTLED
        if claim == "the_drain_of_a_settled_bucket_runs" or not settled:
            calls.append(("drain", address))
        if settled:
            continue                        # a record that reads 4 is left as it stands
        offset_value = MASTER_OFFSET if claim == "the_bucket_offset_is_twelve" else SETTLED
        record_link = address + 4
        for step, value in ((0, offset_value), (4, record_link), (8, ~record_link)):
            arena_after[at + step:at + step + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")

    return {"calls": calls, "written": written, "arena": bytes(arena_after)}


def pattern(size):
    """The junk an object or an untouched record starts with: no word reads clear."""
    return bytearray(((JUNK >> ((index % 4) * 8)) + index) & 0xFF for index in range(size))


def check(machine, rig, case, claim):
    """Runs one case and diffs the object, the calls and the arena against the model."""
    obj, arena = seed(machine, case)
    case = dict(case, obj=obj, arena=arena,
                arena_before=bytes(machine.read(arena, RECORD * ARENA_RECORDS)))
    rig.arena = arena
    rig.calls.clear()
    machine.call(FUNC, regs={"ecx": obj}, limit=CALL_LIMIT)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"FUN_{FUNC:08x} did not return within the budget")

    want = model(machine, case, claim)
    if machine.mu.reg_read(emu.UC_X86_REG_EAX) != obj:
        raise CaseFailure("the call did not return the object it was handed")
    got_object = bytes(machine.read(obj, OBJECT_SIZE))
    expected = bytearray(pattern(OBJECT_SIZE))
    for offset, value in want["written"].items():
        expected[offset:offset + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")
    if got_object != bytes(expected):
        return f"the object differs: {diff_bytes(got_object, bytes(expected))}"

    if rig.calls != want["calls"]:
        shared = min(len(want["calls"]), len(rig.calls))
        position = next((index for index in range(shared) if _show(want["calls"][index]) != _show(rig.calls[index])),
                        shared)
        found = _show(rig.calls[position]) if position < len(rig.calls) else "no call"
        expected_call = _show(want["calls"][position]) if position < len(want["calls"]) else "none further"
        return (f"call {position} is {found} where the model says {expected_call} "
                f"({len(rig.calls)} calls, {len(want['calls'])} expected)")

    got_arena = bytes(machine.read(arena, RECORD * ARENA_RECORDS))
    if got_arena != want["arena"]:
        return f"the arena differs: {diff_bytes(got_arena, want['arena'])}"
    return None



def _show(call):
    return " ".join(hex(word) if isinstance(word, int) else str(word) for word in call)


def diff_bytes(got, want):
    for index in range(min(len(got), len(want))):
        if got[index] != want[index]:
            return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                    f"want=0x{want[index]:02x}")
    return "the lengths differ"


MUTATIONS = ("the_table_pointer_is_another_address", "the_master_offset_is_four",
             "the_master_link_is_the_header_itself", "the_complement_is_left_plain",
             "the_bucket_offset_is_twelve", "the_mask_is_one_more", "the_last_bucket_is_skipped",
             "the_bucket_stride_is_eight", "the_walk_starts_at_the_second_record",
             "the_drain_of_a_settled_bucket_runs", "the_grow_takes_three_records",
             "the_descriptor_words_are_left_alone")


def make_case(rng):
    records = []
    for _ in range(ARENA_RECORDS):
        state = rng.choice((0, 0, SETTLED, SETTLED, rng.getrandbits(32)))
        records.append((state, rng.getrandbits(32) | 1))
    return {"records": records}


def fixed_cases():
    """Cases whose object or arena make one model defect show."""

    def case(*states):
        records = list(states) + [(0, JUNK)] * (ARENA_RECORDS - len(states))
        return {"records": records}

    settled = (SETTLED, 0x1234_0000)
    plain = (0, 0x5555_0000)
    other = (0xDEAD_BEEF, 0x7654_0000)
    return [
        case(plain, plain, plain, plain),                    # no record settled
        case(settled, plain, plain, plain),                  # the first one settled
        case(settled, plain, settled, plain),                # half of them settled
        case(other, other, other, (0, JUNK)),                # marks a longer walk shows
        case(settled, settled, settled, settled),            # nothing for it to do
        case(),                                              # an arena it clears itself
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261222)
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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} (stpl_list_ctor_a, "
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