# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00515710 (sample_key_get) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sample_key_get.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00515710

FUN_00515710 is the key getter of the DirectSound sample layer that
src-frontier.md's table now names: ECX a key struct (`sample_key`,
structs.tsv) whose first word must be nonzero — a null pointer or a zero
first word runs the internal-error path on line 0x2a5 and exits -1.
Otherwise EAX comes back as `[ECX+0x1c]`, the sample's key, which
`sample_slot_lowest` (FUN_004df9e6) requires nonzero for a slot's sound and
the slot pick compares against it.

The oracle fills each block with distinct words: the first word, a word at
+0x4 that this entry does not read, the key at +0x1c and a decoy at +0x18, so
a mutant that checks or returns the wrong offset lands on a value that shows.
Hooks record the diagnostic's text and line and the exit code; the fixed
cases walk a valid lookup, a first-word-zero block whose +0x4 word is nonzero
(the wrong-offset check claims valid there) and a null pointer.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x515710
REPORT = 0x408A60                          # FUN_00408a60, the diagnostic
TEXT = 0x6CC837                            # DAT_006cc837, the empty string
EXIT = 0x681E09                            # FUN_00681e09, exit(-1)
SITE = 0x515727                            # what FUN_00408090 hands back after its call
LINE = 0x2A5                               # the line constant of this entry
KEY_SIZE = 0x30


class CaseFailure(Exception):
    pass


class World:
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


def build_case(machine, word0, key, decoy, null):
    """A key block with distinct words; `null` passes ECX 0 instead."""
    block = machine.alloc(KEY_SIZE)
    machine.w32(block, word0 & 0xFFFFFFFF)          # +0x0: the guarded first word
    machine.w32(block + 0x4, 0xC0FFEE11)            # +0x4: read by nothing here
    machine.w32(block + 0x18, decoy & 0xFFFFFFFF)   # +0x18: decoy for offset mutants
    machine.w32(block + 0x1C, key & 0xFFFFFFFF)     # +0x1c: what the getter returns
    return {"block": block, "null": null}


def observe(world, ctx):
    """The facts the model is scored against: path, EAX, diagnostic and code."""
    world.fatals = []
    world.exited = False
    world.exit_code = None
    eax = world.machine.call(ADDR, ecx=0 if ctx["null"] else ctx["block"], limit=200)
    returned = world.machine.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC
    return {"exited": world.exited, "line": world.fatals[0][2] if world.fatals else None,
            "eax": eax if returned else None, "code": world.exit_code}


def predict(ctx, word0, key, decoy, mutation):
    """What a model of this entry says the observations are; `mutation` bends
    one part of it and must diverge on some fixed case."""
    guarded = 0xC0FFEE11 if mutation == "word_check_uses_offset_0x4" else word0
    if ctx["null"] or (guarded & 0xFFFFFFFF) == 0:
        line = LINE + 1 if mutation == "fatal_line_off_by_one" else LINE
        code = 0 if mutation == "fatal_exit_code_is_zero" else 0xFFFFFFFF
        return {"exited": True, "line": line, "eax": None, "code": code}
    eax = key & 0xFFFFFFFF
    if mutation == "key_at_plus_0x18":
        eax = decoy & 0xFFFFFFFF
    elif mutation == "returns_first_word":
        eax = word0 & 0xFFFFFFFF
    return {"exited": False, "line": None, "eax": eax, "code": None}


def check_case(world, ctx, words, mutation=None):
    want = predict(ctx, *words, mutation)
    got = observe(world, ctx)
    if mutation is None:
        for text, site, _ in world.fatals:
            if text != TEXT or site != SITE:
                raise CaseFailure(f"diagnostic args wrong: text {text:#x}, site {site:#x}")
    diffs = []
    for key_name, want_value in want.items():
        got_value = got[key_name]
        same = (got_value == want_value if key_name in ("exited", "line", "eax", "code")
                else got_value == (want_value & 0xFFFFFFFF))
        if not same:
            diffs.append(f"{key_name}: got {got_value}, model says {want_value}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios: a valid lookup, a zero first word with a nonzero +0x4 (the
# wrong-offset check claims valid there), and the null pointer. Each bend below
# must diverge from at least one of them.
FIXED_CASES = [
    ((0x12345678, 0xFEE1DEAD, 0xBADF00D0), False),   # valid; field mutants show here
    ((0, 0x11112222, 0x99AABBCC), False),           # first word zero: assert 0x2a5; +0x4 nonzero
    ((0, 0, 0), True),                               # null pointer: the same assert
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("word_check_uses_offset_0x4", "the guard tests the word at +0x4"),
    ("key_at_plus_0x18", "the getter returns the dword at +0x18"),
    ("returns_first_word", "the getter returns the first word instead of the key"),
    ("fatal_line_off_by_one", "the assert is recorded on line 0x2a6"),
    ("fatal_exit_code_is_zero", "the exit carries code 0 instead of -1"),
]


def random_case(rng):
    if rng.random() < 0.85:
        return ((rng.randrange(1, 0x7FFFFFFF), rng.getrandbits(32), rng.getrandbits(32)), False)
    return ((rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32)), True)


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

    for case_index, (words, null) in enumerate(cases):
        ctx = build_case(machine, *words[:3], null)
        try:
            check_case(world, ctx, words)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, (words, null) in enumerate(FIXED_CASES):
            ctx = build_case(machine, *words[:3], null)
            try:
                check_case(world, ctx, words, mutation=name)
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