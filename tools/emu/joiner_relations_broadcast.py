#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0055b620 (joiner_relations_broadcast) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python joiner_relations_broadcast.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0055b620

FUN_0055b620 is the entry collision.md batch 29 documents as "adding a
joiner to each player's list": ECX carries the game (the game is forwarded untested), EDX
the new player. A null unit runs the internal error path on line 0x14f — the
diagnostic gets the empty string at DAT_006cc837 and the call site, then
exit(-1). Otherwise it pushes the unit and calls the player-hash iterator
FUN_005538d0(game, descriptor 0x55b540 = player_relations_join_sync, unit),
whose own return value the wrapper leaves in EAX. The sole caller is the join
flush at 0x52d5e1 (net-join.md "load complete").

The oracle hooks the iterator (records its three words and answers with a
per-case sentinel) plus the diagnostic and exit entries, and checks what the
wrapper forwards: ECX passes the game through untouched, EDX is exactly the
descriptor 0x55b540, the stack word is the unit, EAX ends as the iterator's
answer, incoming ESI survives, ESP returns to where the call began and both
blocks stay byte for byte as they were. Fixed cases walk a valid broadcast of
a fake game and unit and the null unit; random cases draw the null flag and
the answer over the full dword range, with the game and unit blocks fresh per
case.

Mutants: the fatal line becomes 0xa3c (the pet getter's), the descriptor is
the sibling 0x55b650, the unit word is forwarded as -1, ECX is zeroed on the
forward, and the iterator's answer is swallowed to 0.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x55B620
ITERATOR = 0x5538D0                         # FUN_005538d0(game, descriptor, block), ret 4
DESCRIPTOR = 0x55B540                       # player_relations_join_sync, the descriptor word
SIBLING = 0x55B650                          # the next entry in the batch, a mutant's descriptor
REPORT = 0x408A60                           # FUN_00408a60, the diagnostic
EXIT = 0x681E09                             # FUN_00681e09, exit(-1)
TEXT = 0x6CC837                             # DAT_006cc837, the empty string
SITE = 0x55B62E                              # what d2d_assert_caller_address hands back after this call
LINE = 0x14F                                # the line constant of this entry
PET_LINE = 0xA3C                            # the pet getter's line, a mutant reads it
UNIT_SIZE = 0xB0
ESI_IN = 0x1357CEFF                         # an incoming ESI that must survive


class CaseFailure(Exception):
    pass


class World:
    """One machine plus what the hooks saw; state cleared per run."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []                     # (ecx, edx, stack word) of each iterator call
        self.answer = 0                      # what the hooked iterator returns this case
        self.fatals = []                    # (text, site, line) of each diagnostic
        self.exited = False
        self.exit_code = None               # the code word FUN_00681e09 was called with
        machine.hook(ITERATOR, self._iterator, 1)
        machine.hook(REPORT, self._report, 0)
        machine.hook(EXIT, self._exit, 0)

    def _iterator(self, e):
        self.calls.append((e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return self.answer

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


def build_case(machine, unit_null, seed):
    """Fresh blocks; the context a model predicts from."""
    unit = machine.alloc(UNIT_SIZE)
    game = machine.alloc(UNIT_SIZE)
    scratch = machine.alloc(UNIT_SIZE)
    for block in (unit, game, scratch):
        machine.mu.mem_write(block, pattern(UNIT_SIZE, seed))
    return {"unit": unit, "game": game, "scratch": scratch, "null": unit_null,
            "first": {unit: bytes(machine.mu.mem_read(unit, UNIT_SIZE)),
                      game: bytes(machine.mu.mem_read(game, UNIT_SIZE))}}


def entry_stack():
    """The ESP machine.call starts this entry at."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


def observe(world, ctx, answer):
    """The facts the model is scored against: what the iterator was handed,
    EAX and ESI and ESP after the return, both blocks' first words, and the
    fatal path's line and exit code."""
    world.calls = []
    world.answer = answer
    world.fatals = []
    world.exited = False
    world.exit_code = None
    eax = world.machine.call(ADDR, ecx=ctx["game"], edx=0 if ctx["null"] else ctx["unit"],
                             regs={"esi": ESI_IN}, limit=200)
    returned = world.machine.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC
    return {
        "calls": tuple(world.calls),
        "eax": eax if returned else None,
        "line": world.fatals[0][2] if world.fatals else None,
        "code": world.exit_code,
        "ublock": bytes(world.machine.mu.mem_read(ctx["unit"], UNIT_SIZE)),
        "gblock": bytes(world.machine.mu.mem_read(ctx["game"], UNIT_SIZE)),
        "esi": world.machine.mu.reg_read(UC_X86_REG_ESI) if returned else ESI_IN,
        "esp": world.machine.mu.reg_read(UC_X86_REG_ESP) if returned else None,
    }


def predict(ctx, answer, mutation):
    """What a model of this entry says the observations are; `mutation` bends
    one part of it and must diverge on some fixed case."""
    untouched = {"ublock": ctx["first"][ctx["unit"]], "gblock": ctx["first"][ctx["game"]]}
    if ctx["null"]:
        line = PET_LINE if mutation == "line_is_pet_getter" else LINE
        code = 0 if mutation == "exit_code_zeroed" else 0xFFFFFFFF
        return {"calls": (), "eax": None, "line": line, "code": code & 0xFFFFFFFF,
                **untouched, "esi": ESI_IN, "esp": None}
    calls = ((ctx["game"], DESCRIPTOR, ctx["unit"]),)
    eax = answer & 0xFFFFFFFF
    if mutation == "descriptor_is_sibling":
        calls = ((ctx["game"], SIBLING, ctx["unit"]),)
    elif mutation == "unit_word_is_minus_one":
        calls = ((ctx["game"], DESCRIPTOR, 0xFFFFFFFF),)
    elif mutation == "ecx_zeroed_on_forward":
        calls = ((0, DESCRIPTOR, ctx["unit"]),)
    elif mutation == "answer_swallowed":
        eax = 0
    return {"calls": calls, "eax": eax, "line": None, "code": None,
            **untouched, "esi": ESI_IN, "esp": entry_stack()}


def check_case(world, ctx, answer, mutation=None):
    want = predict(ctx, answer, mutation)
    got = observe(world, ctx, answer)
    if mutation is None:
        for text, site, _ in world.fatals:
            if text != TEXT or site != SITE:
                raise CaseFailure(f"diagnostic args wrong: text {text:#x}, site {site:#x}")
    diffs = []
    for key, want_value in want.items():
        got_value = got[key]
        same = (got_value == want_value
                if want_value is None or key in ("calls", "ublock", "gblock")
                else got_value == (want_value & 0xFFFFFFFF))
        if not same:
            diffs.append(f"{key}: got {got_value}, model says {want_value}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios; each bend must diverge from the real code on at least one.
FIXED_CASES = [
    (False, 0x1A2B3C4D),   # valid broadcast; each forward bend shows here
    (True, 0x55AA0001),    # null unit: line 0x14f, exit(-1); the line and code bends show here
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("line_is_pet_getter", "the null-unit assert is line 0xa3c"),
    ("descriptor_is_sibling", "the descriptor word is the sibling entry 0x55b650"),
    ("unit_word_is_minus_one", "the stack word is -1 instead of the unit"),
    ("ecx_zeroed_on_forward", "the game in ECX is zeroed on the forward"),
    ("answer_swallowed", "the iterator's answer is swallowed to 0 in EAX"),
]


def random_case(rng):
    return rng.random() >= 0.15, rng.getrandbits(32) or 1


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
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, (unit_null, answer) in enumerate(cases):
        ctx = build_case(machine, unit_null, 0x1000 * (case_index + 1))
        try:
            check_case(world, ctx, answer)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, (unit_null, answer) in enumerate(FIXED_CASES):
            ctx = build_case(machine, unit_null, 0x1000 * (case_index + 1))
            try:
                check_case(world, ctx, answer, mutation=name)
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