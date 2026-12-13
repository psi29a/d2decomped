# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004c1a70 (item_unit_free) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python item_unit_free.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c1a70

FUN_004c1a70 releases a client item unit (the type-4 arm of FreeAny,
FUN_00465870, at the call site 0x465918). Plain `ret`, no return value. It
always runs gfx_record_free on the unit, then item_has_inventory: when that
answers nonzero it unlinks the inventory items first (FUN_00466cb0 with the
second word 0), frees the block at +0x60 (inv_free) and zeroes +0x60. When the
global act pointer at 0x7a0634 is set it detaches the unit's map presence
(FUN_00623830), takes its room (unit_room, into EAX) and asks room_has_unit
whether the unit sits in a room list; on yes it releases the room-side data
(FUN_0064c370). All eight callees are hooked here as recorders or scripted
deciders, so no game code below this function runs.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4C1A70
GFX_RECORD_FREE = 0x46EC10   # fastcall, the unit in ECX, nothing popped
HAS_INVENTORY = 0x629900     # one stack word; a byte answers the gate
INV_UNLINK = 0x466CB0        # fastcall (unit, word); word 0 on this path
INV_FREE = 0x63AC40          # inv_free of +0x60, one stack word
DETACH_MAP = 0x623830        # the unit leaves its room's map data, one word
UNIT_ROOM = 0x620BB0         # the unit's room into EAX, one stack word
ROOM_HAS_UNIT = 0x64C260     # (room, unit), two stack words; a byte answers
ROOM_RELEASE = 0x64C370      # room-side release, one stack word
ACT_PTR = 0x7A0634           # the global act pointer


class CaseFailure(Exception):
    pass


def predict(case):
    """The event list the stock code must produce, from inputs only."""
    unit = case["unit"]
    events = [("gfx", unit), ("has_inventory", unit)]
    if case["has_inventory"]:
        events += [("inv_unlink", unit, 0), ("inv_free", case["inv_ptr"])]
    if case["act"]:
        events += [("detach_map", unit), ("room_of", unit),
                   ("has_in_room", case["room"], unit)]
        if case["has_unit"]:
            events.append(("room_release", unit))
    return events


def zeroed_after(case):
    """The value +0x60 must hold after the call."""
    return 0 if case["has_inventory"] else case["inv_ptr"]


def mutated_events(name, case):
    """A bent copy of the event list; each bend must diverge somewhere."""
    unit = case["unit"]
    run_act = (not case["act"]) if name == "act_gate_inverted" else bool(case["act"])
    free_it = (not case["has_inventory"]) if name == "inv_gate_inverted" else bool(case["has_inventory"])
    word = 1 if name == "prep_second_arg_one" else 0
    events = [("gfx", unit), ("has_inventory", unit)]
    if free_it:
        events += [("inv_unlink", unit, word), ("inv_free", case["inv_ptr"])]
    if run_act:
        if name != "detach_call_dropped":        # the map detach never runs
            events.append(("detach_map", unit))
        events += [("room_of", unit), ("has_in_room", case["room"], unit)]
        if case["has_unit"] or name == "room_release_gate_ignored":
            events.append(("room_release", unit))
    return events


# Model defects; each must diverge from the real code on some fixed case.
MUTATIONS = {
    "act_gate_inverted": "the act-pointer block gates on zero instead of set",
    "inv_gate_inverted": "the inventory is freed when has_inventory answers 0",
    "prep_second_arg_one": "the unlink call gets word 1, the monster path's value",
    "detach_call_dropped": "the map detach never runs although the act pointer is set",
    "room_release_gate_ignored": "the room-side release runs whatever has_in_room answers",
}


class Rig:
    """Hooks all eight callees as recorders; three gate calls answer from the case."""

    def __init__(self, machine):
        self.events = []
        self.has_inventory = 0
        self.room = 0
        self.has_unit = 0
        machine.hook(GFX_RECORD_FREE, self.on_gfx, 0)
        machine.hook(HAS_INVENTORY, self.on_has_inventory, 1)
        machine.hook(INV_UNLINK, self.on_unlink, 0)
        machine.hook(INV_FREE, self.on_inv_free, 1)
        machine.hook(DETACH_MAP, self.on_detach, 1)
        machine.hook(UNIT_ROOM, self.on_room_of, 1)
        machine.hook(ROOM_HAS_UNIT, self.on_has_in_room, 2)
        machine.hook(ROOM_RELEASE, self.on_release, 1)

    def reset(self):
        self.events = []

    def reg(self, e, name):
        import unicorn.x86_const as xc
        return e.mu.reg_read(getattr(xc, "UC_X86_REG_" + name))

    def on_gfx(self, e):
        self.events.append(("gfx", self.reg(e, "ECX")))

    def on_has_inventory(self, e):
        self.events.append(("has_inventory", e.arg(0)))
        return self.has_inventory

    def on_unlink(self, e):
        self.events.append(("inv_unlink", self.reg(e, "ECX"), self.reg(e, "EDX")))

    def on_inv_free(self, e):
        self.events.append(("inv_free", e.arg(0)))

    def on_detach(self, e):
        self.events.append(("detach_map", e.arg(0)))

    def on_room_of(self, e):
        self.events.append(("room_of", e.arg(0)))
        return self.room

    def on_has_in_room(self, e):
        self.events.append(("has_in_room", e.arg(0), e.arg(1)))
        return self.has_unit

    def on_release(self, e):
        self.events.append(("room_release", e.arg(0)))


def scenario(machine, rig, case):
    """Script the act pointer and the unit; reset the rig's deciders."""
    machine.w32(ACT_PTR, case["act"])
    machine.w32(case["unit"] + 0x60, case["inv_ptr"])
    rig.has_inventory = case["has_inventory"]
    rig.room = case["room"]
    rig.has_unit = case["has_unit"]


def zeroed(machine, case):
    return machine.r32(case["unit"] + 0x60)


def check_case(machine, rig, case):
    scenario(machine, rig, case)
    want = predict(case)                          # from inputs, before the call
    rig.reset()
    machine.call(ADDR, ecx=case["unit"])
    got = list(rig.events)
    diffs = []
    if got != want:
        diffs.append(f"events {got}, the model expects {want}")
    got_zero = zeroed(machine, case)
    if got_zero != zeroed_after(case):
        diffs.append(f"+0x60 holds {got_zero:#x}, the model says {zeroed_after(case):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def mutated_check(machine, rig, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    scenario(machine, rig, case)
    rig.reset()
    machine.call(ADDR, ecx=case["unit"])
    got = list(rig.events)
    bent = mutated_events(name, case)
    if got == bent:
        return None
    return f"the real run recorded {got}, the bent model says {bent}"


def make_case(rng):
    return {"act": rng.choice((0, rng.randrange(1, 0xFFFF))),
            "has_inventory": rng.choice((0, 1)),
            "inv_ptr": rng.choice((rng.randrange(0x20000000, 0x30000000), 0)),
            "room": rng.randrange(0x20000000, 0x30000000),
            "has_unit": rng.choice((0, 1))}


# Fixed scenarios: the two inventory gates crossed with the act-pointer block.
UNIT = 0x2A100000        # a unit block this test scripts itself in main()
FIXED_CASES = [
    {"unit": UNIT, "act": 0, "has_inventory": 1, "inv_ptr": 0x2B100000, "room": 0x2C100000, "has_unit": 0},
    {"unit": UNIT, "act": 0, "has_inventory": 0, "inv_ptr": 0,          "room": 0x2C200000, "has_unit": 0},
    {"unit": UNIT, "act": 0x7A0634, "has_inventory": 0, "inv_ptr": 0,   "room": 0x2C300000, "has_unit": 1},
    {"unit": UNIT, "act": 0x7A0634, "has_inventory": 0, "inv_ptr": 0,   "room": 0x2C400000, "has_unit": 0},
    {"unit": UNIT, "act": 0x7A0634, "has_inventory": 1, "inv_ptr": 0x2B500000, "room": 0x2C500000, "has_unit": 1},
]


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
    machine.mu.mem_write(UNIT, b"\x00" * 0xE0)     # the scripted unit block
    machine.w32(UNIT, 4)                           # type 4, as FreeAny's switch leaves it

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        made = make_case(rng)
        made["unit"] = UNIT
        cases.append(made)

    for index, case in enumerate(cases):
        try:
            check_case(machine, rig, case)
        except CaseFailure as e:
            raise SystemExit(f"case {index}: FAIL: {e}") from None
    print(f"ok: {len(cases)} calls of FUN_004c1a70")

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