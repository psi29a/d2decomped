# SPDX-License-Identifier: GPL-3.0-or-later
"""The user-list scroll `FUN_00448bd0` under Unicorn, against game.exe.

ComCallback.cpp (comcallback.md): ECX a row delta, the Battle.net screen's
window over its user list. The count at DAT_00798f40 gates: 11 or fewer users
zero the window start at DAT_00798f44 and skip both flags. Otherwise the new
start (old + delta, 32-bit signed) is kept within 0 and count - 11; two flag
words say whether the arrows may scroll: up when the stored start is above 0,
down when it is below count - 11. When the value moved, the list is placed
again (composite_user_list, FUN_00447bb0), then four controls take their state
through FUN_004f96f0: up, down, up, down on the slots at 0x77b084..0x77b090.
The function ends in a tail jump to that setter.

The oracle presets the count and the window start, plants four control words
in their slots, hooks the two callees with recorded calls and checks the call
trace, the stored window start and the returned EAX (the setter's answer).
`--mutation-check` plants model defects and requires each to be caught.

Run:
    cd tools/emu && .venv/bin/python user_list_scroll.py --exe /path/to/game.exe
    cd tools/emu && .venv/bin/python user_list_scroll.py --exe ... --mutation-check
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESI, UC_X86_REG_EDI)

import emu

# gaps-runs: 00448bd0
FUNC = 0x448BD0
NAME = "user_list_scroll"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF
USER_LIST = 0x447BB0             # composite_user_list, no argument
SET_ENABLE = 0x4F96F0            # the controls' state setter: ECX control, EDX value
G_COUNT = 0x798F40               # the user count
G_START = 0x798F44               # the shown window's first index
CTRL_GLOBS = (0x77B084, 0x77B088, 0x77B08C, 0x77B090)
SHOWN = 11                       # the window's rows; below 12 users the scroll dies
ENABLE_RET = 0x5151              # what the setter hook answers every time

WIDGETS = (0xC0DE_0001, 0xC0DE_0002, 0xC0DE_0003, 0xC0DE_0004)
EBX_KEEP = 0x5A5A5A5A
ESI_KEEP = 0xA5A5A5A5
EDI_KEEP = 0xD0D0D0D0
LIMIT = 200_000


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


def u32(value):
    return value & M32


def s32(value):
    value &= M32
    return value - (1 << 32) if value >= 0x8000_0000 else value


class Rig:
    """The emulated game with the two callees hooked; everything runs scripted."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.s = {}
        machine = self.machine
        machine.hook(USER_LIST, self.on_user_list, 0)
        machine.hook(SET_ENABLE, self.on_enable, 0)

    def on_user_list(self, machine):
        self.s["events"].append(("user_list",))
        return 0x44444444                    # the caller keeps no answer from it

    def on_enable(self, machine):
        control = u32(machine.mu.reg_read(UC_X86_REG_ECX))
        state = u32(machine.mu.reg_read(UC_X86_REG_EDX))
        self.s["events"].append(("enable", control, state))
        return ENABLE_RET

    def run(self, case):
        """Preset the globals, call with the row delta, collect what came back."""
        machine = self.machine
        count = u32(case.get("count", 20))
        start = u32(case.get("start", 5))
        for glob, widget in zip(CTRL_GLOBS, WIDGETS):
            machine.w32(glob, widget)

        self.s = {"events": []}
        machine.w32(G_COUNT, count)
        machine.w32(G_START, start)

        result = machine.call(FUNC, ecx=u32(case.get("delta", 3)), limit=LIMIT,
                              regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP})
        got = {"result": u32(result), "events": [tuple(entry) for entry in self.s["events"]],
               "start_left": machine.r32(G_START),
               "ebx_left": u32(machine.mu.reg_read(UC_X86_REG_EBX)),
               "esi_left": u32(machine.mu.reg_read(UC_X86_REG_ESI)),
               "edi_left": u32(machine.mu.reg_read(UC_X86_REG_EDI))}
        return got


def parse(count, start, delta, mutation=None):
    """The model: the stored window start and the call trace."""
    mutation = mutation or ""
    total = s32(count)
    old = s32(start)
    events = []

    small = total <= SHOWN if mutation != "small_count_gate_off" else False
    if small:
        new, up, down = 0, 0, 0
    else:
        ceiling = s32(total - SHOWN)
        raw = s32(old + (abs(delta) if mutation == "delta_direction_lost" else delta))
        clamped = 0 if raw <= 0 else raw            # the SETLE/SUB/AND pair zeroes it
        if mutation == "zero_clamp_dropped" and raw <= 0:
            clamped = raw                           # the defect keeps a negative start
        if s32(clamped) >= ceiling:
            new, up = (s32(ceiling - 1) if mutation == "top_clamp_lands_low" else ceiling), 1
        elif raw > 0:
            new, up = raw, 1
        else:
            new, up = (raw if mutation == "zero_clamp_dropped" else 0), 0
        down = 0 if s32(new) >= s32(total - SHOWN) else 1

    machine_store = u32(new)
    moved = new != old
    if mutation == "reposition_never":
        moved = False
    if mutation == "move_check_inverted":
        moved = not moved
    if moved:
        events.append(("user_list",))

    if mutation == "top_flag_always":
        up = 1
    if mutation == "bottom_flag_always":
        down = 1
    if mutation == "flags_swapped":
        up, down = down, up
    if mutation == "control_order_swapped":
        rows = [("enable", WIDGETS[1], up), ("enable", WIDGETS[0], down),
                ("enable", WIDGETS[3], up), ("enable", WIDGETS[2], down)]
    else:
        rows = [("enable", widget, state) for widget, state in
                zip(WIDGETS, (up, down, up, down))]
    events += rows
    return {"events": events, "start": machine_store}


def compare(got, want_model):
    """The first difference between the run and the model, or None."""
    if got["result"] != ENABLE_RET:
        return f"result: EAX {got['result']:#x}, the tail setter answers {ENABLE_RET:#x}"
    if got["events"] != want_model["events"]:
        return (f"events:\n  got ={got['events']}\n  want={want_model['events']}")[:500]
    if got["start_left"] != u32(want_model["start"]):
        return (f"DAT_00798f44 is {got['start_left']:#x}, "
                f"the model stores {u32(want_model['start']):#x}")
    if got["ebx_left"] != EBX_KEEP:
        return f"the call left EBX at {got['ebx_left']:#x}, want {EBX_KEEP:#x}"
    if got["esi_left"] != ESI_KEEP:
        return f"the call left ESI at {got['esi_left']:#x}, want {ESI_KEEP:#x}"
    if got["edi_left"] != EDI_KEEP:
        return f"the call left EDI at {got['edi_left']:#x}, want {EDI_KEEP:#x}"
    return None


BIG = 0x7FFF_FFFE                # a count far past any window


def fixed_cases():
    """One deterministic case per gate, clamp edge and the move check."""
    big = BIG
    return [
        {"count": 20, "start": 5, "delta": 3},                  # 0: a mid-list scroll down
        {"count": 20, "start": 8, "delta": 0},                  # 1: no move, both arrows on
        {"count": 11, "start": 3, "delta": -5},                 # 2: the count gate zeroes it
        {"count": 12, "start": 0, "delta": -1},                 # 3: one user past the gate
        {"count": 30, "start": 25, "delta": 10},                # 4: clamped at the bottom
        {"count": 30, "start": 0, "delta": -7},                 # 5: already at the top
        {"count": 23, "start": 11, "delta": 8},                 # 6: lands exactly on the edge
        {"count": 20, "start": 2, "delta": (1 << 31) + 7 - (1 << 32)},   # 7: a positive wrap to negative
        {"count": big, "start": 0, "delta": -1},                # 8: the huge count, at the top
        {"count": 13, "start": 1, "delta": 1},                  # 9: clamped from below
        {"count": -5, "start": 4, "delta": 2},                  # 10: a negative count reads as small
        {"count": 5, "start": 0, "delta": -3},                  # 11: the gate with no move to report
    ]


def random_case(rng):
    """Randomised counts, starts and deltas around every edge."""
    count = rng.choice([rng.randrange(-2, 14), rng.randrange(12, 60), BIG,
                        rng.randrange(M32 + 1)])
    start = rng.choice([0, rng.randrange(0, 40), rng.randrange(M32 + 1)])
    delta = rng.choice([rng.randrange(-40, 41), (1 << 31) - 1, -(1 << 31),
                        rng.randrange(-(1 << 31), 1 << 31)])
    return {"count": u32(count), "start": u32(start), "delta": u32(delta)}


MUTATIONS = [
    "small_count_gate_off",     # the count gate never zeroes the window
    "zero_clamp_dropped",       # a negative start is stored as it came
    "top_clamp_lands_low",      # a clamped stop lands one row short of the edge
    "delta_direction_lost",     # the scroll always runs forward
    "reposition_never",         # a moved window places no list again
    "move_check_inverted",      # the list runs when nothing moved
    "flags_swapped",            # the up and down arrows trade states
    "top_flag_always",          # the up arrow never disables
    "bottom_flag_always",       # the down arrow never disables
    "control_order_swapped",    # the second pair of slots runs first
]


def check(rig, seed, count, mutation=None):
    """The fixed cases and then the random ones; returns the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(count)]
    for index, case in enumerate(cases):
        got = rig.run(case)
        want_model = parse(case["count"], case["start"], case["delta"], mutation)
        difference = compare(got, want_model)
        if difference:
            return (f"case {index} count={s32(case['count'])} start={s32(case['start'])} "
                    f"delta={s32(case['delta'])} {difference}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", required=True)
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()

    exe = Path(options.exe).resolve()
    require(exe.name.lower() == "game.exe", "--exe must name game.exe")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    require(digest == SHA256, f"sha256 {digest} != {SHA256}")

    rig = Rig(exe)
    note = check(rig, options.seed, options.count)
    require(note is None, f"FAIL {note}")
    print(f"ok: {len(fixed_cases()) + options.count} cases for FUN_00448bd0 ({NAME})")

    if options.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            note = check(rig, options.seed, options.count, mutation)
            require(note is not None, f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_00448bd0.{mutation}: {note}")
            caught += 1
        print(f"ok: {caught} mutations caught for FUN_00448bd0")


if __name__ == "__main__":
    main()