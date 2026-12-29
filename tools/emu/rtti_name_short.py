# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0041c1f0 (rtti_name_short) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python rtti_name_short.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041c1f0

`FUN_0041C1F0` (`0x41c1f0..0x41c290`, one stack word and `RET 0x4`; source-frontier.md's
`rtti_name_short` row) turns an MSVC RTTI type name into a display name in a buffer the
caller hands over in ESI, of the size it hands over in EBX. Read from
`Disasm.java 0x41c1f0 0x41c2a0` on 2026-12-23:

    0041c1f8  FUN_00413750 (the stock strlen) on the argument. Below six characters it
              answers 0 without touching the buffer
    0041c206  two gates, each its own line: the first byte must be `.` and the fourth
              must be `U`, so the name has to read `.?U`. Nothing else of `.?A` is
              checked
    0041c21e  `_strpbrk` (0x686990) on the name past those four bytes for `?@`; a name
              without either answers 0 with the buffer untouched, before any copy
    0041c22d  FUN_004135d0 copies the rest into ESI, bounded by EBX: at most bound-1
              characters and then a NUL, and with a bound of 0 it writes nothing at all
    0041c238  the search runs again, this time on that copy. A truncation that cut the
              name before its `?` or `@` answers 0 and leaves the partial copy behind
    0041c244  a NUL goes at that character and the bytes before it are turned into NULs
              while they read `_`, stopping under ESI, so the byte below the buffer can
              be one of them
    0041c25f  three appends through FUN_00413800, each bounded by EBX: `" ("` (0x6cf328),
              the *whole* original argument again, and `")"` (0x6cf324). Then it answers 1

Both helpers were measured on their own over a block reading `Foo\0ar@@...`:
FUN_004135d0 leaves bound-1 characters and a NUL; FUN_00413800 stores a NUL at
bound-1 first (`MOV byte ptr [EBX],0` at 0x413845), which cuts the text already there
when that lands inside it, copies what still fits before that index and ends its result
with a NUL of its own. A bound of 0 writes nothing (the `TEST ESI,ESI` at 0x41382b) and a
bound of 0x7fffffff stores no NUL of its own (`CMP ESI,0x7fffffff` at 0x413834).

Only caller `FUN_0041caf0` at `0x41cc4b` (`XrefsTo`, measured 2026-12-23), which passes
EBX = 0x100 and a stack buffer in ESI. Every call in the body is game.exe's own code, so
this runs the function for real: the observables are the answer and every byte of the
destination block afterwards.

## The oracle

Fixed cases cover a name that works, one cut at a `?` rather than an `@`, trailing
underscores, a name whose short part is all underscores, a five-character name that ends
in a delimiter, one whose first byte or fourth byte disagrees, `.?xU` which the two gates
let through, a name with no delimiter at all, a bound that truncates before the delimiter
(which answers 0 and keeps the partial copy), the same shape with an `@` waiting in the
destination's stale bytes, a zero bound, one whose last byte is an `_`, and a huge one.
Random cases draw those shapes. Twelve model defects are planted and each has to be caught: `the_length_gate_lets_five_through`,
`the_dot_gate_is_dropped`, `the_fourth_byte_gate_looks_at_another_index`,
`the_copy_bound_loses_a_byte`, `the_second_search_reads_the_source_name`,
`the_trim_looks_for_another_byte`, `the_trim_leaves_the_last_underscore`,
`the_first_append_has_no_space`, `the_appended_name_is_the_short_one`,
`the_closing_bracket_is_missing`, `the_zero_bound_still_terminates` and
`the_append_limit_is_the_bound_not_one_less`.

d2d has no counterpart (source-frontier.md); run it with `cd tools/emu &&
./.venv/bin/python rtti_name_short.py --exe /path/to/game.exe`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x41C1F0            # rtti_name_short: one stack word, RET 4
LENGTH_GATE = 6            # below this many characters the answer is 0
DOT = 0x2E                 # the first byte has to be this
FOURTH_LETTER = 0x55       # and the fourth this, so the name reads ".?U"
PREFIX_BYTES = 4           # what the copy starts at
DELIMITERS = b"?@"         # the two characters the search stops at
OPEN_PARENTHESIS = b" ("   # 0x6cf328
CLOSE_BRACKET = b")"       # 0x6cf324
UNDERSCORE = 0x5F          # what gets trimmed off the short part
HUGE_BOUND = 0x7FFF_FFFF   # the bound that stores no NUL of its own
WINDOW = 0x40              # how much of the destination block a case reads back
BLOCK = 0x100              # the destination block, so a large bound stays mapped
FILL = 0xAA                # the byte a case's untouched destination shows
STALE_AT = 0x10            # where a case puts stale text, past any short bound
CALL_LIMIT = 200_000


class CaseFailure(RuntimeError):
    """A run could not produce its answer."""


def _bytes(value):
    return value if isinstance(value, bytes) else bytes(value)


def put(area, at, data):
    """Writes `data` into a fixed-size block at `at`, the way memory takes it."""
    end = min(len(area), at + len(data))
    room = max(0, end - at)
    area[at:end] = data[:room]


def copy_into(area, source, bound):
    """FUN_004135d0 into the block at 0: bound-1 characters of it and then a NUL.

    Measured on 2026-12-23 with `0x4135d0` itself: a source of `Foo@Bar@@P6AXXZ` and a
    bound of 8 leaves `Foo@Bar`, one of 0 leaves the block as it was.
    """
    if bound == 0:
        return area
    keep = min(len(source), bound - 1)
    put(area, 0, source[:keep])
    put(area, keep, b"\0")
    return area


def append_to(area, source, bound, extra_room=0):
    """FUN_00413800 into the block at 0: the source after its current text.

    Measured on 2026-12-23 with `0x413800` itself over a block reading `Foo\\0ar@@...`:
    it stores a NUL at `bound - 1` first, which cuts the text already there when that
    lands inside it, copies what still fits before that index, and ends the result with
    its own NUL. A bound of 0 writes nothing; the huge one stores no NUL of its own.
    """
    if bound == 0:
        return area
    end = area.index(0)
    room = len(source) + 1
    if bound != HUGE_BOUND:
        put(area, bound - 1, b"\0")
        end = min(end, bound - 1)
        room = max(0, bound - 1 - end + extra_room)
    take = source[:room]
    put(area, end, take)
    put(area, end + len(take), b"\0")
    return area


def find_delimiter(text):
    """Where this text first holds a `?` or an `@`, stopping at its NUL, else None."""
    for index, byte in enumerate(text):
        if byte == 0:
            return None
        if byte in DELIMITERS:
            return index
    return None


def walk(name, area, bound, claim=None):
    """The answer and the block afterwards, as this module reads the function.

    `claim` names one planted defect; none asks for the faithful transcription.
    """
    area = bytearray(area)
    gate = 5 if claim == "the_length_gate_lets_five_through" else LENGTH_GATE
    if len(name) < gate:
        return 0, bytes(area)
    dot_ok = claim == "the_dot_gate_is_dropped" or name[0] == DOT
    fourth_at = 2 if claim == "the_fourth_byte_gate_looks_at_another_index" else 3
    if not (dot_ok and name[fourth_at] == FOURTH_LETTER):
        return 0, bytes(area)

    rest = name[PREFIX_BYTES:]
    if find_delimiter(rest) is None:
        return 0, bytes(area)

    copy_into(area, rest, bound + (1 if claim == "the_copy_bound_loses_a_byte" else 0))
    if bound == 0 and claim == "the_zero_bound_still_terminates":
        area[0] = 0
    searched = bytearray(rest) if claim == "the_second_search_reads_the_source_name" else area
    found = find_delimiter(searched)
    if found is None:
        return 0, bytes(area)

    area[found] = 0
    trimmed_at = found - 1
    byte_to_trim = 0x2D if claim == "the_trim_looks_for_another_byte" else UNDERSCORE
    last_underscore = -2 if claim == "the_trim_leaves_the_last_underscore" else -1
    while trimmed_at > last_underscore and area[trimmed_at] == byte_to_trim:
        area[trimmed_at] = 0
        trimmed_at -= 1

    appended = name
    if claim == "the_appended_name_is_the_short_one":
        appended = name[:area.index(0)]
    opener = b"(" if claim == "the_first_append_has_no_space" else OPEN_PARENTHESIS
    room_for_one_more = 1 if claim == "the_append_limit_is_the_bound_not_one_less" else 0

    append_to(area, opener, bound)
    append_to(area, appended, bound)
    if claim != "the_closing_bracket_is_missing":
        append_to(area, CLOSE_BRACKET, bound, room_for_one_more)
    return 1, bytes(area)


def initial_area(case):
    """The destination block a case starts with: its fill byte and the stale text in it.

    The block always ends its stale text with a NUL, so the model can find where any
    helper's text stops even when a bound of 0 leaves the copy out altogether.
    """
    area = bytearray([case["fill"]]) * BLOCK
    stale = _bytes(case.get("stale", b""))
    area[STALE_AT:STALE_AT + len(stale)] = stale
    area[STALE_AT + len(stale)] = 0
    return area


def seed(machine, case):
    """Write the case's name and destination block, and hand back their addresses."""
    name_at = machine.alloc(0x80)
    machine.mu.mem_write(name_at, bytes(_bytes(case["name"]) + b"\0" * (0x80 - len(case["name"]))))
    area = machine.alloc(BLOCK)
    machine.mu.mem_write(area, bytes(initial_area(case)))
    return name_at, area


def check(rig, machine, case, claim):
    """Runs one case and diffs the answer and the whole block against the model."""
    name_at, area = seed(machine, case)
    answered = machine.call(FUNC, name_at, limit=CALL_LIMIT,
                            regs={"esi": area, "ebx": case["bound"]})
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"FUN_{FUNC:08x} did not return within the budget")

    want_answer, want_area = walk(_bytes(case["name"]), initial_area(case), case["bound"], claim)
    got_area = bytes(machine.read(area, BLOCK))
    if answered != want_answer:
        return (f"name={case['name']!r} bound={case['bound']:#x}: the answer is {answered} "
                f"where the model says {want_answer}")
    index = next((position for position in range(BLOCK) if got_area[position] != want_area[position]),
                 None)
    if index is not None:
        return (f"name={case['name']!r} bound={case['bound']:#x}: block byte {index:#x} is "
                f"{got_area[index]:#04x} where the model says {want_area[index]:#04x}")
    return None


MUTATIONS = ("the_length_gate_lets_five_through", "the_dot_gate_is_dropped",
             "the_fourth_byte_gate_looks_at_another_index", "the_copy_bound_loses_a_byte",
             "the_second_search_reads_the_source_name", "the_trim_looks_for_another_byte",
             "the_trim_leaves_the_last_underscore", "the_first_append_has_no_space",
             "the_appended_name_is_the_short_one", "the_closing_bracket_is_missing",
             "the_zero_bound_still_terminates", "the_append_limit_is_the_bound_not_one_less")


def fixed_cases():
    """Cases whose name, stale bytes or bound make one model defect show."""

    def case(**overrides):
        base = {"fill": FILL}
        base.update(overrides)
        return base

    return [
        case(name=b".?AUFoo@Bar@@P6AXXZ", bound=0x40),      # a name that works
        case(name=b".?AUA?B@CDEF", bound=0x40),              # cut at the ? first
        case(name=b".?AUFoo___@Bar", bound=0x40),            # trailing underscores
        case(name=b".?AU___@XY", bound=0x40),                # all of it trimmed away
        case(name=b".?AU?", bound=0x40),                     # five characters, and a delimiter in the fifth
        case(name=b"X?AUFoo@Bar", bound=0x40),               # no leading dot
        case(name=b".?AVFoo@Bar", bound=0x40),               # not the fourth letter
        case(name=b".?xUFoo@Bar", bound=0x40),               # .?xU passes both gates
        case(name=b".?AUFooBarBaz", bound=0x40),             # no delimiter at all
        case(name=b".?AUFooBar@", bound=5),                  # truncated before it
        case(name=b".?AUFooBar@", bound=0, stale=b"@\0"),    # nothing copied, stale text left
        case(name=b".?AUF__@XY", bound=6),                   # an append cut at its end
        case(name=b".?AU___@XY", bound=0x40, fill=UNDERSCORE),  # the walk-back would leave the block
        case(name=b".?AUFoo@Bar@@P6AXXZ", bound=HUGE_BOUND),  # a bound that stores no NUL
    ]


def make_case(rng):
    pool = (b".?AU", b".?AV", b".?xU", b"?AU", b".?A", b".")
    tail_pool = (b"Foo@Bar", b"A?BC", b"___@X", b"@@", b"", b"Name@@VTable$$00", b"a_b_c_?d",
                 b"Q" * 9, b"Z@")
    name = rng.choice(pool) + rng.choice(tail_pool) + rng.choice((b"", b"P6AXXZ", b"@More"))
    bounds = (0, 1, 5, 6, 7, 0x10, 0x40, HUGE_BOUND, rng.randrange(0x40))
    return {"name": name, "bound": rng.choice(bounds),
            "fill": rng.choice((FILL, 0x20, 0x40, UNDERSCORE)),
            "stale": rng.choice((b"", b"@", b"?\0", b"@Z\0"))}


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
    fixed = fixed_cases()
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    def run(claim):
        for index, case in enumerate(cases):
            try:
                difference = check(None, machine, case, claim)
            except CaseFailure as err:
                return f"case {index}: {err}"
            if difference:
                return f"case {index}: {difference}"
        return None

    difference = run(None)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} (rtti_name_short, {len(fixed)} of them fixed)")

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