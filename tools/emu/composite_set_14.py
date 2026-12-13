# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005052b0 (composite_set_14) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python composite_set_14.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005052b0

FUN_005052b0 is one of the D2Comp.cpp composite setters src-frontier.md's
table lists around it (composite_set_frame, composite_set_18, composite_set_0):
two stack words and `RET 0x8` — the first the composite, fatal when null on
line 0xd81 with exit(-1), the second a dword stored at the composite's +0x14.
Callers: FUN_004380f0, FUN_00438560, FUN_00439210, FUN_0043dc50 and
FUN_00447bb0, which comcallback.md reads as writing the chat list's figure
slots 0x3c apart through this setter.

The oracle builds a patterned composite block with sentinels at +0x14 and
+0x18 (the neighbour `composite_set_18` writes, so an offset mutant has a value
to collide with), and hooks the diagnostic and the exit like the fatal-path
oracles do. Fixed cases walk a negative store (the clamp mutant's case), a
positive one and the null composite; each planted defect diverges on at least
one of them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5052B0
REPORT = 0x408A60                          # FUN_00408a60, the diagnostic
TEXT = 0x6CC837                            # DAT_006cc837, the empty string
EXIT = 0x681E09                            # FUN_00681e09, exit(-1)
SITE = 0x5052C4                            # what FUN_00408090 hands back after its call
LINE = 0xD81                               # the line constant of this entry
OBJ_SIZE = 0x40
FIELD = 0x14
NEIGHBOR = 0x18                            # composite_set_18's field, kept as a sentinel
SENTINEL = 0xCAFEF00D
NEXT_SENTINEL = 0xFACEFEED


class CaseFailure(Exception):
    pass


class World:
    def __init__(self, machine):
        self.machine = machine
        self.fatals = []                   # (text, site, line) of each diagnostic
        self.exited = False
        self.exit_code = None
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


def build_obj(machine, seed):
    obj = machine.alloc(OBJ_SIZE)
    machine.mu.mem_write(obj, bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(OBJ_SIZE)))
    machine.w32(obj + FIELD, SENTINEL)
    machine.w32(obj + NEIGHBOR, NEXT_SENTINEL)
    return obj


def predict(obj, value, mutation):
    """What a model of this entry returns for one case; `mutation` bends the
    store or the fatal path and must diverge on some fixed case."""
    if obj == 0:
        line = LINE + 1 if mutation == "fatal_line_off_by_one" else LINE
        code = 0 if mutation == "exit_code_is_zero" else 0xFFFFFFFF
        return {"exited": True, "line": line, "eax": None, "code": code}
    stored = obj & 0xFFFFFFFF if mutation == "stores_first_argument" else value & 0xFFFFFFFF
    if mutation == "negative_values_clamped_to_zero" and value & 0x80000000:
        stored = 0
    v14, v18 = SENTINEL, NEXT_SENTINEL
    if mutation == "store_at_plus_0x18":
        v18 = stored
    else:
        v14 = stored
    return {"exited": False, "line": None, "eax": obj & 0xFFFFFFFF, "code": None,
            "v14": v14, "v18": v18}


def check_case(world, ctx, mutation=None):
    want = predict(ctx["obj"], ctx["value"], mutation)
    machine = world.machine
    world.fatals = []
    world.exited = False
    world.exit_code = None
    eax = machine.call(ADDR, ctx["obj"], ctx["value"] & 0xFFFFFFFF, limit=200)
    returned = machine.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC
    got = {"exited": world.exited, "line": world.fatals[0][2] if world.fatals else None,
           "eax": eax if returned else None, "code": world.exit_code}
    if ctx["obj"]:
        got["v14"] = machine.r32(ctx["obj"] + FIELD)
        got["v18"] = machine.r32(ctx["obj"] + NEIGHBOR)
    diffs = []
    for key, want_value in want.items():
        got_value = got[key]
        same = (got_value == want_value if key in ("exited", "line", "eax", "code")
                else got_value == (want_value & 0xFFFFFFFF))
        if not same:
            diffs.append(f"{key}: got {got_value}, model says {want_value}")
    if mutation is None:
        for text, site, _ in world.fatals:
            if text != TEXT or site != SITE:
                diffs.append(f"diagnostic args wrong: text {text:#x}, site {site:#x}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios; each bend below must diverge from at least one of them.
FIXED_CASES = [
    ("obj", 0x12345678),      # a valid positive store
    ("obj", 0xFFFFFFFD),      # -3 as a dword, stored as-is by the real code
    (None, 0xFFFFFFFF),       # null composite: assert 0xd81, exit(-1); EDX unused
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("store_at_plus_0x18", "the store lands at +0x18 instead of +0x14"),
    ("negative_values_clamped_to_zero", "a negative value is stored as 0"),
    ("stores_first_argument", "the composite pointer is stored instead of the value"),
    ("fatal_line_off_by_one", "the null assert is recorded on line 0xd82"),
    ("exit_code_is_zero", "the fatal exit carries code 0 instead of -1"),
]


def random_case(rng):
    if rng.random() < 0.15:
        return None, rng.getrandbits(32)
    return "obj", rng.getrandbits(32)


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
        marker, value = random_case(rng)
        cases.append(("obj" if marker == "obj" else None, value))

    for case_index, (marker, value) in enumerate(cases):
        obj = build_obj(machine, 0x1000 * (case_index + 1)) if marker else 0
        ctx = {"obj": obj, "value": value}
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
        for case_index, (marker, value) in enumerate(FIXED_CASES):
            obj = build_obj(machine, 0x1000 * (case_index + 1)) if marker else 0
            ctx = {"obj": obj, "value": value}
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