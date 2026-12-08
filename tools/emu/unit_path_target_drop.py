# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00573750 (unit_path_target_drop) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_path_target_drop.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00573750

FUN_00573750 is the path-carrying twin of unit_target_clear_if (FUN_00534ab0,
player-frontier.md). Fastcall: ECX a game pointer passed through to the target
getter, EDX a unit, and one dword on the stack. It asks FUN_00553540 for the
unit's current target value; when that equals the stack dword it runs
FUN_00620c10(unit, 0) — clearing the unit's target — then calls FUN_00648b90 on
the pointer at the unit's +0x2c with 0, clearing whatever the path holds. When
they differ nothing runs. The single caller is FUN_0053aaa0 (player-frontier.md),
which walks a client list and reaches this function for entries of kind 1.
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x573750

TARGET_GETTER = 0x553540   # FUN_00553540: the unit's target value (stubbed here)
UNIT_CLEAR = 0x620C10      # FUN_00620c10(unit, 0): clears a unit's target
PATH_FIELD = 0x2C          # the unit pointer the clear runs on lives at +0x2c
PATH_CLEAR = 0x648B90      # FUN_00648b90(path_ptr, 0)


class CaseFailure(Exception):
    pass


def fresh_unit(machine):
    """A fake unit whose +0x2c holds a real path pointer; both dwords poison-
    checked through the recorded calls."""
    base = machine.alloc(64)
    path = machine.alloc(32)
    machine.w32(base + PATH_FIELD, path)
    return base, path


def make_hooks(machine, state):
    """Stub the target getter with a scripted value and record the two clear
    helpers so the dispatch under test is fully observable."""
    log = []

    def record(kind):
        def hook(current):
            log.append((kind, current.arg(0), current.arg(1)))
            return 0
        return hook

    machine.hook(TARGET_GETTER, lambda current: state["target"], 2)
    machine.hook(UNIT_CLEAR, record("unit"), 2)
    machine.hook(PATH_CLEAR, record("path"), 2)
    return log


def predict(unit, path, stack_arg, target):
    """The clear calls the dispatch must make when a3 matches the target."""
    if stack_arg == target:
        return [("unit", unit, 0), ("path", path, 0)]
    return []


# Fixed scenarios: (stack dword a3, stubbed target) covering both sides of the
# comparison and its extremes.
FIXED_CASES = [
    (0x77, 0x77),       # match: unit clear then path clear
    (0x77, 0x78),       # one below: idle
    (0x78, 0x77),       # one above: idle
    (0, 0),             # both zero still matches and clears
    (0xFFFFFFFF, 0xFFFFFFFF),  # the top of the range matches too
]

MUTATIONS = [
    "always_drops",     # prediction ignores the comparison
    "never_drops",      # prediction never clears even on a match
    "path_args_swapped",# the path clear's two arguments exchanged
]


def bend(mutation, expected):
    """Defect applied to a predicted call list; the real code must diverge."""
    if mutation == "always_drops":
        if not expected:
            return [("unit", -1, 0), ("path", -2, 0)]
        return expected
    if mutation == "never_drops":
        return []
    if mutation == "path_args_swapped":
        return [(kind, b, a) if kind == "path" else (kind, a, b) for kind, a, b in expected]
    raise ValueError(mutation)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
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
    state = {"target": 0}
    log = make_hooks(machine, state)

    def run_case(stack_arg, target):
        state["target"] = target
        unit, path = fresh_unit(machine)
        expected = predict(unit, path, stack_arg, target)
        log.clear()
        machine.call(ADDR, stack_arg, ecx=0x12345678, edx=unit, limit=10_000)  # EDX carries the unit
        if list(log) != expected:
            raise CaseFailure(f"a3={stack_arg:#x} target={target:#x}: log {list(log)}, want {expected}")

    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        i = len(cases)
        a3 = (i * 2654435761) % 0x10000
        target = a3 if i % 3 == 0 else (a3 ^ 0x1)   # match or off-by-one
        cases.append((a3 & 0xFFFFFFFF, target))

    for case_index, (stack_arg, target) in enumerate(cases):
        try:
            run_case(stack_arg, target)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for mutation in MUTATIONS:
        caught_at = None
        for case_index, (stack_arg, target) in enumerate(FIXED_CASES):
            state["target"] = target
            unit, path = fresh_unit(machine)
            bent = bend(mutation, predict(unit, path, stack_arg, target))
            log.clear()
            machine.call(ADDR, stack_arg, ecx=0x12345678, edx=unit, limit=10_000)
            if list(log) != bent:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {mutation}: NOT CAUGHT")
            uncaught.append(mutation)
        else:
            print(f"mutant {mutation}: caught by fixed case {caught_at}")
    if uncaught:
        raise SystemExit(f"uncaught mutants: {uncaught}")
    print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()