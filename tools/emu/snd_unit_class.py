# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004ca2c0 (snd_unit_class, GetSndUnitClassId) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python snd_unit_class.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004ca2c0

The unit arrives in ESI, plain `ret`, the answer in EAX: type = [unit] or 6
for a null unit, class id = [unit+4] or -1 for a null unit, then the mode
helper FUN_00621190 (one stack word, runs for real — it only reads scripted
fields) and, for a type of 0 (player), FUN_00645270 with pointers to its own
locals, ".\\UNIT\\UnitSnd.cpp" (0x6daee0) and the line 0xb01 — the States.txt
transform that may rewrite all three. The class finally in EAX is what the
transform left behind in the class slot; unit-sounds.md "The dispatch key".
snd_unit_type.py and snd_unit_mode.py verify the type and mode siblings, and
unit_snd_tables.py hooks this address only as a callee answering a scripted id,
so no registered oracle executes the body; here FUN_00645270 is hooked as a
recorder (six stack words, callee pops them) that may write a scripted value
back through the class pointer, so no States code runs.

Mutants, each on the model side only: a null unit expected to take the player
path too; the transform expected to run for every type but 0; the initial
class id expected read from [unit] instead of [unit+4]; the transformed class
expected never returned; the line expected 0xb02; the source file expected
".\\UNIT\\UnitMode.cpp" (a string that exists in the binary). Each must fail
some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

ADDR = 0x4CA2C0
TRANSFORM = 0x645270                  # (unit, &type, &class, &mode, file, line), six words
LINE = 0xB01
MISREAD_FILE = ".\\UNIT\\UnitMode.cpp"  # a distinct string that exists in game.exe, for one mutant

M32 = 0xFFFFFFFF


def _u32(value):
    return value & M32


class CaseFailure(Exception):
    pass


def base_mode(case):
    """What FUN_00621190 must answer for the scripted unit fields."""
    if case["unit"] == 0:
        return 0
    if case["type"] in (0, 1) and case["flag_word"]:
        return case["mode_field"]
    return case["fallback"]


def initial_class(case):
    """The class slot before any transform: [unit+4], or -1 for a null unit."""
    return _u32(case["class_id"]) if case["unit"] != 0 else M32   # the null path's `or eax, -1`


def override_active(case):
    return case["type"] == 0 and case["override_applies"]


def predict(case):
    """(events, answer) from inputs only."""
    base = base_mode(case)
    events = []
    if case["type"] == 0:               # the player gate, on [unit]'s own value
        events.append(("transform", case["unit"], None, LINE, case["type"],
                       initial_class(case), base))
    answer = case["transformed"] if override_active(case) else initial_class(case)
    return events, answer


def mutated(name, case):
    """Bent (events, answer); each bend must diverge somewhere."""
    base = base_mode(case)
    eff_type = 0 if name == "null_unit_player_path" and case["unit"] == 0 else case["type"]
    gate = eff_type != 0 if name == "transform_gate_inverted" else eff_type == 0
    cls = initial_class(case)
    if name == "class_from_type_slot" and case["unit"] != 0:
        cls = _u32(eff_type)            # the class read from [unit] instead of [unit+4]
    line = LINE + 1 if name == "line_number_off_by_one" else LINE
    events = []
    if gate:
        events.append(("transform", case["unit"], None, line, eff_type, cls, base))
    answer = cls
    if override_active(case) and name != "class_override_ignored":
        answer = _u32(case["transformed"])
    return events, answer


MUTATIONS = ("null_unit_player_path", "transform_gate_inverted", "class_from_type_slot",
             "class_override_ignored", "line_number_off_by_one", "file_string_wrong")


class Rig:
    """Hooks the transform as a recorder that may rewrite the class."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.override_value = None
        machine.hook(TRANSFORM, self.on_transform, 6)   # six stack words popped

    def reset(self):
        self.events = []

    def on_transform(self, e):
        file_string = e.cstr(e.arg(4))
        typ = e.r32(e.arg(1))
        cls = e.r32(e.arg(2))
        mode_before = e.r32(e.arg(3))
        self.events.append(("transform", e.arg(0), file_string, e.arg(5), typ, cls, mode_before))
        if self.override_value is not None:
            self.machine.w32(e.arg(2), self.override_value)   # through the class pointer


def scenario(machine, rig, case):
    """Script the unit's fields; a null unit gets no writes."""
    rig.override_value = None
    if case["unit"] != 0:
        machine.w32(case["unit"], case["type"])
        machine.w32(case["unit"] + 4, case["class_id"])
        machine.w32(case["unit"] + 0x10, case["fallback"])
        machine.w32(case["unit"] + 0x30, case["flag_word"])
        machine.w32(case["unit"] + 0x40, case["mode_field"])
    if override_active(case):
        rig.override_value = _u32(case["transformed"])


def compare(got_events, want_events, got_answer, want_answer, problems):
    """Diff the recorded events and the answer against the model."""
    if len(got_events) != len(want_events):
        problems.append(f"events {got_events}, the model expects {want_events}")
        return
    for index, (got_event, want_event) in enumerate(zip(got_events, want_events)):
        if got_event == want_event:
            continue
        got_listed = list(got_event)
        want_listed = list(want_event)
        # the model records the file string through the machine; compare with it resolved
        problems.append(f"event {index}: {got_listed}, want {want_listed}")
    if got_answer != want_answer:
        problems.append(f"EAX {got_answer:#x}, the model says {want_answer:#x}")


UNIT = 0x2A100000                     # a unit block this test scripts itself in main()
FIXED_CASES = [
    {"unit": UNIT, "type": 0, "class_id": 2, "fallback": 1, "flag_word": 0, "mode_field": 0x99,
     "transformed": 7, "override_applies": True},        # player, transform rewrites the class
    {"unit": UNIT, "type": 5, "class_id": 9, "fallback": 8, "flag_word": 1, "mode_field": 4,
     "transformed": 0, "override_applies": False},       # a monster: no transform, class kept
    {"unit": 0, "type": 6, "class_id": -1, "fallback": 0, "flag_word": 0, "mode_field": 0,
     "transformed": 0, "override_applies": False},       # null unit: -1, helper says 0
    {"unit": UNIT, "type": 0, "class_id": 5, "fallback": 6, "flag_word": 1, "mode_field": 3,
     "transformed": 5, "override_applies": True},        # override that changes nothing
    {"unit": UNIT, "type": 0, "class_id": -1, "fallback": 2, "flag_word": 0, "mode_field": 0x99,
     "transformed": 5, "override_applies": True},        # player with class 0xffffffff rewritten
]


def make_case(rng):
    unit = rng.choice((UNIT, UNIT, 0))
    return {"unit": unit,
            "type": 6 if unit == 0 else rng.randrange(0, 7),   # the real code forces 6 on null
            "class_id": rng.randrange(-1, 99),
            "fallback": rng.randrange(0, 64),
            "flag_word": rng.choice((0, 1)),
            "mode_field": rng.randrange(0, 64),
            "transformed": rng.randrange(0, 64),
            "override_applies": rng.random() < 0.5}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--count", type=int, default=40)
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
    cases = list(FIXED_CASES) + make_cases(rng, args.count - len(FIXED_CASES))

    for index, case in enumerate(cases):
        case["claim"] = None
        problems = verify(machine, rig, case)
        if problems:
            raise SystemExit(f"case {index}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} snd_unit_class")

    if args.mutation_check:
        for claim in MUTATIONS:
            caught = None
            for index, case in enumerate(cases):
                case["claim"] = claim
                problems = verify(machine, rig, case)
                case["claim"] = None
                if problems:
                    caught = (index, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL {claim} not caught")
            print(f"caught FUN_{ADDR:08x}.{claim} — case {caught[0]}: {caught[1]}")
        print("mutants ok")


def make_cases(rng, count):
    return [make_case(rng) for _ in range(max(count, 0))]


def verify(machine, rig, case):
    """Run the real function on the scripted unit and diff it against the model."""
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    scenario(machine, rig, case)
    rig.reset()
    machine.call(ADDR, regs={"ESI": case["unit"]}, limit=50_000)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry through a plain RET")
    got_answer = machine.mu.reg_read(emu.UC_X86_REG_EAX) & M32

    claim = case["claim"]
    file_string = machine.cstr(0x6DAEE0)
    if claim == "file_string_wrong":
        file_string = MISREAD_FILE
    want_events, want_answer = mutated(claim, case) if claim else predict(case)
    want_events = [(event[0], event[1], file_string, event[3], event[4], event[5], event[6])
                   for event in want_events]
    compare(list(rig.events), want_events, got_answer, want_answer, problems)
    return problems


if __name__ == "__main__":
    main()