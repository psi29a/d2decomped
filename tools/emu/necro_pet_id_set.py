# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00554040 (necro_pet_id_set) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python necro_pet_id_set.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00554040

FUN_00554040 is the setter of the pair collision.md documents as the
necromancer-pet id accessor (batch 29): a null unit runs the internal-error
path on line 0xa32 and exits -1; otherwise EDX lands at `[unit+0x14]+0x40`
(the pet id inside the monster data) and EAX comes back pointing at that same
block, since the entry loads `[ECX+0x14]` and stores through it. The sibling
getter `FUN_00554070` (line 0xa3c) returns what this writes; pet-ai.md leaves
both "not traced here", which this oracle does for the setter.

The oracle builds a fake unit whose +0x14 points at one data block and whose
+0x18 points at a second, so a mutant that takes the pointer from the wrong
offset lands somewhere else and shows. Hooks record the diagnostic's text,
call site and line, and stop the run at the exit; the fatal case checks the
line 0xa32, the empty-string text and its call site. Fixed cases walk a valid
store of 0x12345678, the -1 the set sites pass (they `OR EDX,0xFFFFFFFF`
first) and the null unit; random cases draw values over the full dword range.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x554040
REPORT = 0x408A60                          # FUN_00408a60, the diagnostic
TEXT = 0x6CC837                            # DAT_006cc837, the empty string
EXIT = 0x681E09                            # FUN_00681e09, exit(-1)
SITE = 0x55404E                            # what FUN_00408090 hands back after this call
LINE = 0xA32                               # the line constant of this entry
UNIT_SIZE = 0xB0
DATA_SIZE = 0x90
FIELD = 0x40                               # where EDX lands inside the data block
NEXT_FIELD = 0x44                          # the dword after it, checked untouched
SENTINEL = 0xCAFEF00D                      # what +0x40 holds before each call
NEXT_SENTINEL = 0xFACEFEED                 # what +0x44 holds before each call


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
    """A block with no zero byte, so a stored sentinel or write shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def build_case(machine, unit_null, seed):
    """Fresh unit / data / alt blocks; the context a model predicts from."""
    unit = machine.alloc(UNIT_SIZE)
    data = machine.alloc(DATA_SIZE)
    alt = machine.alloc(DATA_SIZE)
    machine.mu.mem_write(unit, pattern(UNIT_SIZE, seed))
    machine.mu.mem_write(data, pattern(DATA_SIZE, seed + 1))
    machine.mu.mem_write(alt, pattern(DATA_SIZE, seed + 2))
    machine.w32(unit + 0x14, data)         # the pointer this entry reads
    machine.w32(unit + 0x18, alt)          # a decoy for mutants that read here
    for block in (unit, data, alt):
        machine.w32(block + FIELD, SENTINEL)
        machine.w32(block + NEXT_FIELD, NEXT_SENTINEL)
    return {"unit": unit, "data": data, "alt": alt, "null": unit_null}


def observe(world, ctx, value):
    """The facts the model is scored against: path, EAX, the two dwords around
    +0x40 of the block unit+0x14 names, and the exit code on the fatal path."""
    world.fatals = []
    world.exited = False
    world.exit_code = None
    eax = world.machine.call(ADDR, ecx=ctx["unit"] if not ctx["null"] else 0,
                             edx=value & 0xFFFFFFFF, limit=200)
    returned = world.machine.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC
    return {"exited": world.exited, "line": world.fatals[0][2] if world.fatals else None,
            "eax": eax if returned else None, "code": world.exit_code,
            "v40": world.machine.r32(ctx["data"] + FIELD),
            "v44": world.machine.r32(ctx["data"] + NEXT_FIELD)}


def predict(ctx, value, mutation):
    """What a model of this entry says the observations are; `mutation` bends
    one part of it and must diverge on some fixed case."""
    stored = ((value & 0xFFFF) if mutation == "value_truncated_to_word" else value & 0xFFFFFFFF) \
        if value is not None else 0
    if ctx["null"]:
        line = 0xA3C if mutation == "fatal_line_is_sibling" else LINE
        return {"exited": True, "line": line, "eax": None, "code": 0xFFFFFFFF,
                "v40": SENTINEL, "v44": NEXT_SENTINEL}
    v40, v44 = stored, NEXT_SENTINEL
    if mutation == "store_at_plus_0x44":
        v40, v44 = NEXT_SENTINEL, stored
    eax = ctx["data"]
    if mutation == "returns_unit_pointer":
        eax = ctx["unit"]
    elif mutation == "pointer_from_unit_plus_0x18":
        eax = ctx["alt"]                   # the store would move with it; the decoy shows
        v40, v44 = SENTINEL, NEXT_SENTINEL
    return {"exited": False, "line": None, "eax": eax, "code": None,
            "v40": v40, "v44": v44}


def check_case(world, ctx, value, mutation=None):
    want = predict(ctx, value, mutation)
    got = observe(world, ctx, value)
    if mutation is None:
        for text, site, _ in world.fatals:
            if text != TEXT or site != SITE:
                raise CaseFailure(f"diagnostic args wrong: text {text:#x}, site {site:#x}")
    diffs = []
    for key, want_value in want.items():
        got_value = got[key]
        same = (got_value == want_value if key in ("exited", "line", "eax", "code")
                else got_value == (want_value & 0xFFFFFFFF))
        if not same:
            diffs.append(f"{key}: got {got_value}, model says {want_value}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios: a valid store, the -1 value the set sites pass, and the
# null unit. Each bend below must diverge from at least one of them.
FIXED_CASES = [
    (False, 0x12345678),   # valid; the truncation bend shows here
    (False, 0xFFFFFFFF),   # the value callers OR in before the call
    (True, 0),             # null unit: line 0xa32, exit(-1); EDX unused on this path
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("store_at_plus_0x44", "the store misses +0x40 and lands at +0x44"),
    ("value_truncated_to_word", "only the low 16 bits of EDX are stored"),
    ("pointer_from_unit_plus_0x18", "the data pointer comes from unit+0x18"),
    ("returns_unit_pointer", "EAX ends up as the unit, not the data block"),
    ("fatal_line_is_sibling", "the null-unit assert is the getter's line 0xa3c"),
]


def random_case(rng):
    return rng.random() >= 0.15, rng.getrandbits(32)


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

    for case_index, (unit_null, value) in enumerate(cases):
        ctx = build_case(machine, unit_null, 0x1000 * (case_index + 1))
        try:
            check_case(world, ctx, value)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, (unit_null, value) in enumerate(FIXED_CASES):
            ctx = build_case(machine, unit_null, 0x1000 * (case_index + 1))
            try:
                check_case(world, ctx, value, mutation=name)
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