# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00660d90 (waypoint_index_to_level) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python waypoint_index_to_level.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00660d90

FUN_00660d90(index, out), stdcall `ret 8`, resolves a waypoint index to the
level carrying it (act1-end.md's "index→level"; the waypoint UI caller
FUN_0049c7f0 passes the per-player byte at 0x7224b5/0x7224ac at 0x49c8f8 and
0x49c92b). The out word takes 0 on entry, before anything else: an index word
at or above 0xff answers not-found with the out word already cleared, so a
dirty destination shows as zero. Otherwise the scan needs the Levels.txt row
count at [0x744304]+0xC5C to read signed above 1 - a table of zero or one row
never matches - and it walks rows 1 up to count-1 through FUN_0061db70's
bounds-checked accessor (names.tsv calls the result "the level's Levels.txt
record"), comparing each row's waypoint-index byte at +0xE4 (act1-end.md:
"Levels.bin +0xe4 = waypoint index, 0xff = none") against the low word of the
stack argument; the upper bits never take part. Row 0 is never examined and
the first match wins: *out takes the row number and the call answers 1, any
other run answers 0.

The oracle plants a data-table block and eight row slots behind guard bands
in allocated memory, points [0x744304] at it per case, fills each row's +0xE4
and +0xE5 bytes with the case's values and seeds the destination dirty. It
compares the answer in EAX, the out dword and the whole world byte for byte -
the function writes nothing but the out word. Fixed cases pin the 0xff early
exit over a would-be match, row 0 and the count slot sitting on matches that
never happen, two matches where the first wins, the upper-word junk, a
one-row table, a negative count and the +0xE5 twin byte. Every mutation must
be caught by a fixed case, so `--count 1` proves the same thing as the
default run.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x660D90
G_DATA_TABLES = 0x00744304     # the act-search oracles' data-tables pointer
ROW_FIELD = 0xC58              # [tables]+0xC58: the row table pointer (datatbls_leveldefs.py)
COUNT_FIELD = 0xC5C            # [tables]+0xC5C: the signed row count
STRIDE = 0x220                 # bytes per Levels.txt record (FUN_0061db70's IMUL)
WP_OFFSET = 0xE4               # the row's waypoint-index byte
ALT_OFFSET = 0xE5              # the byte after it: the wrong-offset twin
TABLE_SIZE = 0xD00             # the planted table block covers both fields
N_ROWS = 8                     # row slots; counts stay below this
GUARD = 64
MASK = 0xFFFFFFFF
LIMIT = 50_000

TABLE_OFF = 0
ROWS_OFF = TABLE_SIZE + GUARD
OUT_OFF = ROWS_OFF + N_ROWS * STRIDE + GUARD
WORLD_SIZE = OUT_OFF + 4 + GUARD

MUTATIONS = (
    "the_out_is_not_zeroed_first",       # a dirty destination survives an early exit
    "the_ff_guard_is_missing",           # index 0xff enters the scan
    "the_first_level_is_examined",       # the scan starts at row 0
    "the_loop_includes_the_count",       # the row at count is examined too
    "the_waypoint_byte_offset_moves",    # +0xe5 is compared instead of +0xE4
    "the_found_index_is_not_stored",     # a match answers 1 but keeps the out word
    "the_index_word_mask_is_dropped",    # the argument's upper bits join the comparison
    "the_search_goes_downward",          # count-1 down to 1: the last match wins
)

Case = namedtuple("Case", "arg count out_initial wp alt")


class Budget(Exception):
    """The guest ran out of instruction budget before its return stub."""


def sentinel(seed, size):
    """Non-zero filler, so a write anywhere in the world shows up."""
    return bytes(((i * 31 + seed) % 251) or 0x5B for i in range(size))


def model(case, mutation):
    """The call's answer (EAX) and out dword under a mutation; None matches all."""
    word = case.arg & 0xFFFF
    compared = case.arg if mutation == "the_index_word_mask_is_dropped" else word
    out = case.out_initial if mutation == "the_out_is_not_zeroed_first" else 0
    scanned = word < 0xFF or mutation == "the_ff_guard_is_missing"
    found = None
    if scanned:
        first = 0 if mutation == "the_first_level_is_examined" else 1
        stop = case.count + 1 if mutation == "the_loop_includes_the_count" else case.count
        rows = range(stop - 1, first - 1, -1) if mutation == "the_search_goes_downward" \
            else range(first, stop)
        for row in rows:
            byte = case.alt[row] if mutation == "the_waypoint_byte_offset_moves" else case.wp[row]
            if byte == compared:
                found = row
                break
    if found is not None:
        if mutation != "the_found_index_is_not_stored":
            out = found
        return 1, out
    return 0, out


def build(arg, count, out_initial, wp_matches=(), alt_value=0x5C, wp_default=0x33):
    """A fixed case: every row takes wp_default except the listed matches."""
    wp = [wp_default] * N_ROWS
    for row, value in wp_matches:
        wp[row] = value
    return Case(arg, count, out_initial, tuple(wp), (alt_value,) * N_ROWS)


def fixed_cases():
    dirty = 0xDEAD_BEEF
    return [
        # index 0xff exits before the scan even though row 2 would match; the
        # entry store clears the dirty destination first
        build(0xFF, 4, dirty, ((2, 0xFF),)),
        # only row 0 carries the index: row 0 is never examined
        build(0x2A, 4, 0, ((0, 0x2A),)),
        # the match sits on the row at count: the scan stops below it
        build(0x7B, 3, 0, ((3, 0x7B),)),
        # two rows carry the index; the first one wins the out word
        build(0x11, 6, 0, ((2, 0x11), (4, 0x11))),
        # upper bits of the stack word take no part: the low 0xc8 matches row 3
        build(0x0100_00C8, 5, 0, ((3, 0xC8),)),
        # a one-row table never scans, match or not
        build(0x99, 1, 0, ((1, 0x99),)),
        # a negative count reads as no rows at all; the destination starts dirty
        build(0x41, -2, 0xBEEF_C0DE),
        # no row carries the index anywhere in the scan
        build(0x6E, 5, 0),
        # only the +0xE5 twin byte equals the index: the real byte never does
        build(0x5C, 4, 0, alt_value=0x5C),
    ]


def random_case(rng):
    """Random shapes: counts from negative to seven, index words around the
    0xff boundary with optional upper-bit junk, per-row bytes at +0xE4 and
    +0xE5 drawn independently so matches and twins mix."""
    count = rng.choice((-2, -1, 0, 1, 2, 3, 4, 5, 6, 7))
    word = rng.randrange(0x200)
    arg = word | (rng.getrandbits(16) << 16 if rng.random() < 0.4 else 0)
    wp = [rng.randrange(0x100) for _ in range(N_ROWS)]
    alt = [rng.randrange(0x100) for _ in range(N_ROWS)]
    for row in rng.sample(range(N_ROWS), rng.choice((0, 1, 2, 3))):
        wp[row] = word & 0xFF
    out_initial = rng.choice((0, rng.randrange(1, 0x1_0000_0000)))
    return Case(arg, count, out_initial, tuple(wp), tuple(alt))


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.base = machine.alloc(WORLD_SIZE)
        machine.w32(G_DATA_TABLES, self.base)

    def image(self, case):
        """The world before the call: sentinel everywhere, the planted table's
        row pointer and count, the rows' two bytes and the seeded out word."""
        mem = bytearray(sentinel(17, WORLD_SIZE))

        def put(off, value):
            mem[off:off + 4] = (value & MASK).to_bytes(4, "little")

        put(TABLE_OFF + ROW_FIELD, self.base + ROWS_OFF)
        put(TABLE_OFF + COUNT_FIELD, case.count)
        for row in range(N_ROWS):
            row_off = ROWS_OFF + row * STRIDE
            mem[row_off + WP_OFFSET] = case.wp[row]
            mem[row_off + ALT_OFFSET] = case.alt[row]
        put(OUT_OFF, case.out_initial)
        return bytes(mem)

    def run(self, case):
        """One call against the real code. Returns (post-image, pre-image, EAX)."""
        machine = self.machine
        pre = self.image(case)
        machine.mu.mem_write(self.base, pre)
        try:
            ret = machine.call(ADDR, case.arg, self.base + OUT_OFF, limit=LIMIT)
        except RuntimeError as err:
            raise Budget(str(err)) from None
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise Budget("the call did not stop at the return stub")
        return machine.read(self.base, WORLD_SIZE), pre, ret


def compare(base, number, case, post, pre, ret, mutation):
    """The answer and the world against the model's. Raises on first difference."""
    eax, out = model(case, mutation)
    if ret != eax:
        raise SystemExit(f"case {number}: answer differs at index 0x{case.arg:08x}, "
                         f"count {case.count}: got {ret} want {eax}")
    want = bytearray(pre)
    want[OUT_OFF:OUT_OFF + 4] = (out & MASK).to_bytes(4, "little")
    if post != bytes(want):
        idx = next(k for k in range(len(post)) if post[k] != want[k])
        raise SystemExit(f"case {number}: world differs at offset {idx:#x}: "
                         f"got={post[idx]:#02x} want={want[idx]:#02x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases always run)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(emu.Emu(str(exe)))
    base = rig.base
    fixed = fixed_cases()
    rng = random.Random(args.seed)
    cases = list(fixed) + [random_case(rng) for _ in range(max(args.count - len(fixed), 0))]

    def check(number, case, mutation):
        post, pre, ret = rig.run(case)
        compare(base, number, case, post, pre, ret, mutation)

    try:
        for number, case in enumerate(cases):
            check(number, case, None)
    except SystemExit:
        raise
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (waypoint_index_to_level)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, case, mutation)
                except Budget as err:
                    raise SystemExit(f"FAIL {err}") from None
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()