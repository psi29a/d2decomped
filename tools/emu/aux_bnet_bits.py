# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's "Aux Battle.net" cinematic bits and the startup LoD intro.

Run: uv run python aux_bnet_bits.py [--exe /path/to/Game.exe] [--mutation-check]

The registry value "Diablo II\\Aux Battle.net" is "216.148.246.<n>"; n's
bits say which cinematics have been seen. Each function below runs for real
in the emulator (the CRT's sscanf 0x684bd5 and sprintf 0x6823fd included)
and is compared with a small Python model written from the disassembly:

- FUN_0042fa40 (D2 intro seen): with no value, writes n = 0x22 and returns
  0; with one, returns 1 and writes nothing.
- FUN_0042fab0 (LoD intro due at startup): n & 0x10 set and n & 0x80 clear;
  no value, or a value sscanf can't fill (n stays 0x22), gives 0. All 256 n.
- FUN_00482ca0 (cinematic p seen, p in ECX): the level of n (0x01: 7,
  0x80: 6, 0x10: 5, 0x08: 4, 0x40: 3, 0x04: 2, else 1) against p's level
  (table 0x721d98 + p * 12, 5 and 6 both 5); a higher one writes its byte
  (2: 0x26, 3: 0x62, 4: 0x2a, 5: 0xb2, 7: 0x23, else 0x22). No value: no
  write. All p 0..7 times all 256 n.
- Reach: from no value, FUN_0042fa40 then any run of FUN_00482ca0 writes
  (and FUN_004334e0's `n | 0x80` once FUN_0042fab0 says so) never gives an
  n FUN_0042fab0 accepts: game.exe on its own never plays D2X_Intro at
  startup.

HOOKED: the registry read FUN_00414e50 (answers from a script) and write
FUN_00415070 (logs the string). Not covered: FUN_004334e0 itself (its
`| 0x80` is read from the disassembly, 0x4335e9), writers outside game.exe
(an installer, Battle.net), d2d's port (tests/test_cinematics_bits.cpp holds
the same table).

`--mutation-check` plants one deliberate defect at a time in the model and
requires the check to fail on it.
"""
import argparse
import sys

import emu

if not __debug__:
    sys.exit("aux_bnet_bits.py requires assertions; do not use python -O")

CALL_LIMIT = 100000
SEEN_D2_INTRO = 0x42FA40
LOD_INTRO_DUE = 0x42FAB0
SAVE_SEEN = 0x482CA0
REG_READ = 0x414E50
REG_WRITE = 0x415070
LEVEL_TABLE = 0x721D98
PREFIX = "216.148.246."

mutation = None


class Mismatch(Exception):
    """A check disagreed with the model."""


def require(condition, message):
    """Raise Mismatch with message unless condition holds."""
    if not condition:
        raise Mismatch(message)


def broken(name):
    """True while the named model defect is planted."""
    return mutation == name


def model_due(value):
    """FUN_0042fab0 for n (None: no value)."""
    if value is None:
        return 0
    if broken("due_ignores_0x80"):
        return int(bool(value & 0x10))
    return int(bool(value & 0x10) and not value & 0x80)


def model_level(value):
    """FUN_00482ca0's level of the stored n."""
    if value & 0x01:
        return 7
    if value & 0x80:
        return 6
    if value & 0x10:
        return 5
    if value & 0x08:
        return 4
    if value & 0x40:
        return 3
    return 2 if value & 0x04 else 1


LEVEL_BYTE = {2: 0x26, 3: 0x62, 4: 0x2A, 5: 0xB2, 7: 0x23}


def model_save(value, cinematic_level):
    """The n FUN_00482ca0 writes for a stored n and cinematic p's table level, or None."""
    if value is None:
        return None
    target = {2: 2, 3: 3, 4: 4, 5: 5, 6: 5, 7: 7}.get(cinematic_level, 1)
    if broken("save_6_is_6"):
        target = 6 if cinematic_level == 6 else target
    if target <= model_level(value):
        return None
    if broken("save_5_no_0x80") and target == 5:
        return 0x32
    return LEVEL_BYTE.get(target, 0x22)


class Registry:
    """The one registry value the hooks serve, and the writes they log."""

    def __init__(self, engine):
        self.value = None            # None: no value; an int n; or a raw string
        self.writes = []
        engine.hook(REG_READ, self.read, 5)
        engine.hook(REG_WRITE, self.write, 4)

    def read(self, machine):
        if self.value is None:
            return 0
        text = self.value if isinstance(self.value, str) else f"{PREFIX}{self.value}"
        machine.mu.mem_write(machine.arg(3), text.encode() + b"\0")
        return 1

    def write(self, machine):
        self.writes.append(machine.cstr(machine.arg(3)))
        return 1


def new_engine(exe):
    """game.exe with the CRT's heap and per-thread data up, enough for sscanf and sprintf."""
    engine = emu.Emu(exe=exe)
    engine.hook(0x408A60, emu.Emu.fatal, 0)
    engine.hook(0x681B00, lambda machine: (machine.w32(machine.arg(0), 2), 0)[1], 0)
    engine.hook(0x681BAF, lambda machine: (machine.w32(machine.arg(0), 6), 0)[1], 0)
    engine.call(0x68C7D1, 1)     # __heap_init
    engine.call(0x688FBB)        # __mtinit
    return engine


def written(registry):
    """The n of the one logged write, or None; more than one is a mismatch."""
    require(len(registry.writes) <= 1, f"more than one write: {registry.writes}")
    if not registry.writes:
        return None
    text = registry.writes[0]
    require(text.startswith(PREFIX), f"write {text!r} doesn't start {PREFIX}")
    return int(text[len(PREFIX):])


def check_seen_d2_intro(engine, registry):
    """FUN_0042fa40 with no value and with every n."""
    cases = 0
    for value in [None] + list(range(256)):
        registry.value, registry.writes = value, []
        got = engine.call(SEEN_D2_INTRO, limit=CALL_LIMIT)
        want = (0, 0x22) if value is None else (1, None)
        require((got, written(registry)) == want, f"FUN_0042fa40 n={value}: game {(got, written(registry))} model {want}")
        cases += 1
    return cases


def check_due(engine, registry):
    """FUN_0042fab0 over every n, no value and two strings sscanf can't fill."""
    cases = 0
    for value in [None] + list(range(256)) + ["216.148.246", "garbage"]:
        registry.value, registry.writes = value, []
        got = engine.call(LOD_INTRO_DUE, limit=CALL_LIMIT) & 0xFF
        want = model_due(0x22 if isinstance(value, str) else value)
        require(got == want, f"FUN_0042fab0 n={value}: game {got} model {want}")
        require(not registry.writes, f"FUN_0042fab0 wrote {registry.writes}")
        cases += 1
    return cases


def check_save(engine, registry):
    """FUN_00482ca0 for p 0..7 against no value and every n."""
    cases = 0
    for cinematic in range(8):
        level = engine.r32(LEVEL_TABLE + cinematic * 12)
        require(level == cinematic, f"table 0x721d98: p {cinematic} has level {level}")
        for value in [None] + list(range(256)):
            registry.value, registry.writes = value, []
            engine.call(SAVE_SEEN, ecx=cinematic, limit=CALL_LIMIT)
            got, want = written(registry), model_save(value, level)
            require(got == want, f"FUN_00482ca0 p={cinematic} n={value}: game {got} model {want}")
            cases += 1
    return cases


def check_reach():
    """Every n game.exe's own writers reach from no value; FUN_0042fab0 accepts none of them."""
    reached, frontier = set(), [0x22]            # FUN_0042fa40's first write
    while frontier:
        value = frontier.pop()
        if value in reached:
            continue
        reached.add(value)
        for cinematic in range(8):
            after = model_save(value, cinematic)
            if after is not None:
                frontier.append(after)
        if model_due(value):
            frontier.append(value | 0x80)        # FUN_004334e0
    due = sorted(value for value in reached if model_due(value))
    require(not due, f"reachable n with the LoD intro due: {[hex(value) for value in due]}")
    return sorted(reached)


def run(exe):
    engine = new_engine(exe)
    registry = Registry(engine)
    cases = check_seen_d2_intro(engine, registry) + check_due(engine, registry) + check_save(engine, registry)
    reached = check_reach()
    return cases, reached


MUTATIONS = ("due_ignores_0x80", "save_6_is_6", "save_5_no_0x80")


def main():
    global mutation
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    cases, reached = run(args.exe)
    print(f"aux_bnet_bits: {cases} cases match; reachable n {[hex(value) for value in reached]}, none due")
    if args.mutation_check:
        for name in MUTATIONS:
            mutation = name
            try:
                run(args.exe)
            except Mismatch as error:
                print(f"mutation {name}: caught ({error})")
                continue
            finally:
                mutation = None
            sys.exit(f"mutation {name}: not caught")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Mismatch as error:
        sys.exit(f"MISMATCH: {error}")
