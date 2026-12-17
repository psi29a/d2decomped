#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00639f70 (state_second_base_checked) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python state_second_base_checked.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00639f70

FUN_00639f70 is the checked form of FUN_00625be0 (stats.md "The two state
bitmaps"): one stack word, stdcall `RET 4`. A null unit runs the internal
error path on line 0x99 — d2d_assert_caller_address hands its call site back,
the diagnostic gets the empty string at DAT_006cc837 and that site, then
exit(-1). A valid one forwards the unit to FUN_00625be0 and answers with what
comes back: the first bitmap's pointer (stat block +0x58) plus 4 words per
((count at [0x744304]+0xc4 + 31, rounded by the CDQ/AND trick) / 32), or 0
without a stat block (+0x5c) or without its +0x10 flag bit 0x80000000. The
caller at 0x571205 (the stats packet builder) then walks that many dwords from
the answer.

The oracle runs the real FUN_00625be0 underneath: it stands up the data-tables
struct with a chosen count, a fake unit whose +0x5c names a stat block carrying
the flag or not, and a base pointer into an allocated patterned block. Fixed
cases walk a valid count of 1 (one extra word), a valid count of 67, the null
unit, a stat block with the flag clear, and count -1 (the signed rounding reads
the same zero words as 0). Each planted defect diverges on at least one of
them; EAX is the observable, ESP must return to where the call began and both
blocks stay byte for byte as they were.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x639F70
REPORT = 0x408A60                          # FUN_00408a60, the diagnostic
EXIT = 0x681E09                            # FUN_00681e09, exit(-1)
TEXT = 0x6CC837                            # DAT_006cc837, the empty string
SITE = 0x639F84                            # what d2d_assert_caller_address hands back after this call
LINE = 0x99                                # the line constant of this entry
SIBLING_LINE = 0xA3C                       # the pet getter's line, a mutant reads it
ITEMS_TABLE = 0x744304                     # the data tables global
COUNT_FIELD = 0xC4                         # [tables]+0xc4: the state count
UNIT_SIZE = 0xB0
STAT_SIZE = 0x60
BASE_SIZE = 0x100
FLAG = 0x80000000                          # the stat block's +0x10 second-bitmap flag


class CaseFailure(Exception):
    pass


class World:
    """One machine plus what the hooks saw; state cleared per run."""

    def __init__(self, machine):
        self.machine = machine
        self.fatals = []                   # (text, site, line) of each diagnostic
        self.exited = False
        self.exit_code = None              # the code word FUN_00681e09 was called with
        machine.hook(REPORT, self._report, 0)
        machine.hook(EXIT, self._exit, 0)

    def _report(self, e):
        self.fatals.append((e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def _exit(self, e):
        self.exit_code = e.arg(0)
        self.exited = True
        e.mu.emu_stop()
        return 0


def pattern(size, seed):
    """A block with no zero byte, so any write shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def build_case(machine, ctx_spec, seed):
    """Fresh blocks per the spec; returns the context a model predicts from.

    ctx_spec: {"unit": bool, "stat": bool (a stat block exists), "flag": bool}
    plus the state count drawn by the caller.
    """
    tables = machine.alloc(COUNT_FIELD + 8)
    machine.mu.mem_write(tables, b"\x00" * (COUNT_FIELD + 8))
    machine.w32(ITEMS_TABLE, tables)
    unit = stat = base = None
    if ctx_spec["unit"]:
        unit = machine.alloc(UNIT_SIZE)
        machine.mu.mem_write(unit, pattern(UNIT_SIZE, seed))
        if ctx_spec["stat"]:
            stat = machine.alloc(STAT_SIZE)
            machine.mu.mem_write(stat, b"\x00" * STAT_SIZE)
            machine.w32(stat + 0x10, FLAG if ctx_spec["flag"] else 0)
            base = machine.alloc(BASE_SIZE)
            machine.mu.mem_write(base, pattern(BASE_SIZE, seed + 1))
            machine.w32(stat + 0x58, base)      # the first bitmap's pointer
        machine.w32(unit + 0x5c, stat or 0)     # 0 when there is no stat block: a real null
    return {"tables": tables, "unit": unit, "stat": stat, "base": base,
            "spec": ctx_spec}


def entry_stack():
    """The ESP machine.call starts this entry at."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


def offset_words(count):
    """The real rounding: (count + 31 + ((count + 31) >> 31 & 31)) >> 5, as CDQ/AND do."""
    shifted = count + 31
    return (shifted + ((shifted >> 31) & 0x1F)) >> 5


def observe(world, ctx, count):
    """The facts the model is scored against: EAX or the fatal path's line and
    exit code, ESP after a return, and both allocated blocks' first words."""
    world.fatals = []
    world.exited = False
    world.exit_code = None
    machine = world.machine
    machine.w32(ctx["tables"] + COUNT_FIELD, count)
    eax = machine.call(ADDR, ctx["unit"] if ctx_spec_unit(ctx) else 0, limit=200)
    returned = machine.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC
    first = {}
    for role in ("unit", "stat", "base"):
        block = ctx[role]
        if block is not None:
            first[role] = machine.r32(block)
    return {"eax": eax if returned else None,
            "line": world.fatals[0][2] if world.fatals else None,
            "code": world.exit_code,
            "first": first,
            "esp": machine.mu.reg_read(UC_X86_REG_ESP) if returned else None}


def ctx_spec_unit(ctx):
    return ctx["spec"]["unit"]


def predict(ctx, count, mutation):
    """What a model of this entry says the observations are; `mutation` bends
    one part of it and must diverge on some fixed case."""
    spec = ctx["spec"]
    if not spec["unit"]:
        line = SIBLING_LINE if mutation == "line_is_sibling" else LINE
        code = 0 if mutation == "null_unit_not_fatal" else 0xFFFFFFFF
        eax = None if mutation != "null_unit_not_fatal" else 0
        return {"eax": eax, "line": line, "code": code & 0xFFFFFFFF, "first": {}, "esp": None}
    if not spec["stat"] or not spec["flag"]:
        ignored = mutation == "status_flag_ignored" and not spec["flag"]
        return {"eax": ctx["base"] if (ignored and spec["stat"]) else 0,
                "line": None, "code": None,
                "first": {role: machine_first(ctx, role) for role in ("unit", "stat", "base")
                          if ctx[role] is not None},
                "esp": entry_stack()}
    words = offset_words(count)
    if mutation == "offset_dropped":
        words = 0
    elif mutation == "dword_count_off_by_one":
        words = offset_words(count - 1)
    return {"eax": (ctx["base"] + 4 * words) & 0xFFFFFFFF, "line": None, "code": None,
            "first": {role: machine_first(ctx, role) for role in ("unit", "stat", "base")
                      if ctx[role] is not None},
            "esp": entry_stack()}


def machine_first(ctx, role):
    """The first dword of a block as built; the oracle re-reads it after the
    call and the model must agree it did not change."""
    return ctx["first_words"][role]


def build_first_words(machine, ctx, seed):
    """Record each block's first dword at build time, before any call."""
    words = {}
    for role in ("unit", "stat", "base"):
        block = ctx[role]
        if block is not None:
            words[role] = machine.r32(block)
    return words


# Fixed scenarios; each bend must diverge from the real code on at least one.
def fixed_cases():
    return [
        (1, {"unit": True, "stat": True, "flag": True}),     # valid: one extra word
        (67, {"unit": True, "stat": True, "flag": True}),    # valid: three extra words
        (0, {"unit": False, "stat": False, "flag": False}),  # null unit: line 0x99, exit(-1)
        (3, {"unit": True, "stat": True, "flag": False}),    # stat block without the flag: 0
        (-1, {"unit": True, "stat": True, "flag": True}),    # signed rounding reads word 0
    ]


# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("line_is_sibling", "the null-unit assert is line 0xa3c"),
    ("null_unit_not_fatal", "a null unit answers 0 instead of exiting"),
    ("offset_dropped", "the base comes back without the extra words"),
    ("status_flag_ignored", "the +0x10 flag is not checked"),
    ("dword_count_off_by_one", "the word count uses count - 1"),
]


def random_case(rng):
    spec = {"unit": rng.random() >= 0.2,
            "stat": True, "flag": True}
    if not spec["unit"]:
        spec["stat"] = spec["flag"] = False
    elif rng.random() >= 0.7:
        spec["flag"] = False
    elif rng.random() >= 0.8:
        spec["stat"] = False
    count = rng.choice((-1, 0, 1, 2, 3, 31, 32, 33, 64, 67, rng.randrange(-2, 70)))
    return count, spec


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
    cases = list(fixed_cases())
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, (count, spec) in enumerate(cases):
        ctx = build_case(machine, spec, 0x1000 * (case_index + 1))
        ctx["first_words"] = build_first_words(machine, ctx, 0)
        try:
            check_case(world, ctx, count)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, (count, spec) in enumerate(fixed_cases()):
            ctx = build_case(machine, spec, 0x1000 * (case_index + 1))
            if ctx["stat"] is not None:
                ctx["spec_flag_word"] = machine.r32(ctx["stat"])
            ctx["first_words"] = build_first_words(machine, ctx, 0)
            try:
                check_case(world, ctx, count, mutation=name)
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


def check_case(world, ctx, count, mutation=None):
    want = predict(ctx, count, mutation)
    got = observe(world, ctx, count)
    if mutation is None:
        for text, site, _ in world.fatals:
            if text != TEXT or site != SITE:
                raise CaseFailure(f"diagnostic args wrong: text {text:#x}, site {site:#x}")
    diffs = []
    for key in ("eax", "line", "code"):
        got_value, want_value = got[key], want[key]
        same = (got_value == want_value if want_value is None or key == "eax"
                else got_value == (want_value & 0xFFFFFFFF))
        if not same:
            diffs.append(f"{key}: got {got_value}, model says {want_value}")
    for role, value in want["first"].items():
        if got["first"].get(role) != (value & 0xFFFFFFFF):
            diffs.append(f"{role} first word changed")
    if want["esp"] is not None and got["esp"] != (want["esp"] & 0xFFFFFFFF):
        diffs.append(f"esp: got {got['esp']}, model says {want['esp']}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


if __name__ == "__main__":
    main()