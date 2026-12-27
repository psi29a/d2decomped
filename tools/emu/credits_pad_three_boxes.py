# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00430EF0 (credits_pad_three_boxes), the credits box pad.

    cd tools/emu && .venv/bin/python credits_pad_three_boxes.py --exe <game.exe> --mutation-check

# gaps-runs: 00430ef0

No arguments; it ends in a tail jump to add_narrow (frontend-mainmenus.md
"The credits", step 4). It reads the three boxes' top rows -- centre
DAT_00779964, left DAT_0077995c, right DAT_00779960, each through
FUN_004fb950 -- then pads them with empty strings ("" at 0x6cc837) through
FUN_004fcf80: while the left is above the right the right grows to it (or,
from the entry compare only, while the left is below the right the left grows
to it); then while the centre is above the left the left and the right grow
together until the left reaches the centre; then while a fresh centre read is
below that left the centre grows; and one last empty string goes to the
centre, the left and the right. The real add path needs D2Win's control
records, so both helpers are hooked and each box answers from a Python-side
value: every add raises its box's getter value by one. Checked against
game.exe only; d2d lays the credits out itself.
"""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "entry_get_order_wrong",
    "loop_a_entry_ge",
    "loop_a_second_pass_missing",
    "loop_b_grows_right",
    "phase2_equal_goes_to_c",
    "loop_c_right_add_missing",
    "loop_c_uses_old_left",
    "loop_d_also_when_equal",
    "loop_d_extra_iteration",
    "final_order_wrong",
    "final_right_missing",
    "string_pointer_wrong",
)

FUNC = 0x430EF0                 # no arguments; ends in a tail jump, plain RET after it
NAME = "credits_pad_three_boxes"
GET_TOP = 0x4FB950              # the box's +0x58 getter
ADD_NARROW = 0x4FCF80           # fastcall ECX box, EDX the string; caller-cleaned by jmp
G_CENTER = 0x779964
G_LEFT = 0x77995C
G_RIGHT = 0x779960
STR_EMPTY = 0x6CC837            # "" -- and what every pad add passes
STR_THE_END = 0x6D41DC          # a different string, for the bend
CENTER, LEFT, RIGHT = "center", "left", "right"


def base():
    """The stack top machine.call starts at; the tail jump restores it."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class CaseFailure(Exception):
    pass


class Box:
    """One box: a pointer and the Python-side value its getter answers with."""

    def __init__(self, machine, label, value):
        self.label = label
        self.value = value
        self.pointer = machine.alloc(0x80)
        machine.mu.mem_write(self.pointer, b"\0" * 0x80)


class Case:
    """One run: the three boxes' starting top rows."""

    def __init__(self, center=10, left=10, right=10):
        self.center = center
        self.left = left
        self.right = right

    def plant(self, machine):
        self.boxes = {CENTER: Box(machine, CENTER, self.center),
                      LEFT: Box(machine, LEFT, self.left),
                      RIGHT: Box(machine, RIGHT, self.right)}
        for name, address in ((CENTER, G_CENTER), (LEFT, G_LEFT), (RIGHT, G_RIGHT)):
            machine.mu.mem_write(address, struct.pack("<I", self.boxes[name].pointer))


class Rig:
    """The two helpers answer from the boxes; every call is recorded."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.by_pointer = {}
        machine.hook(GET_TOP, self.on_get, 0)
        machine.hook(ADD_NARROW, self.on_add, 0)

    def arm(self, case):
        self.case = case
        self.by_pointer = {box.pointer: box for box in case.boxes.values()}

    def box_of(self, machine):
        pointer = machine.mu.reg_read(UC_X86_REG_ECX)
        return self.by_pointer[pointer]

    def on_get(self, machine):
        box = self.box_of(machine)
        self.events.append(("get", box.label))
        return box.value

    def on_add(self, machine):
        box = self.box_of(machine)
        text = machine.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("add", box.label, text))
        box.value += 1
        return 0


def plan(case, mutation=None):
    """The events game.exe's own code produces; one expectation bends per claim.

    Mirrors 0x430ef0..0x43100d: the entry compare picks loop A (the right
    grows up to the left) or loop B (the left grows up to the entry's right);
    phase two at 0x430f71 then runs loop C while the centre is above the left,
    the retest at 0x430fb1 runs loop D while it is below, and the last three
    adds are unconditional.
    """
    text = STR_THE_END if mutation == "string_pointer_wrong" else STR_EMPTY
    values = {CENTER: case.center, LEFT: case.left, RIGHT: case.right}
    events = []

    def add(name):
        events.append(("add", name, text))
        values[name] += 1

    def get(name):
        events.append(("get", name))
        return values[name]

    initial = [CENTER, LEFT, RIGHT]
    if mutation == "entry_get_order_wrong":
        initial = initial[1:] + initial[:1]
    for name in initial:
        get(name)

    enters_a = (values[LEFT] >= values[RIGHT]) if mutation == "loop_a_entry_ge" \
        else (values[LEFT] > values[RIGHT])
    if enters_a:                                       # loop A: the right grows up to the left
        while True:
            add(RIGHT)
            now_right = get(RIGHT)
            if now_right >= values[LEFT]:
                break
            if mutation == "loop_a_second_pass_missing":
                break

    if values[LEFT] < values[RIGHT]:                   # loop B: the left grows up to that right
        target_right = values[RIGHT]
        grown = RIGHT if mutation == "loop_b_grows_right" else LEFT
        while True:
            add(grown)
            if get(grown) >= target_right:
                break

    centre_at_entry = values[CENTER]                   # EBX, never re-read after the entry gets
    enters_c = (centre_at_entry > values[LEFT]
                or mutation == "phase2_equal_goes_to_c" and centre_at_entry <= values[LEFT])
    if enters_c:                                       # loop C: left and right grow to the centre
        while True:
            old_left = values[LEFT]
            add(LEFT)
            get(LEFT)                                  # ESI takes the new left each round
            if mutation != "loop_c_right_add_missing":
                add(RIGHT)
            compared = old_left if mutation == "loop_c_uses_old_left" else values[LEFT]
            if centre_at_entry > compared:
                continue
            break

    goes_to_d = values[CENTER] < values[LEFT]          # the retest at 0x430fb1, both paths
    if mutation == "loop_d_also_when_equal" and values[CENTER] == values[LEFT]:
        goes_to_d = True
    if goes_to_d:                                      # loop D: the centre grows up to that left
        stop_at = values[LEFT]                         # ESI, fixed during D
        while True:
            add(CENTER)
            now = get(CENTER)
            done = now > stop_at if mutation == "loop_d_extra_iteration" else now >= stop_at
            if done:
                break

    final_names = [CENTER, LEFT, RIGHT]
    if mutation == "final_order_wrong":
        final_names = [RIGHT, LEFT, CENTER]
    if mutation == "final_right_missing":
        final_names = [name for name in final_names if name != RIGHT]
    for name in final_names:
        add(name)
    return events


def show(events):
    def word(value):
        if isinstance(value, str):
            return value
        return f"{value & 0xFFFFFFFF:#x}"
    return "[" + ", ".join("(" + ", ".join([event[0]] + [word(v) for v in event[1:]]) + ")"
                           for event in events) + "]"


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    case.plant(machine)
    rig.arm(case)
    want_events = plan(case, claim)
    machine.call(FUNC, limit=400000)
    mu = machine.mu
    diffs = []
    if rig.events != want_events:
        diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want_events)}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != base():
        diffs.append(f"ESP left at {esp:#x}, the model wants {base():#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case(center=10, left=10, right=10),               # equal: straight to the last three
        Case(center=5, left=8, right=3),                  # the right grows, then the centre
        Case(center=3, left=4, right=9),                  # the left grows first
        Case(center=12, left=5, right=7),                 # both sides grow to the centre
        Case(center=7, left=5, right=8),                  # a one-step right gap, then C
    ]


def random_cases(rng, count):
    """Starting top rows of their own."""
    cases = []
    for _ in range(count):
        cases.append(Case(center=rng.randint(0, 15), left=rng.randint(0, 15),
                          right=rng.randint(0, 15)))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return f"centre {case.center}, left {case.left}, right {case.right}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()