# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004ca320 (snd_unit_type, GetSndUnitType) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python snd_unit_type.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004ca320

The twin of FUN_004ca380 (snd_unit_mode): the unit arrives in ESI, plain
`ret`, but the answer is the type — `eUnitType` after the States.txt transform.
The stock body: type = unit ? [unit] : 6, class id = unit ? [unit+4] else -1;
the mode helper FUN_00621190 runs for real (it only reads scripted fields); a
type of 0 (player) then calls FUN_00645270 with pointers to its own locals, the
string ".\\UNIT\\UnitSnd.cpp" and the line 0xb0d, which may rewrite all three
through those pointers. The type finally in EAX is what the transform left
behind. Here FUN_00645270 is hooked as a recorder (six stack words) that writes
a scripted value back through the type pointer, so no States code runs.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4CA320
TRANSFORM = 0x645270      # (unit, &type, &class, &mode, file, line), six words


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def base_mode(case):
    """What FUN_00621190 must answer for the scripted unit fields."""
    if case["unit"] == 0:
        return 0
    if case["type"] in (0, 1) and case["flag_word"]:
        return case["mode_field"]
    return case["fallback"]


def base_type(case):
    """The type the stock code holds before any transform."""
    return 6 if case["unit"] == 0 else case["type"]


def predict(case):
    """(events, answer) from inputs only."""
    events = []
    if case["type"] == 0:                   # the player gate, on [unit]'s own value
        events.append(("transform", case["unit"], 0xB0D, case["type"],
                       _u32(case["class_id"]), base_mode(case)))
    override = case["override_applies"] and case["type"] == 0   # the scenario only scripts it there
    answer = case["transformed_type"] if override else base_type(case)
    return events, answer


def mutated(name, case):
    """Bent (events, answer); each bend must diverge somewhere."""
    eff_type = 0 if name == "null_unit_player_path" and case["unit"] == 0 else case["type"]
    gate = eff_type != 0 if name == "player_gate_inverted" else eff_type == 0
    events = []
    typ, cls = eff_type, _u32(case["class_id"])
    if name == "type_class_swapped":        # the two pointers exchange places
        typ, cls = _u32(case["class_id"]), eff_type
    if gate:
        events.append(("transform", case["unit"], 0xB0D, typ, cls, base_mode(case)))
    override = case["override_applies"] and case["type"] == 0   # what scenario scripts
    answer = base_type(case)
    if name != "override_result_ignored":
        answer = case["transformed_type"] if override else base_type(case)
    if name == "returns_the_mode_slot":     # the mode slot answers instead of the type
        answer = base_mode(case)
    return events, answer


# Model defects; each must diverge from the real code on some fixed case.
MUTATIONS = {
    "player_gate_inverted": "the transform runs for every type but 0",
    "override_result_ignored": "the transformed type is never returned",
    "null_unit_player_path": "a null unit takes the player path too",
    "type_class_swapped": "type and class pointers exchange places on the call",
    "returns_the_mode_slot": "the mode slot answers instead of the type",
}


class Rig:
    """Hooks the transform helper as a recorder that may rewrite the type."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.override_value = None
        machine.hook(TRANSFORM, self.on_transform, 6)   # six stack words popped

    def reset(self):
        self.events = []

    def on_transform(self, e):
        typ = e.r32(e.arg(1))
        cls = e.r32(e.arg(2))
        mode_before = e.r32(e.arg(3))
        self.events.append(("transform", e.arg(0), e.arg(5), typ, cls, mode_before))
        if self.override_value is not None:
            self.machine.w32(e.arg(1), self.override_value)


def scenario(machine, rig, case):
    """Script the unit's fields; a null unit gets no writes."""
    rig.override_value = None
    if case["unit"] != 0:
        machine.w32(case["unit"], case["type"])
        machine.w32(case["unit"] + 4, case["class_id"])
        machine.w32(case["unit"] + 0x10, case["fallback"])
        machine.w32(case["unit"] + 0x30, case["flag_word"])
        machine.w32(case["unit"] + 0x40, case["mode_field"])
    if case["type"] == 0 and case["override_applies"]:
        rig.override_value = case["transformed_type"]


def run(machine, rig, case):
    scenario(machine, rig, case)
    rig.reset()
    answer = machine.call(ADDR, regs={"ESI": case["unit"]})
    return list(rig.events), answer


def check_case(machine, rig, case):
    want_events, want_answer = predict(case)   # from inputs, before the call
    got_events, got_answer = run(machine, rig, case)
    diffs = []
    if got_events != want_events:
        diffs.append(f"events {got_events}, the model expects {want_events}")
    if got_answer != want_answer:
        diffs.append(f"EAX {got_answer:#x}, the model says {want_answer:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def mutated_check(machine, rig, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    want_events, want_answer = mutated(name, case)
    got_events, got_answer = run(machine, rig, case)
    if (got_events, got_answer) == (want_events, want_answer):
        return None
    return (f"the real run gave events {got_events} and EAX {got_answer:#x}, "
            f"the bent model says {want_events} and {want_answer:#x}")


UNIT = 0x2A100000         # a unit block this test scripts itself in main()
FIXED_CASES = [
    {"unit": UNIT, "type": 0, "class_id": 2, "fallback": 1, "flag_word": 0, "mode_field": 0x99,
     "transformed_type": 3, "override_applies": True},       # player, transform rewrites the type
    {"unit": UNIT, "type": 1, "class_id": 9, "fallback": 8, "flag_word": 1, "mode_field": 4,
     "transformed_type": 0, "override_applies": False},      # not the player: no call
    {"unit": 0, "type": 6, "class_id": -1, "fallback": 0, "flag_word": 0, "mode_field": 0,
     "transformed_type": 0, "override_applies": False},      # null unit: type 6, no call
    {"unit": UNIT, "type": 0, "class_id": -1, "fallback": 3, "flag_word": 0, "mode_field": 0x99,
     "transformed_type": 2, "override_applies": True},       # player with class 0xffffffff
    {"unit": UNIT, "type": 4, "class_id": 12, "fallback": 77, "flag_word": 0, "mode_field": 9,
     "transformed_type": 5, "override_applies": False},      # a mode answer would differ from the type
]


def make_case(rng):
    unit = rng.choice((UNIT, UNIT, 0))
    return {"unit": unit,
            "type": 6 if unit == 0 else rng.randrange(0, 7),   # the real code forces 6 on null
            "class_id": rng.randrange(-1, 99),
            "fallback": rng.randrange(0, 64),
            "flag_word": rng.choice((0, 1)),
            "mode_field": rng.randrange(0, 64),
            "transformed_type": rng.randrange(0, 7),
            "override_applies": rng.random() < 0.5}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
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
    rig = Rig(machine)
    machine.mu.mem_write(UNIT, b"\x00" * 0x60)          # the scripted unit block
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        made = make_case(rng)
        cases.append(made)

    for index, case in enumerate(cases):
        try:
            check_case(machine, rig, case)
        except CaseFailure as e:
            raise SystemExit(f"case {index}: FAIL: {e}") from None
    print(f"ok: {len(cases)} calls of FUN_004ca320")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(cases):
            problem = mutated_check(machine, rig, name, case)
            if problem is not None:
                caught_at = f"case {index} ({reason}): {problem}"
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