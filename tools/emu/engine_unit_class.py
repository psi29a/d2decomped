# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0046dac0 (the Engine.h unit class getter) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python engine_unit_class.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0046dac0

The unit arrives in ECX, plain `ret`, the answer in EAX: a null unit answers
-1; a unit whose +0xc8 bit 3 (the transform state) is clear answers with its
class id [unit+4] and calls nothing else; otherwise the type ([unit]) and the
class id go to the mode helper FUN_00621190 and the States.txt transform
FUN_00645270 with pointers to the function's own locals, "d:\\diablo2\\Diablo2\\Source\\D2Client/Engine.h"
(0x6d6bf0) and the line 0x116 — six stack words, callee pops them — which may
rewrite all three; the answer is the class the transform left behind. gfx.md:
FUN_0046d9f0, FUN_0046dac0 and FUN_0046da60 are the type, class and mode
getters taken through the transform state. engine_cof_preload.py and
engine_item_gfx.py hook this address as a scripted callee only, and
engine_unit_mode.py covers its sibling 0x46da60, so here FUN_00645270 is
hooked as a recorder that may write a scripted value back through the class
pointer and no States code runs.

Mutants, each on the model side only: the transform state expected to be bit 2;
the null unit expected to answer 0; the bit-3-clear branch expected to answer
through the mode helper instead of [unit+4]; the class expected read from [unit]
instead of [unit+4]; the rewritten class expected never returned; the line
expected 0x117; the source file expected ".\\ENGINE\\Gfx.cpp" (a string that
exists in the binary). Each must fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

ADDR = 0x46DAC0
TRANSFORM = 0x645270                  # (unit, &type, &class, &mode, file, line), six words
LINE = 0x116
FILE_ADDR = 0x6D6BF0                  # "d:\\diablo2\\Diablo2\\Source\\D2Client/Engine.h"
MISREAD_FILE = ".\\ENGINE\\Gfx.cpp"   # a distinct string that exists in game.exe, for one mutant

M32 = 0xFFFFFFFF


def _u32(value):
    return value & M32


class CaseFailure(Exception):
    pass


def base_mode(case):
    """What FUN_00621190 must answer for the scripted unit fields; it only runs on the transform path."""
    if case["unit"] == 0:
        return 0
    if case["type"] in (0, 1) and case["flag_word"]:
        return case["mode_field"]
    return case["fallback"]


def transform_active(case):
    """The real gate: a non-null unit whose +0xc8 bit 3 is set."""
    return case["unit"] != 0 and bool(case["state"] & 8)


def override_active(case):
    return transform_active(case) and case["override_applies"]


def predict(case):
    """(events, answer) from inputs only."""
    base = base_mode(case)
    events = []
    if transform_active(case):
        events.append(("transform", case["unit"], None, LINE, case["type"], _u32(case["class_id"]), base))
    if case["unit"] == 0:
        answer = M32
    elif transform_active(case) and override_active(case):
        answer = _u32(case["transformed"])
    else:
        answer = _u32(case["class_id"]) if case["unit"] != 0 else M32
    return events, answer


def mutated(name, case):
    """Bent (events, answer); each bend must diverge somewhere."""
    base = base_mode(case)
    if name == "state_bit_2":
        active = case["unit"] != 0 and bool(case["state"] & 4)
    else:
        active = transform_active(case)
    line = LINE + 1 if name == "line_number_off_by_one" else LINE
    events = []
    if active:
        events.append(("transform", case["unit"], None, line, case["type"], _u32(case["class_id"]), base))
    if name == "null_answer_zero" and case["unit"] == 0:
        return events, 0
    if active and override_active(case):
        if name == "override_ignored":
            return events, _u32(case["class_id"])       # the rewritten class never returned
        return events, _u32(case["transformed"])
    if name == "bit_clear_via_helper" and not active:
        return events, base
    if name == "class_from_type_slot" and case["unit"] != 0:
        return events, _u32(case["type"])
    return events, predict(case)[1]


MUTATIONS = ("state_bit_2", "null_answer_zero", "bit_clear_via_helper", "class_from_type_slot",
             "override_ignored", "line_number_off_by_one", "file_string_wrong")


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
        machine.w32(case["unit"] + 0xC8, case["state"])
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
        problems.append(f"event {index}: {list(got_event)}, want {list(want_event)}")
    if got_answer != want_answer:
        problems.append(f"EAX {got_answer:#x}, the model says {want_answer:#x}")


UNIT = 0x2A100000                     # a unit block this test scripts itself in main()
FIXED_CASES = [
    {"unit": 0, "type": 6, "class_id": -1, "fallback": 0, "flag_word": 0, "mode_field": 0,
     "state": 8, "transformed": 0, "override_applies": False},        # null: the pointer test comes first
    {"unit": UNIT, "type": 2, "class_id": 9, "fallback": 8, "flag_word": 1, "mode_field": 4,
     "state": 0x04, "transformed": 3, "override_applies": True},      # bit 2 only: the raw class id, no helper
    {"unit": UNIT, "type": 0, "class_id": 9, "fallback": 1, "flag_word": 1, "mode_field": 0x99,
     "state": 0x08, "transformed": 7, "override_applies": True},      # the transform state alone rewrites the class
    {"unit": UNIT, "type": 5, "class_id": 3, "fallback": 2, "flag_word": 0, "mode_field": 1,
     "state": 0x1F, "transformed": 6, "override_applies": True},      # a monster with the state set: transform runs
    {"unit": UNIT, "type": 0, "class_id": 4, "fallback": 2, "flag_word": 1, "mode_field": 5,
     "state": 0x08, "transformed": 4, "override_applies": False},     # state set, no override: the raw class id
]


def make_case(rng):
    unit = rng.choice((UNIT, UNIT, 0))
    return {"unit": unit,
            "type": 6 if unit == 0 else rng.randrange(0, 7),
            "class_id": rng.randrange(-1, 99),
            "fallback": rng.randrange(0, 64),
            "flag_word": rng.choice((0, 1)),
            "mode_field": rng.randrange(0, 64),
            "state": rng.choice((0, 4, 8, 0xC, 0x1F, 0xFFFFFFFC)),   # bit 2 and 3 in every mix, incl. the sign bits
            "transformed": rng.randrange(0, 64),
            "override_applies": rng.random() < 0.5}


def make_cases(rng, count):
    return [make_case(rng) for _ in range(max(count, 0))]


def verify(machine, rig, case):
    """Run the real function on the scripted unit and diff it against the model."""
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    scenario(machine, rig, case)
    rig.reset()
    machine.call(ADDR, regs={"ECX": case["unit"]}, limit=50_000)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry through a plain RET")
    got_answer = machine.mu.reg_read(emu.UC_X86_REG_EAX) & M32

    claim = case["claim"]
    file_string = machine.cstr(FILE_ADDR)
    if claim == "file_string_wrong":
        file_string = MISREAD_FILE
    want_events, want_answer = mutated(claim, case) if claim else predict(case)
    want_events = [(event[0], event[1], file_string, event[3], event[4], event[5], event[6])
                   for event in want_events]
    compare(list(rig.events), want_events, got_answer, want_answer, problems)
    return problems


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
    machine.mu.mem_write(UNIT, b"\x00" * 0xE0)          # the scripted unit block, through +0xCC
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES) + make_cases(rng, args.count - len(FIXED_CASES))

    for index, case in enumerate(cases):
        case["claim"] = None
        problems = verify(machine, rig, case)
        if problems:
            raise SystemExit(f"case {index}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} engine_unit_class")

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


if __name__ == "__main__":
    main()