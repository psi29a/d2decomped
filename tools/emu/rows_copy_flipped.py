# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006c59c0 (rows_copy_flipped) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python rows_copy_flipped.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c59c0

`FUN_006c59c0` (`0x6c59c0..0x6c5a54`, a `RET 0x10`; the gap map lists it as 151
bytes) copies rows of pixels out of a source into a destination, taking its
source rows in reverse so an image stored bottom-up comes out upright. From
`Disasm.java 0x6c59c0..0x6c5a5b` on 2026-12-22:

    006c59d1  six values go through `NEG / SBB`, the nonzero-mask idiom, and are
              ANDed: EAX (a row count), ECX (the destination) and the four stack
              words. Any of them zero goes to FUN_0041c340 with 0x57 — Storm's
              last error for an invalid parameter — and back out; negatives are
              nonzero, so they reach the loop
    006c5a10  the source pointer becomes the stack word p1 plus (count - 1) rows
              of p4, and a second pointer becomes ECX + p2. Those two, not p1
              and p2 as they arrive, are what the loop works with
    006c5a27  each row copies min(p3, source - destination) — that difference is
              signed — bytes from the source into the destination through
              FUN_0041d2a0 (`storm_mem_copy`, names.tsv:178), then steps the
              source down by p4 and the destination up by what it copied, until
              the count runs out or that difference reaches 0

Storm-bmp.md reads this as the BMP row mover — "row width × bits ÷ 8, source
rows padded to 4" at storm-bmp.md:78 — so p3 is a row's bytes and p4 its padded
size, while p2 says how much room the destination has and p1 where its last
source row begins. `XrefsTo 0x6c59c0` lists three call sites, 0x6c60ba in
`FUN_006c5f70` (BMP), 0x6c61a3 in `FUN_006c60f0` and 0x6c62f9 in `FUN_006c61c0`;
the BMP one rounds a row up to 4 at 0x6c6189 before it pushes p4, which is where
that padding comes from.

## The oracle

The copy itself is hooked, and the hook writes those bytes into its own block, so
the claim covers what lands in the destination: the rows in the order they are
taken, how many bytes each gives and the block's contents afterwards. A recorded
length at or past COPY_WRITE_MAX — what a negative difference pushes into
`storm_mem_copy` — is compared as an event only; both sides skip the bytes under
that one condition. The error path is hooked too, and a case with any zero
argument expects that code and no copies.

Eleven fixed cases cover three rows of four bytes in a stride of eight, a
destination that runs short inside its second row, a single row, a negative row
length, a destination region smaller than one row, more rows than the room holds,
a stride narrower than its row and four of the six arguments zero. Random cases
draw counts and lengths around those bounds with both blocks filled from known
patterns. `--mutation-check` plants twelve model defects and requires a run to
catch one: `the_source_starts_at_the_first_row`, `the_source_rows_step_upward`,
`the_padding_is_not_the_source_stride`, `the_destination_does_not_move`,
`the_length_is_the_full_row_always`, `the_clamp_measures_from_the_source`,
`the_clamp_is_unsigned`, `the_count_tests_the_value_before_it_decrements`,
`the_zero_arguments_are_tolerated`, `another_error_code_on_that_path`,
`the_row_length_comes_from_another_argument` and
`the_source_and_destination_swapped`.

d2d has no counterpart of this function: its renderer draws through its own paths
(replaced.tsv, docs/design/rendering.md), so nothing here is ported. Run it with
`cd tools/emu && ./.venv/bin/python rows_copy_flipped.py --exe /path/to/game.exe`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6C59C0            # rows_copy_flipped: EAX a row count, ECX the destination, four stack words, RET 0x10
COPY = 0x41D2A0            # storm_mem_copy(dst, src, size): the per-row copy this function makes
REPORT_ERROR = 0x41C340    # Storm's last error; 0x57 is its invalid-parameter code
ERROR_CODE = 0x57          # and the code one of those paths reports here
BLOCK_SIZE = 0x200         # both blocks: the source and the destination a case works in
DEST_FILL = 0x5A           # what the destination block starts as, so copied bytes stand out
SOURCE_STEP = 7            # each source byte's initial value derives from its offset this way
COPY_WRITE_MAX = 0x40      # at or past this a length is a wrapped one: compared as an event only
LOOP_CAP = 64              # model iterations; game.exe stops on these same conditions
CALL_LIMIT = 200_000


class CaseFailure(RuntimeError):
    """A run could not produce its events."""


def _u32(value):
    return value & 0xFFFFFFFF


def s32(value):
    plain = _u32(value)
    return plain - 0x1_0000_0000 if plain >> 31 else plain


def source_byte(offset):
    """The byte the source block starts with at `offset`."""
    return (offset * SOURCE_STEP + 0x11) & 0xFF


class Rig:
    """Runs FUN_006c59c0 on game.exe, recording and performing each row copy."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []

    def install(self):
        machine = self.machine

        def copy(e):
            destination, source, size = machine.arg(0), machine.arg(1), machine.arg(2)
            self.events.append(("copy", destination, source, size))
            if size < COPY_WRITE_MAX:
                machine.mu.mem_write(destination, bytes(machine.read(source, size)))
            return 0

        def report(e):
            self.events.append(("error", machine.arg(0)))
            return 0

        machine.hook(COPY, copy, 3)
        machine.hook(REPORT_ERROR, report, 1)

    def run(self, case):
        """Fill both blocks, call the function and hand back its events."""
        machine = self.machine
        for offset in range(0, BLOCK_SIZE, 4):
            machine.w32(case["destination"] + offset, DEST_FILL * 0x0101_0101)
        machine.mu.mem_write(case["source"], bytes(source_byte(offset) for offset in range(BLOCK_SIZE)))
        self.events.clear()
        machine.call(FUNC, case["p1"], case["p2"], case["p3"], case["p4"], ecx=case["destination"],
                     limit=CALL_LIMIT, regs={"eax": case["rows"]})
        if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"FUN_{FUNC:08x} did not return within the budget")
        events = list(self.events)
        if len(events) > LOOP_CAP:
            raise CaseFailure(f"{len(events)} copies, where the model walks at most {LOOP_CAP}")
        return events, machine.read(case["destination"], BLOCK_SIZE)


def make_pair(machine):
    """A source block and a destination block."""
    return {"source": _u32(machine.alloc(BLOCK_SIZE)), "destination": _u32(machine.alloc(BLOCK_SIZE))}


def fixed_cases(pair):
    """Cases whose argument choice makes one model defect show."""
    source, destination = pair["source"], pair["destination"]

    def case(rows, p1, p2, p3, p4):
        return {"rows": _u32(rows), "p1": _u32(p1), "p2": _u32(p2), "p3": _u32(p3), "p4": _u32(p4),
                "source": source, "destination": destination}

    return [
        case(3, source, 12, 4, 8),                       # three rows of four bytes out of a stride of eight
        case(2, source, 5, 4, 4),                        # the destination runs short inside its second row
        case(1, source, 4, 4, 8),                        # a single row: its source is p1 itself
        case(2, source, 0x100, -1, 4),                   # a negative row length reaches storm_mem_copy wrapped
        case(3, source, 2, 4, 4),                        # a destination region smaller than one row
        case(5, source, 8, 4, 8),                        # more rows than the room holds: it stops with three left
        case(3, source, 12, 8, 4),                       # a stride narrower than the row it walks past
        case(0, source, 8, 4, 8),                        # a zero count takes the error path
        case(3, 0, 8, 4, 8),                             # and so does a zero p1
        case(3, source, 0, 4, 8),                        # a zero destination room
        case(3, source, 8, 0, 8),                        # a zero row length
    ]


def make_case(pair, rng):
    rows = rng.choice((1, 2, 2, 3, 4))
    per_row = rng.choice((1, 2, 3, 4, 8))
    stride = rng.choice((per_row, per_row + 1, per_row + 4, max(1, per_row - 2)))
    room = rng.choice((rows * per_row, rows * per_row - 1, rows * per_row + 4, per_row))
    return {"rows": _u32(rows), "p1": _u32(pair["source"]), "p2": _u32(room), "p3": _u32(per_row),
            "p4": _u32(stride), "source": pair["source"], "destination": pair["destination"]}


def walk(case, claim=None):
    """What `case` makes game.exe do: one error, or the ordered row copies."""
    rows = s32(case["rows"])
    words = (case["rows"], case["destination"], case["p1"], case["p2"], case["p3"], case["p4"])
    if any(value == 0 for value in words) and claim != "the_zero_arguments_are_tolerated":
        return [("error", 0x13 if claim == "another_error_code_on_that_path" else ERROR_CODE)]

    source = s32(case["p1"])
    stride = s32(case["p4"])
    per_row = s32(case["p3"])
    room = s32(case["p2"])
    if claim == "the_source_starts_at_the_first_row":
        pass
    elif claim == "the_source_rows_step_upward":
        source += 0
    else:
        source += (rows - 1) * stride
    source = _u32(source)

    cursor = case["destination"]
    room_end = _u32(cursor + room) if claim != "the_clamp_measures_from_the_source" else source
    events = []
    count = rows
    while len(events) < LOOP_CAP:
        distance = s32(_u32(room_end - cursor))
        before = count
        count -= 1
        if claim == "the_length_is_the_full_row_always":
            length = per_row
        else:
            shorter = (_u32(per_row) < _u32(distance)) if claim == "the_clamp_is_unsigned" else per_row < distance
            length = per_row if shorter else distance
        if claim == "the_row_length_comes_from_another_argument":
            length = min(length, stride)
        if length == 0:
            break                                       # TEST EDI,EDI / JZ ends the loop where that is 0
        events.append(("copy", cursor, source, _u32(length)))
        if claim != "the_destination_does_not_move":
            cursor = _u32(cursor + _u32(length))
        step = stride
        if claim == "the_source_rows_step_upward":
            step = -step
        elif claim == "the_padding_is_not_the_source_stride":
            step = 1
        source = _u32(source - step)
        if claim == "the_source_and_destination_swapped":
            events[-1] = ("copy", source, cursor + _u32(length), _u32(length))
        if (before if claim == "the_count_tests_the_value_before_it_decrements" else count) == 0:
            break
    return events


def expected_block(case, events):
    """The destination block after those copies, or None where a wrapped length hides it."""
    block = bytearray([DEST_FILL]) * BLOCK_SIZE if False else bytearray([DEST_FILL] * BLOCK_SIZE)
    for _, destination, source, size in events:
        start = _u32(destination - case["destination"])
        if start + size > BLOCK_SIZE:
            return None
        base = _u32(source - case["source"])
        for index in range(size):
            block[start + index] = source_byte(base + index)
    return bytes(block)


def check(rig, case, claim):
    """Runs one case and returns a description of the difference, or None."""
    events, block = rig.run(case)
    want = walk(case, claim)
    if events != want:
        return (f"rows={s32(case['rows'])} p1-p4=({case['p1']:#x},{case['p2']:#x},{case['p3']:#x},"
                f"{case['p4']:#x}): did {events} where the model says {want}")
    if want and all(size < COPY_WRITE_MAX for *_, size in want):
        wanted = expected_block(case, want)
        if block != wanted:
            return (f"rows={s32(case['rows'])}: destination holds {block[:16].hex()} "
                    f"where the model says {wanted[:16].hex()}")
    return None


MUTATIONS = ("the_source_starts_at_the_first_row", "the_source_rows_step_upward",
             "the_padding_is_not_the_source_stride", "the_destination_does_not_move",
             "the_length_is_the_full_row_always", "the_clamp_measures_from_the_source",
             "the_clamp_is_unsigned", "the_count_tests_the_value_before_it_decrements",
             "the_zero_arguments_are_tolerated", "another_error_code_on_that_path",
             "the_row_length_comes_from_another_argument", "the_source_and_destination_swapped")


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
    pair = make_pair(machine)
    fixed = fixed_cases(pair)
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(pair, rng))

    def run(claim):
        for index, case in enumerate(cases):
            try:
                difference = check(rig, case, claim)
            except CaseFailure as err:
                return f"case {index}: {err}"
            if difference:
                return f"case {index}: {difference}"
        return None

    difference = run(None)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} (rows_copy_flipped, {len(fixed)} of them fixed)")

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