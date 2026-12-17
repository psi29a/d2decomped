# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0056d4e0 (missile_star_burst) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python missile_star_burst.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0056d4e0

1. FUN_0056d4e0 (0x56d4e0..0x56d5eb) takes the game in ECX, a count in EDX
   and one params block on the stack, and makes a burst of missiles from that
   one block. Both callers are server hit functions: `005ac0a0` (slot 38,
   missiles.md) counts (level - 1) * Param2 + Param1 and falls back to the
   skill's calc4, `005ac480` (slot 45) passes Param1; each zeroes a 0x5c
   block, sets flags 3 and the path callback `0x5ac040`, then pushes it.
2. The count is checked first. `LEA EDX,[EDX-1]` times 0x66666667 keeps the
   high word, `SAR 1` and the sign bit added back give a quotient, and a
   quotient over 7 runs the internal-error path (runtime-support.md): line
   0xf0d to `FUN_00408090`, its answer and DAT_006cc837 to `FUN_00408a60`,
   then `FUN_00681e09(-1)`. The quotient passes up to a count of 40.
3. Then params[7] / params[8] (`+0x1c` / `+0x20`, the target relative to the
   start under flag 2) take (14, -14) and `FUN_0059fa30` makes the first
   missile. Those two words are the last entry of the ring table below, whose
   other seven entries the loop walks.
4. The stack word then becomes a budget: count - 1. Seven arms run while the
   budget is not exactly 0. An arm makes up to four pairs, two missiles at a
   time, while the budget is over 0: (SIGN_X[i] * RING_X[j], SIGN_Y[i] *
   RING_Y[j]) and the same two factors swapped. The four SIGN_X entries are
   (-1, 1, 1, -1) and the four SIGN_Y (-1, -1, 1, 1), so an arm lays eight
   points on a circle of 20 subtiles. A ninth missile per arm follows from
   the two-word table at 0x6e14a8 / 0x6e1488: (20, 0), (-20, 0), (0, 20),
   (0, -20), (14, 14), (-14, 14), (-14, -14).
5. A pair costs 2 of the budget and the ninth costs 1, so the budget decides
   how far the ring gets and the arms run to the end unless the budget lands
   on exactly 0. missiles.md's nova section (FUN_0056d400) is the 64-point
   twin: it walks one table of 64 and calls the same `FUN_0059fa30`.

## The oracle

The params block is ordinary memory the body writes itself, so each case
allocates one, sets flags 3 and a sentinel in the two target words, and reads
the trace back. `FUN_0059fa30` is hooked with the game pointer and the two
target words it was given; the three internal-error callees are hooked the way
`zero_word_internal_error.py` hooks them, and the fatal exit unwinds the run.

Each case checks the ordered missile trace and how the run ended against a
Python model. The fixed cases cover a count of 0 (eight missiles, the ninth
of each arm), 1 (the single first missile), the small counts that stop the
pairs part way through an arm, the counts that fill four arms, 40 (the last
count the guard lets through), 41 (the internal-error exit) and a negative
count of -8 (a normal return with eight missiles). Seventeen planted bugs are checked: the guard dropped
and its threshold one higher, the first missile dropped, its two words
swapped, the ninth missile moved ahead of the pairs, six arms, three
quadrants, a pair costing 1, the ninth costing nothing, the swapped form
dropped, one sign table used for both axes, the sign tables and the ring
tables exchanged, the arms ending on a budget at or below 0 and the game
pointer dropped. Each is caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x56D4E0
NAME = "missile_star_burst"

MISSILE_MAKE = 0x59FA30       # (ECX game, EDX params) -> one missile (missiles.md)
ADDRESS_CALL = 0x408090       # names.tsv assert_caller_address: four bytes, the call site
REPORT = 0x408A60             # the diagnostic, three words
FATAL_EXIT = 0x681E09         # exit(-1)
LINE = 0xF0D                  # the internal-error line this body pushes
FORMAT = 0x6CC837             # DAT_006cc837, the diagnostic's format
SITE = 0x56D50C               # the address FUN_00408090 hands back here

PARAMS_SIZE = 0x5C            # the block the two callers zero
FLAGS = 0x0                   # params[0]: the callers set 3
TARGET_X = 0x1C               # params[7]: the target, relative under flag 2
TARGET_Y = 0x20               # params[8]
FIRST = (14, -14)             # the words written before the loop
ARMS = 7                      # the loop runs while its index is below 0x1c
QUADRANTS = 4                 # the sign table has four entries
MAGIC = 0x66666667            # the count's quotient multiplier
GUARD = 7                     # a quotient over this runs the internal-error path
CALL_LIMIT = 20000
SENTINEL = 0x5A5A5A5A

# The two-word ring the ninth missile of an arm comes from (0x6e14a8 / 0x6e1488).
RING = ((20, 0), (-20, 0), (0, 20), (0, -20), (14, 14), (-14, 14), (-14, -14),
        (14, -14))
# The magnitudes the pairs come from (0x6e14f4 / 0x6e14c8) and their signs
# (0x6e1510 / 0x6e14e4).
SPREAD_X = (18, 20, 17, 20, 15, 19, 18)
SPREAD_Y = (8, 2, 11, 4, 13, 6, 9)
SIGN_X = (-1, 1, 1, -1)
SIGN_Y = (-1, -1, 1, 1)


class CaseFailure(Exception):
    pass


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


def _u32(v):
    return v & 0xFFFFFFFF


def _s32(v):
    return v - 0x100000000 if v >= 0x80000000 else v


def _quotient(count):
    """The body's quotient of count - 1: the high word of the product, halved
    with the sign bit added back."""
    high = ((count - 1) * MAGIC) >> 32
    return (high >> 1) + ((high >> 31) & 1)


class Rig:
    """One emulator for many runs: the hooks are registered once and read the
    per-case state each run sets before calling."""

    def __init__(self, machine):
        self.machine = machine
        self.state = {}
        self.trace = []
        self.ended = "return"

    def install(self):
        m = self.machine
        t = self.trace

        def missile(e):
            params = _u32(e.mu.reg_read(UC_X86_REG_EDX))
            t.append(("missile", _u32(e.mu.reg_read(UC_X86_REG_ECX)),
                      _s32(e.r32(params + TARGET_X)), _s32(e.r32(params + TARGET_Y))))
            return 0

        def address(e):
            t.append(("address", _u32(e.arg(0))))
            return e.r32(e.mu.reg_read(UC_X86_REG_ESP))

        def report(e):
            t.append(("report", _u32(e.arg(0)), _u32(e.arg(1))))
            return 0

        def fatal(e):
            t.append(("exit", _s32(e.arg(0))))
            raise Fatal(_u32(e.arg(0)))

        m.hook(MISSILE_MAKE, missile, 0)
        m.hook(ADDRESS_CALL, address, 0)
        m.hook(REPORT, report, 0)
        m.hook(FATAL_EXIT, fatal, 0)

    def run(self, cfg):
        """Run the entry with the case's game, count and block."""
        del self.trace[:]                  # the hooks hold this list
        self.ended = "return"
        try:
            self.machine.call(FUNC, cfg["params"], ecx=cfg["game"], edx=cfg["count"],
                              limit=CALL_LIMIT)
        except Fatal:
            self.ended = "exit"
        else:
            if self.machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
                raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        return list(self.trace), self.ended


def build(machine, seed, **overrides):
    """A params block and a game pointer; the count comes from the seed."""
    rng = random.Random(seed)
    cfg = dict(count=rng.choice((0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 12, 20, 39, 40, 41, -1, -8)))
    cfg.update(overrides)

    game = _u32(machine.alloc(0x200))
    params = _u32(machine.alloc(PARAMS_SIZE))
    machine.w32(params + FLAGS, 3)
    machine.w32(params + TARGET_X, SENTINEL)
    machine.w32(params + TARGET_Y, SENTINEL)
    cfg["game"] = game
    cfg["params"] = params
    return cfg


def model(cfg, claim=None):
    """The trace and the ending the run should produce, from the disassembly;
    a claim plants one wrong rule the real code has to break."""
    game = 0 if claim == "game_argument_dropped" else cfg["game"]
    count = cfg["count"]

    if claim != "guard_dropped":
        limit = 8 if claim == "guard_threshold_eight" else GUARD
        if _quotient(count) > limit:
            return [("address", LINE), ("report", FORMAT, SITE), ("exit", -1)], "exit"

    trace = []
    if claim != "first_missile_dropped":
        first = (FIRST[1], FIRST[0]) if claim == "first_offset_swapped" else FIRST
        trace.append(("missile", game, first[0], first[1]))

    budget = count - 1
    arms = 6 if claim == "arms_six" else ARMS
    quadrants = 3 if claim == "quadrants_three" else QUADRANTS
    for arm in range(arms):
        if budget == 0 and claim != "outer_exit_nonpositive":
            break
        if budget <= 0 and claim == "outer_exit_nonpositive":
            break

        def ninth(arm=arm):
            if claim == "tail_tables_swapped":
                point = (RING[arm][1], RING[arm][0])
            else:
                point = RING[arm]
            trace.append(("missile", game, point[0], point[1]))

        if claim == "tail_before_inner":
            ninth()

        step = 1 if claim == "inner_step_one" else 2
        quadrant = 0
        while budget > 0 and quadrant < quadrants:
            spread_x, spread_y = SPREAD_X[arm], SPREAD_Y[arm]
            if claim == "ring_tables_swapped":
                spread_x, spread_y = spread_y, spread_x
            sign_x = SIGN_Y[quadrant] if claim == "sign_tables_swapped" else SIGN_X[quadrant]
            sign_y = SIGN_X[quadrant] if claim == "sign_tables_swapped" else SIGN_Y[quadrant]
            if claim == "sign_x_for_both":
                sign_y = sign_x
            if claim == "sign_y_for_both":
                sign_x = sign_y
            trace.append(("missile", game, sign_x * spread_x, sign_y * spread_y))
            if claim != "swap_dropped":
                trace.append(("missile", game, sign_x * spread_y, sign_y * spread_x))
            budget -= step
            quadrant += 1

        if claim != "tail_before_inner":
            ninth()
        if claim != "tail_step_dropped":
            budget -= 1

    return trace, "return"


def verify(machine, rig, cfg, claim=None):
    """Run one case and compare the trace and the ending with the model."""
    got = rig.run(cfg)
    want = model(cfg, claim)
    problems = []
    if got[0] != want[0]:
        problems.append(f"trace {got[0]!r} != {want[0]!r}")
    if got[1] != want[1]:
        problems.append(f"ended {got[1]} != {want[1]}")
    if problems:
        raise CaseFailure(f"{cfg!r}: " + "; ".join(problems))


def write_inc(machine, rig, path, seed):
    """game.exe's own offsets, in the order it makes them, for every count the
    guard lets through (1..40): rows {count, index, x, y} for
    tests/game/test_star_burst.cpp. Each run is checked against the model first."""
    lines = ["// SPDX-License-Identifier: GPL-3.0-or-later",
             "// Generated by tools/emu/missile_star_burst.py --inc: FUN_0056d4e0's",
             "// FUN_0059fa30 calls in game.exe 1.14d, {count, index, x, y}. Do not edit.",
             ""]
    for count in range(1, 41):
        cfg = build(machine, seed + count, count=count)
        verify(machine, rig, cfg)
        trace, ended = rig.run(cfg)
        if ended != "return":
            raise SystemExit(f"count {count} ended {ended}")
        for index, (_kind, _game, x, y) in enumerate(trace):
            lines.append(f"{{ {count}, {index}, {x}, {y} }},")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {path}")


FIXED = (
    ("count_zero", dict(count=0)),
    ("count_one", dict(count=1)),
    ("count_two", dict(count=2)),
    ("count_three", dict(count=3)),
    ("count_four", dict(count=4)),
    ("count_five", dict(count=5)),
    ("count_six", dict(count=6)),
    ("count_seven", dict(count=7)),
    ("count_eight", dict(count=8)),
    ("count_nine", dict(count=9)),
    ("count_twelve", dict(count=12)),
    ("count_twenty", dict(count=20)),
    ("count_thirty_nine", dict(count=39)),
    ("count_forty", dict(count=40)),
    ("count_forty_one", dict(count=41)),
    ("count_negative", dict(count=-8)),
)

CLAIMS = (
    "guard_dropped",
    "guard_threshold_eight",
    "first_missile_dropped",
    "first_offset_swapped",
    "tail_before_inner",
    "arms_six",
    "quadrants_three",
    "inner_step_one",
    "tail_step_dropped",
    "swap_dropped",
    "sign_x_for_both",
    "sign_y_for_both",
    "sign_tables_swapped",
    "ring_tables_swapped",
    "tail_tables_swapped",
    "outer_exit_nonpositive",
    "game_argument_dropped",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--inc", type=Path,
                        help="write game.exe's offsets for counts 1..40 as C++ rows "
                             "(tests/star_burst_cases.inc)")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    made = 0
    for name, overrides in FIXED:
        cfg = build(machine, args.seed + made, **overrides)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(machine, args.seed + made)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.inc:
        write_inc(machine, rig, args.inc, args.seed)

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            for index, (_label, overrides) in enumerate(FIXED):
                cfg = build(machine, args.seed + 900000 + index, **overrides)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 60:
                cfg = build(machine, args.seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()