# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006647c0 (monster_layer_choice_count) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python monster_layer_choice_count.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006647c0

FUN_006647c0 is the MonStats2 +0x15 accessor monsters.md and pet-ai.md name:
two stack words, RET 8 — a type entry whose first dword must be 1, then a layer
index. With an index below 16 it looks its class up through FUN_00451fe0 (the
MonStats2 row lookup collision.md's caller notes use) and returns the byte at
that row's +0x15 plus the index — one of MonStats2's HDv..S8v list lengths;
any failed gate gives 0. Its callers are the S->C monster-info builder
FUN_0053e2e0 (net-packets.md) and the look roll FUN_005739d0 (monsters.md,
pet-ai.md), both looping over the sixteen layers.

The oracle hooks the lookup with a scripted row pointer — zero to model "no
row" — fills a STUB-region block whose bytes the function reads for real, and
observes the call log plus EAX against a model that indexes the same bytes by
offset, so an offset or field mutant has to diverge on the byte value. Fixed
cases walk a null entry, a wrong tag, an index at the bound, a found row's byte
and a missing row; five planted defects diverge on one of them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6647C0
LOOKUP = 0x451FE0                            # FUN_00451fe0: ECX a class id, EAX the MonStats2 row (or 0)
ENTRY_SIZE = 0x20
ROW_SIZE = 0xC0
TAG_FIELD = 0x0                              # the entry's first dword, compared against TAG
CLASS_FIELD = 0x4                            # the dword handed to the lookup
ALT_CLASS_FIELD = 0x8                        # a second dword, for the wrong-field mutant
TAG = 1                                      # the tag that lets the body run
IDX_BOUND = 16                               # layer indices run 0..15
ROW_BYTE_BASE = 0x15                         # the byte's offset in the row


class CaseFailure(Exception):
    pass


class World:
    def __init__(self, machine):
        self.machine = machine
        self.events = []                    # ("lookup", ecx) per call
        self.row_ptr = 0                    # what the scripted lookup hands back
        machine.hook(LOOKUP, self._lookup, 0)

    def _lookup(self, e):
        self.events.append(("lookup", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return self.row_ptr


def build_ctx(machine, spec, rng):
    """A case: the entry built per spec and, when rowdata is given, a STUB-region
    row block filled with those bytes."""
    entry = machine.alloc(ENTRY_SIZE) if not spec.get("null_entry") else 0
    tag = spec["tag"]
    cls = spec["cls"]
    idx = spec["idx"]
    if entry:
        machine.mu.mem_write(entry, bytes(ENTRY_SIZE))
        machine.w32(entry + TAG_FIELD, tag & 0xFFFFFFFF)
        machine.w32(entry + CLASS_FIELD, cls & 0xFFFFFFFF)
        machine.w32(entry + ALT_CLASS_FIELD, (cls ^ 0x5A5A5A5A) & 0xFFFFFFFF)
    rowdata = spec.get("rowdata")
    row_addr = 0
    if rowdata is not None:
        row_addr = emu.STUB + rng.randrange(0x8000, 0xF000) & ~0xFF
        machine.mu.mem_write(row_addr, bytes(rowdata))
    return {"entry": entry or 0, "tag": tag, "cls": cls & 0xFFFFFFFF,
            "alt": (cls ^ 0x5A5A5A5A) & 0xFFFFFFFF, "idx": idx,
            "rowdata": rowdata, "row_addr": row_addr}


def predict(ctx, mutation):
    """What a model of this entry emits for one case; `mutation` bends the logic
    and must diverge on some fixed case."""
    events = []
    value = 0
    tag_ok = ctx["tag"] == TAG or mutation == "tag_ignored"
    idx_ok = ctx["idx"] < IDX_BOUND or mutation == "drop_upper_bound"
    if ctx["entry"] and tag_ok and idx_ok:
        src = ctx["alt"] if mutation == "class_field_plus_8" else ctx["cls"]
        events.append(("lookup", src))
        if ctx["row_addr"] and mutation != "byte_never_returned":
            base = ROW_BYTE_BASE - 1 if mutation == "row_base_off_by_one" else ROW_BYTE_BASE
            value = ctx["rowdata"][base + ctx["idx"]] & 0xFF
    return events, value


def check_case(world, ctx, mutation=None):
    world.row_ptr = ctx["row_addr"]
    want_events, want_value = predict(ctx, mutation)
    machine = world.machine
    world.events = []
    eax = machine.call(ADDR, ctx["entry"], ctx["idx"], limit=200)
    halted = machine.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC
    got_events = list(world.events)
    diffs = []
    if not halted:
        diffs.append("instruction cap: the run did not return")
    if got_events != want_events or (eax & 0xFF) != want_value:
        diffs.append(f"got events {got_events} and eax {eax:#x}, "
                     f"model says {want_events} and value {want_value:#x}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios, each field explicit so the mutation loop rebuilds them identically;
# each bend below must diverge from at least one of them.
ROW_WITH_BYTE = bytearray(ROW_SIZE)
ROW_WITH_BYTE[0x15 + 5] = 0x2A
FIXED_CASES = [
    {"null_entry": True, "tag": TAG, "cls": 0x11111111, "idx": 5},   # no lookup, 0
    {"tag": 2, "cls": 0x22222222, "idx": 5},                         # a tag that is not 1: no lookup, 0
    {"tag": TAG, "cls": 0x33333333, "idx": IDX_BOUND},               # an index at the bound: no lookup, 0
    {"tag": TAG, "cls": 0x44444444, "idx": 5, "rowdata": bytes(ROW_WITH_BYTE)},   # a found row's byte returns
    {"tag": TAG, "cls": 0x55555555, "idx": 7},                       # the lookup finds no row: no read, 0
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("tag_ignored", "the entry's tag is not compared against 1"),
    ("drop_upper_bound", "an index at or past 16 still reaches the row read"),
    ("class_field_plus_8", "the lookup gets the entry's +0x8 dword instead of its class field"),
    ("row_base_off_by_one", "the byte is read at +0x14+idx instead of +0x15+idx"),
    ("byte_never_returned", "a found row still yields 0"),
]


def random_case(rng):
    spec = {"tag": TAG, "cls": rng.randrange(1, 0x7FFFFFFF),
            "idx": rng.randrange(ROW_SIZE - ROW_BYTE_BASE)}
    if rng.random() < 0.2:
        spec["null_entry"] = True
    elif rng.random() < 0.3:
        spec["tag"] = rng.choice((0, 2, 3))
    if rng.random() < 0.6:
        spec["rowdata"] = bytes(rng.randrange(0x100) for _ in range(ROW_SIZE))
    return spec


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261213)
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
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, spec in enumerate(cases):
        ctx = build_ctx(machine, spec, rng)
        try:
            check_case(world, ctx)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, spec in enumerate(FIXED_CASES):
            ctx = build_ctx(machine, spec, rng)
            try:
                check_case(world, ctx, mutation=name)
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