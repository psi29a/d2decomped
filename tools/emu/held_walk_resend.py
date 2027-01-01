# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00462370 (held_walk_resend) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python held_walk_resend.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00462370

FUN_00462370 takes the click record in ESI and returns with a plain `ret`
(unit-player-trace.md). It reads the unit at record `+4`; a null unit, a unit
whose type word is not 0, or a unit with a confirmed target (`unit_target_checked`,
FUN_004648f0 answering nonzero) sends nothing. Otherwise the unit's mode at `+0x10`
decides: 2 or 6 walk with the action 1, 3 runs with the action 3, and any other
mode sends nothing while EAX keeps the chained subtraction the test left
(`mode - 6`). The walk call is FUN_00461840 with the record's x (`+0xc`) in ECX,
its y (`+0x10`) in EAX and the action as one stack word the callee pops.

Both helpers are hooked here: the target check logs the unit it was given and
answers what the case picks, and the walk logs its three words and answers the
case's walk value, which is what EAX then carries. The comparison covers EAX,
that ordered log and the record after the call.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX,
                               UC_X86_REG_ESP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x462370                # the resend itself
UNIT_TARGET = 0x4648F0         # unit_target_checked: hooked, answers the case
WALK = 0x461840                # the walk sender: hooked, logs its three words
RECORD_SIZE = 0x20
UNIT_SIZE = 0x20
FILL = 0x5A5A
LIMIT = 2000


def wrap32(value):
    return value & 0xFFFFFFFF


class Rig:
    """The two helper hooks and their call log, installed once per emulator."""

    def __init__(self, machine):
        self.log = []
        machine.hook(UNIT_TARGET, self.on_target, 0)
        machine.hook(WALK, self.on_walk, 1)

    def reset(self):
        """Clear the call log before one run."""
        self.log = []

    def on_target(self, e):
        self.log.append(("target", e.mu.reg_read(UC_X86_REG_ECX)))
        return e.current_target

    def on_walk(self, e):
        stack = e.mu.reg_read(UC_X86_REG_ESP) + 4
        self.log.append(("walk", e.mu.reg_read(UC_X86_REG_ECX),
                         e.mu.reg_read(UC_X86_REG_EAX), e.r32(stack)))
        return e.current_walk


def scenario(machine, case):
    """Build the click record and its unit, and park the answers on the emulator."""
    record = machine.alloc(RECORD_SIZE)
    machine.mu.mem_write(record, struct.pack("<H", FILL) * (RECORD_SIZE // 2))
    unit = machine.alloc(UNIT_SIZE) if case["has_unit"] else 0
    if unit:
        view = machine.view("unit", unit)
        view.type = case["type"]
        view.mode = case["mode"]
    machine.w32(record + 4, unit)
    machine.w32(record + 0xc, case["x"])
    machine.w32(record + 0x10, case["y"])
    machine.current_target = case["target"]
    machine.current_walk = case["walk_answer"]
    case["record"] = record
    case["unit"] = unit
    case["image"] = machine.read(record, RECORD_SIZE)


def predict(case):
    """What must happen, from inputs only: (eax, the call log, the record after)."""
    log = []
    if not case["has_unit"] or case["type"] != 0:
        return (0, log, case["image"])
    log.append(("target", case["unit"]))
    if case["target"] != 0:
        return (case["target"], log, case["image"])
    if case["mode"] in (2, 6):
        action = 1
    elif case["mode"] == 3:
        action = 3
    else:
        return (wrap32(case["mode"] - 6), log, case["image"])
    log.append(("walk", case["x"], case["y"], action))
    return (case["walk_answer"], log, case["image"])


def walk_case(case, action):
    """The log of one walk call with the case's own words."""
    return [("target", case["unit"]), ("walk", case["x"], case["y"], action)]


def mutated_predict(name, case):
    """What a bent model would expect; each bend must diverge somewhere."""
    answer, log, image = predict(case)
    if name == "type_test_is_skipped":
        if case["has_unit"] and case["type"] != 0:
            return predict_type_path(case)
    elif name == "target_test_is_inverted":
        if case["has_unit"] and case["type"] == 0:
            if case["target"]:
                return (0, [("target", case["unit"])], image)
            return (case["walk_answer"], walk_case(case, action_for(case["mode"])), image)
    elif name == "mode_two_uses_three":
        if case["mode"] == 2:
            return (case["walk_answer"], walk_case(case, 3), image)
    elif name == "mode_three_uses_one":
        if case["mode"] == 3:
            return (case["walk_answer"], walk_case(case, 1), image)
    elif name == "mode_six_is_dropped":
        if case["mode"] == 6:
            return (wrap32(case["mode"] - 6), [("target", case["unit"])], image)
    elif name == "x_and_y_swapped":
        if case["mode"] in (2, 3, 6):
            log = [("walk", entry[2], entry[1], entry[3]) if entry[0] == "walk" else entry
                   for entry in log]
    elif name == "stack_word_is_zero":
        log = [(entry[0], entry[1], entry[2], 0) if entry[0] == "walk" else entry
               for entry in log]
    elif name == "answer_is_zero":
        if log and log[-1][0] == "walk":
            answer = 0
    return (answer, log, image)


def action_for(mode):
    """The action the real function sends for one mode."""
    return 3 if mode == 3 else 1


def predict_type_path(case):
    """The log when the type word does not stop the resend."""
    log = [("target", case["unit"])]
    if case["target"] != 0:
        return (case["target"], log, case["image"])
    if case["mode"] in (2, 3, 6):
        log.append(("walk", case["x"], case["y"], action_for(case["mode"])))
        return (case["walk_answer"], log, case["image"])
    return (wrap32(case["mode"] - 6), log, case["image"])


MUTATIONS = {
    "type_test_is_skipped": "a unit of another type still resends its walk",
    "target_test_is_inverted": "a confirmed target lets the resend through",
    "mode_two_uses_three": "mode 2 runs instead of walking",
    "mode_three_uses_one": "mode 3 walks instead of running",
    "mode_six_is_dropped": "mode 6 sends nothing",
    "x_and_y_swapped": "the walk call gets the two coordinates the wrong way round",
    "stack_word_is_zero": "the walk call carries 0 as its action",
    "answer_is_zero": "the answer ignores the walk helper's value",
}


def make_case(rng):
    return {"has_unit": rng.choice([True, True, False]),
            "type": rng.choice([0, 0, 1, 2]),
            "target": rng.choice([0, 0, 1, 0x100]),
            "mode": rng.choice([0, 1, 2, 3, 4, 5, 6, 7, 0xFFFFFFFF]),
            "x": rng.choice([0, 12, 0x70]),
            "y": rng.choice([0, 7, 0x30, 12]),
            "walk_answer": rng.choice([0, 1, 2])}


FIXED_CASES = [
    {"has_unit": True, "type": 0, "target": 0, "mode": 2, "x": 12, "y": 7,
     "walk_answer": 1},                        # mode 2 walks
    {"has_unit": True, "type": 0, "target": 0, "mode": 6, "x": 12, "y": 7,
     "walk_answer": 1},                        # mode 6 walks too
    {"has_unit": True, "type": 0, "target": 0, "mode": 3, "x": 12, "y": 7,
     "walk_answer": 1},                        # mode 3 runs
    {"has_unit": True, "type": 0, "target": 0, "mode": 4, "x": 12, "y": 7,
     "walk_answer": 1},                        # another mode sends nothing
    {"has_unit": True, "type": 1, "target": 0, "mode": 2, "x": 12, "y": 7,
     "walk_answer": 1},                        # a unit of another type
    {"has_unit": True, "type": 0, "target": 0x100, "mode": 2, "x": 12, "y": 7,
     "walk_answer": 1},                        # a confirmed target
    {"has_unit": False, "type": 0, "target": 0, "mode": 2, "x": 12, "y": 7,
     "walk_answer": 1},                        # the record carries no unit
    {"has_unit": True, "type": 0, "target": 0, "mode": 2, "x": 12, "y": 12,
     "walk_answer": 0},                        # equal coordinates and a zero answer
]


def compare(case, want, got):
    diffs = []
    eax, log, image = got
    want_eax, want_log, want_image = want
    if eax != want_eax:
        diffs.append(f"EAX is {eax:#010x}, the model says {want_eax:#010x}")
    if log != want_log:
        diffs.append(f"the calls are {log}, the model says {want_log}")
    if image != want_image:
        spot = next(i for i, (a, b) in enumerate(zip(image, want_image)) if a != b)
        diffs.append(f"the record differs at byte {spot:#x}")
    return diffs


def run(machine, case, rig):
    """One call; the observables are EAX, the call log and the record after."""
    value = machine.call(FUNC, regs={"esi": case["record"]}, limit=LIMIT)
    return (wrap32(value), list(rig.log), machine.read(case["record"], RECORD_SIZE))


def check_case(machine, rig, case):
    scenario(machine, case)
    rig.reset()
    want = predict(case)
    diffs = compare(case, want, run(machine, case, rig))
    if diffs:
        raise SystemExit(f"case FAIL type={case['type']} target={case['target']} "
                         f"mode={case['mode']}: {'; '.join(diffs)}")


def mutated_check(machine, rig, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    scenario(machine, case)
    rig.reset()
    bent = mutated_predict(name, case)
    got = run(machine, case, rig)
    if got == bent:
        return None
    return (f"the real run gave eax {got[0]:#010x}, calls {got[1]}, "
            f"the bent model says eax {bent[0]:#010x}, calls {bent[1]}, "
            f"record differs: {got[2] != bent[2]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261215)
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
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, rig, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} held_walk_resend")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, rig, name, case)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()