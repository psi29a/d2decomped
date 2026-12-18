# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0061dbe0 (lvlprest_fill_blanks) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python lvlprest_fill_blanks.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0061dbe0

FUN_0061dbe0 reads the `FillBlanks` byte of a LvlPrest row (drlg.md's "Room
lifecycle and LvlPrest accessors"; its siblings FUN_0061dba0 / FUN_0061dc20
read Animate / KillEdge at +5 / +6). One stack word, stdcall `RET 4`: a signed
id <= 0 or >= the count at [0x744304]+0xc5c leaves AL as 0 with the scaled
id's upper bits untouched; inside the range it returns the byte at
[[0x744304]+0xc58] + id*0x220 + 7 through `MOV AL`, keeping EAX's upper 24
bits of the scaled id. The caller FUN_004654c0 (004655ec) consumes AL only.

The oracle stands up a struct with count 3 and rows of 0x220 bytes filled with
a high-bit pattern (so no real path reads a zero byte except the out-of-range
arm), plus one extra row so an off-by-one mutant has a value to claim there.
Fixed cases walk id 1, the last valid id 2, id == count, -1 and 0; each planted
defect diverges on at least one of them. AL is the observable: drlg.md notes
the caller consumes only it.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x61DBE0
ITEMS_TABLE = 0x744304                     # the global that names the struct
COUNT_FIELD = 0xC5C                        # [items]+0xc5c: the row count
ROW_FIELD = 0xC58                          # [items]+0xc58: the row table pointer
STRIDE = 0x220                             # the LvlPrest row size
FILL_BLANKS = 7                            # the byte at +7 of a row
ROWS = 3
DIVERGED = 0x2A                            # the value a below-table read would claim


class CaseFailure(Exception):
    pass


def build_table(machine):
    """Synthetic struct + patterned rows; returns the row table base."""
    struct = machine.alloc(COUNT_FIELD + 8)
    machine.mu.mem_write(struct, b"\x00" * (COUNT_FIELD + 8))
    table = machine.alloc(STRIDE * (ROWS + 1))   # one extra row for off-by-one mutants
    span = STRIDE * (ROWS + 1)
    pattern = bytes((((p * 7 + 3) & 0x7F) | 0x80) for p in range(span))
    machine.mu.mem_write(table, pattern)
    machine.w32(struct + COUNT_FIELD, ROWS)
    machine.w32(struct + ROW_FIELD, table)
    machine.w32(ITEMS_TABLE, struct)
    return table


def byte_at(pattern, position):
    """The pattern's byte, or DIVERGED past the table for below-zero reads."""
    return pattern[position] if 0 <= position < len(pattern) else DIVERGED


def predict(pattern, id_, mutation):
    """What a model of this entry returns in AL for one id."""
    inside = 0 < id_ < ROWS
    if mutation == "upper_bound_off_by_one":
        inside = 0 <= id_ <= ROWS             # the extra row's byte shows here
    elif mutation == "signed_check_dropped" and id_ <= 0:
        return DIVERGED                       # a negative id claims a below-table read
    elif mutation == "zero_index_reads_row_zero":
        inside = 0 <= id_ < ROWS
    return inside_byte(pattern, id_, mutation) if inside else 0


def inside_byte(pattern, id_, mutation):
    stride = 0x228 if mutation == "stride_is_0x228" else STRIDE
    offset = 6 if mutation == "field_at_offset_six" else FILL_BLANKS
    return byte_at(pattern, id_ * stride + offset)


def check_case(world, ctx, id_, mutation=None):
    machine = world.machine
    got = machine.call(ADDR, id_ & 0xFFFFFFFF) & 0xFF
    want = predict(ctx["pattern"], id_, mutation)
    if got != (want & 0xFF):
        raise CaseFailure(f"{mutation or 'model'}: id {id_}: AL {got:#x}, model says {want & 0xFF:#x}")


class World:
    def __init__(self, machine):
        self.machine = machine


# Fixed scenarios; each bend below must diverge from at least one of them.
FIXED_CASES = [
    1,                       # a middle valid row
    ROWS - 1,                # the last valid id
    ROWS,                    # == count: the real code returns 0 (an off-by-one claims a byte)
    -1,                      # below zero (a dropped signed check claims DIVERGED)
    0,                       # zero: the real code returns 0
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("upper_bound_off_by_one", "id == count reads one row past the table"),
    ("signed_check_dropped", "negative ids reach the table arithmetic"),
    ("stride_is_0x228", "the rows are spaced 0x228 instead of 0x220"),
    ("field_at_offset_six", "the getter reads KillEdge (+6) instead of FillBlanks (+7)"),
    ("zero_index_reads_row_zero", "id 0 passes the range check"),
]


def random_id(rng):
    return rng.choice((-3, -1, 0, 1, 2, ROWS, ROWS + 1, rng.randrange(-4, ROWS + 4)))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rng = random.Random(args.seed)
    ids = list(FIXED_CASES)
    while len(ids) < args.count:
        ids.append(random_id(rng))

    for case_index, id_ in enumerate(ids):
        table = build_table(machine)
        pattern = bytes(machine.read(table, STRIDE * (ROWS + 1)))
        ctx = {"pattern": pattern}
        try:
            check_case(world, ctx, id_)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(ids)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, id_ in enumerate(FIXED_CASES):
            table = build_table(machine)
            ctx = {"pattern": bytes(machine.read(table, STRIDE * (ROWS + 1)))}
            try:
                check_case(world, ctx, id_, mutation=name)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()