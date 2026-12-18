#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00554070 (necro_pet_id_get) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python necro_pet_id_get.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00554070

FUN_00554070 is the getter of the pair collision.md documents as the
necromancer-pet id accessor (batch 29): a null unit in ECX runs the internal
error path on line 0xa3c — d2d_assert_caller_address hands its call site back,
the diagnostic gets the empty string at DAT_006cc837 and that site, then
exit(-1) — while a valid one answers with the dword at `[unit+0x14]+0x40`
(the pet id inside the monster data), reading nothing else and writing nothing.
Its setter FUN_00554040 (necro_pet_id_set.py) stores what this returns; the
single caller necro_pet_clear looks the id up before clearing it.

The oracle builds a fake unit whose +0x14 points at one data block and whose
+0x18 points at a second carrying a different word, so a mutant that takes the
pointer from the wrong offset answers with the decoy and shows; the data block
carries a known dword at +0x40 and a sentinel at +0x44 so reading the wrong
field also shows. Hooks record the diagnostic's text, call site and line word
and stop the run at the exit. The getter path checks EAX, the observed words at data+0x40, data+0x44
and alt+0x40 left as they were, that incoming ESI survives and that ESP ends
where the call began; the fatal path checks the line, the exit code and that
nothing was written. Fixed cases walk a valid read of 0x12345678 with a decoy
in the +0x18 block, a null unit, and a case whose id equals its data block's
own address; random cases draw the null flag and values over the full dword
range.

Mutants: the fatal line becomes the setter's 0xa32, +0x44 is read instead of
+0x40, the data block itself comes back in EAX instead of its +0x40 word, the
pointer is taken from unit+0x18, and the exit code is 0.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x554070
REPORT = 0x408A60                          # FUN_00408a60, the diagnostic
EXIT = 0x681E09                            # FUN_00681e09, exit(-1)
TEXT = 0x6CC837                            # DAT_006cc837, the empty string
SITE = 0x55407E                            # what d2d_assert_caller_address hands back after this call
LINE = 0xA3C                               # the line constant of this entry
SETTER_LINE = 0xA32                        # the sibling setter's line, a mutant reads it
UNIT_SIZE = 0xB0
DATA_SIZE = 0x90
FIELD = 0x40                               # where the pet id lives inside the data block
NEXT_FIELD = 0x44                          # the dword after it, not read here
ESI_IN = 0x1357CEFF                        # an incoming ESI that must survive
NEXT_SENTINEL = 0xFACEFEED                 # what +0x44 holds in both blocks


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


def build_case(machine, unit_null, seed, id_value, decoy):
    """Fresh unit / data / alt blocks; the context a model predicts from."""
    unit = machine.alloc(UNIT_SIZE)
    data = machine.alloc(DATA_SIZE)
    alt = machine.alloc(DATA_SIZE)
    machine.mu.mem_write(unit, pattern(UNIT_SIZE, seed))
    machine.mu.mem_write(data, pattern(DATA_SIZE, seed + 1))
    machine.mu.mem_write(alt, pattern(DATA_SIZE, seed + 2))
    machine.w32(unit + 0x14, data)         # the pointer this entry reads
    machine.w32(unit + 0x18, alt)          # a decoy for mutants that read here
    machine.w32(data + FIELD, id_value or 0)   # None stands for "the block itself", set by the caller
    machine.w32(alt + FIELD, decoy)
    for block in (unit, data, alt):
        machine.w32(block + NEXT_FIELD, NEXT_SENTINEL)
    return {"unit": unit, "data": data, "alt": alt, "null": unit_null,
            "id": id_value, "decoy": decoy}


def entry_stack():
    """The ESP machine.call starts this entry at."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


def observe(world, ctx):
    """The facts the model is scored against: path, EAX, both blocks' +0x40 and
    +0x44 words, ESI and ESP after the return, and the exit code on the fatal."""
    world.fatals = []
    world.exited = False
    world.exit_code = None
    eax = world.machine.call(ADDR, ecx=0 if ctx["null"] else ctx["unit"],
                             regs={"esi": ESI_IN}, limit=200)
    returned = world.machine.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC
    return {
        "exited": world.exited,
        "line": world.fatals[0][2] if world.fatals else None,
        "eax": eax if returned else None,
        "code": world.exit_code,
        "d40": world.machine.r32(ctx["data"] + FIELD),
        "d44": world.machine.r32(ctx["data"] + NEXT_FIELD),
        "a40": world.machine.r32(ctx["alt"] + FIELD),
        "esi": world.machine.mu.reg_read(UC_X86_REG_ESI) if returned else ESI_IN,
        "esp": world.machine.mu.reg_read(UC_X86_REG_ESP) if returned else None,
    }


def predict(ctx, mutation):
    """What a model of this entry says the observations are; `mutation` bends
    one part of it and must diverge on some fixed case."""
    untouched = {"d40": ctx["id"], "d44": NEXT_SENTINEL, "a40": ctx["decoy"]}
    if ctx["null"]:
        line = SETTER_LINE if mutation == "fatal_line_is_setter" else LINE
        code = 0 if mutation == "exit_code_zeroed" else 0xFFFFFFFF
        return {"exited": True, "line": line, "eax": None, "code": code & 0xFFFFFFFF,
                **untouched, "esi": ESI_IN, "esp": None}
    if mutation == "reads_plus_0x44":
        eax = NEXT_SENTINEL
    elif mutation == "pointer_from_unit_plus_0x18":
        eax = ctx["decoy"]
    elif mutation == "returns_block_pointer":
        eax = ctx["data"]
    else:
        eax = ctx["id"]
    return {"exited": False, "line": None, "eax": eax & 0xFFFFFFFF, "code": None,
            **untouched, "esi": ESI_IN, "esp": entry_stack()}


def check_case(world, ctx, mutation=None):
    want = predict(ctx, mutation)
    got = observe(world, ctx)
    if mutation is None:
        for text, site, _ in world.fatals:
            if text != TEXT or site != SITE:
                raise CaseFailure(f"diagnostic args wrong: text {text:#x}, site {site:#x}")
    diffs = []
    for key, want_value in want.items():
        got_value = got[key]
        same = (got_value == want_value if want_value is None or key in ("exited", "line")
                else got_value == (want_value & 0xFFFFFFFF))
        if not same:
            diffs.append(f"{key}: got {got_value}, model says {want_value}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


def fixed_setup(ctx):
    """One fixed case whose id equals its data block's address: the block-pointer
    bend then answers with a word that looks plausible and must still diverge."""
    return ctx["data"]


# Fixed scenarios; each bend must diverge from the real code on at least one.
def fixed_cases():
    return [
        (False, 0x12345678, 0x9ABCDEF0),   # valid read; the wrong-field bend shows here
        (True, 0, 0),                      # null unit: line 0xa3c, exit(-1)
        (False, None, 0),                  # id = the data block's own address (set in run)
    ]


# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("fatal_line_is_setter", "the null-unit assert is the setter's line 0xa32"),
    ("reads_plus_0x44", "the id comes from +0x44 instead of +0x40"),
    ("returns_block_pointer", "EAX ends up as the data block, not its +0x40 word"),
    ("pointer_from_unit_plus_0x18", "the data pointer comes from unit+0x18"),
    ("exit_code_zeroed", "the exit code is 0"),
]


def random_case(rng):
    null = rng.random() >= 0.15
    value = rng.getrandbits(32)
    decoy = value if value else 1
    while decoy == value:
        decoy = (decoy + rng.getrandbits(32)) & 0xFFFFFFFF
    return null, value, decoy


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

    for case_index, (unit_null, id_value, decoy) in enumerate(cases):
        ctx = build_case(machine, unit_null, 0x1000 * (case_index + 1), id_value, decoy)
        if not unit_null and id_value is None:
            machine.w32(ctx["data"] + FIELD, fixed_setup(ctx))
            ctx["id"] = ctx["data"]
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
        for case_index, (unit_null, id_value, decoy) in enumerate(fixed_cases()):
            ctx = build_case(machine, unit_null, 0x1000 * (case_index + 1), id_value, decoy)
            if not unit_null and id_value is None:
                machine.w32(ctx["data"] + FIELD, fixed_setup(ctx))
                ctx["id"] = ctx["data"]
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