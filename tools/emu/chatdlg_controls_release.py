# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00443130 (chatdlg_controls_release) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python chatdlg_controls_release.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00443130

FUN_00443130 takes no argument and a plain RET. It passes eleven chat-dialog
control slots by address to FUN_004f95c0 (the per-type control destroy of
frontier-ring.md, which clears a slot whose control is set): 0x798bc8,
0x798bd4 (the join edit box), 0x798bd8, 0x798bc0 (the list box), 0x798bc4 (the
info box), 0x798bcc (the join button), 0x798bd0, 0x798bdc, 0x798be0,
0x798be4 and 0x798be8 (chatdlg.md). Then it reads the control at
DAT_0077b080 (chatdlg_panel_build's fifth tab button) and passes it to
FUN_004fa450, which stores it in the Esc button DAT_007d55d0
(d2win-messages.md); the function returns that value. Callers
d2d_chatdlg_close_all, FUN_00441500 (the poll, bnet_poll.py hooks this
function as ASK_ONE) and FUN_004439f0 (three sites); MCP status 0x32 runs it
(bn-poll.md).

The oracle hooks the two callees: the destroy hook records the slot address
and the handle it holds, the Esc hook records its argument and stores it in
DAT_007d55d0. The model, from the case inputs (the eleven handle values, the
tab slot, the Esc button's old value), predicts the call order, the handles,
the Esc button and the return.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x443130               # chatdlg_controls_release itself
DESTROY = 0x4f95c0            # control destroy by slot address, stdcall RET 4 (frontier-ring.md)
ESC_SET = 0x4fa450            # stores its argument in the Esc button, stdcall RET 4 (d2win-messages.md)
SLOTS = [0x798BC8, 0x798BD4, 0x798BD8, 0x798BC0, 0x798BC4, 0x798BCC,
         0x798BD0, 0x798BDC, 0x798BE0, 0x798BE4, 0x798BE8]   # the call order
TAB_SLOT = 0x77B080           # chatdlg_panel_build's fifth tab button, the Esc button's new control
NEIGHBOR_SLOT = 0x77B074      # a slot beside it, for one mutation
ESC_BUTTON = 0x7D55D0         # "the button Esc presses"
LIMIT = 2000


class Rig:
    """One case: the two callee hooks, recording into self.calls."""

    def __init__(self, machine, case):
        self.calls = []
        machine.hook(DESTROY, self.on_destroy, 1)   # both callees are stdcall RET 4: one argument
        machine.hook(ESC_SET, self.on_esc, 1)

    def reset(self):
        self.calls = []

    def on_destroy(self, e):
        slot = e.arg(0)
        self.calls.append(("destroy", slot, e.r32(slot)))
        return 0

    def on_esc(self, e):
        value = e.arg(0)
        e.w32(ESC_BUTTON, value)
        self.calls.append(("esc", value))
        return value


def build_case(machine, case):
    """Write the eleven handles, the tab slot, a neighbour and the old Esc button."""
    for slot, handle in zip(SLOTS, case["handles"], strict=True):
        machine.w32(slot, handle)
    machine.w32(TAB_SLOT, case["tab"])
    machine.w32(NEIGHBOR_SLOT, case["neighbor"])
    machine.w32(ESC_BUTTON, case["esc_old"])


def predict(case, bend=None):
    """The expected order, handles, Esc button and return, from the inputs only.

    ``bend`` distorts the model; each bend must diverge somewhere.
    """
    slots = list(SLOTS)
    handles = list(case["handles"])
    order = slots + [ESC_SET]
    if bend == "order_rotated":
        slots = slots[1:] + slots[:1]
        handles = handles[1:] + handles[:1]
    if bend == "slot_dropped":
        index = slots.index(0x798BD8)
        del slots[index]
        del handles[index]
    if bend == "slot_duplicated":
        slots.append(0x798BC8)
        handles.append(case["handles"][0])
    if bend == "esc_call_skipped":
        order = slots
    if bend == "esc_first":
        order = [ESC_SET] + slots
    esc = case["tab"]
    if bend == "esc_arg_zero":
        esc = 0
    if bend == "esc_from_wrong_slot":
        esc = case["neighbor"]
    if bend == "esc_not_set":
        esc = case["esc_old"]
    if bend == "handles_offset":
        handles = handles[1:] + handles[:1]
    if bend == "handles_reversed":
        handles = handles[::-1]
    ret = case["tab"]
    if bend == "return_zero":
        ret = 0
    if bend == "return_esc_old":
        ret = case["esc_old"]
    return {"order": order, "handles": handles, "esc": esc, "ret": ret}


MUTATIONS = {
    "order_rotated": "the model runs the slots in a rotated order",
    "slot_dropped": "the model skips the slot 0x798bd8",
    "slot_duplicated": "the model sends the slot 0x798bc8 twice",
    "esc_call_skipped": "the model does not call the Esc setter",
    "esc_first": "the model calls the Esc setter before the destroys",
    "esc_arg_zero": "the model gives the Esc setter 0 instead of the tab slot's control",
    "esc_from_wrong_slot": "the Esc button comes from the slot 0x77b074",
    "esc_not_set": "DAT_007d55d0 keeps its old value",
    "handles_offset": "each slot is paired with the next slot's handle",
    "handles_reversed": "the handles run in the reverse slot order",
    "return_zero": "the function returns 0",
    "return_esc_old": "the function returns the old Esc button value",
}


def make_case(rng):
    return {
        "handles": [rng.choice([0, 1, rng.randrange(0, 0x100000000)]) for _ in SLOTS],
        "tab": rng.choice([0, rng.randrange(0, 0x100000000)]),
        "neighbor": rng.randrange(0, 0x100000000),
        "esc_old": rng.randrange(0, 0x100000000),
    }


FIXED_CASES = [
    # the eleven handles distinct, the tab slot set, no Esc button yet
    {"handles": [0x100 * (i + 1) for i in range(11)],
     "tab": 0x4242, "neighbor": 0x777, "esc_old": 0},
    # empty slots and no tab control
    {"handles": [0] * 11, "tab": 0, "neighbor": 0, "esc_old": 0},
    # a mix of empty and set slots
    {"handles": [0, 0x1234, 0, 0xDEADBEEF, 0, 7, 0, 0x9E3779B9, 0, 1, 0],
     "tab": 0x12345678, "neighbor": 0xABCD, "esc_old": 0x11},
    # a tab control of 0 over an Esc button already set
    {"handles": [0x55] * 11, "tab": 0, "neighbor": 0x66, "esc_old": 0x99},
    # the slots at 0xffffffff
    {"handles": [0xFFFFFFFF] * 11, "tab": 1, "neighbor": 2, "esc_old": 3},
    # handles of 0 and 1 only
    {"handles": [i % 2 for i in range(11)], "tab": 0xF00D, "neighbor": 0xBEEF, "esc_old": 0xFEED},
]


def observe(machine, rig, ret):
    """What the run left: the order, the handles, the Esc button and the return."""
    return {
        "order": [ESC_SET if entry[0] == "esc" else entry[1] for entry in rig.calls],
        "handles": [entry[2] for entry in rig.calls if entry[0] == "destroy"],
        "esc": machine.r32(ESC_BUTTON),
        "ret": ret,
    }


def first_diff(want, got):
    for key in want:
        if want[key] != got[key]:
            return f"{key}: the model says {want[key]!r}, the function gives {got[key]!r}"
    return None


def rig_for(machine):
    """One Rig per emulator: its two hooks are installed once."""
    rig = getattr(machine, "_chatdlg_controls_release_rig", None)
    if rig is None:
        rig = machine._chatdlg_controls_release_rig = Rig(machine, None)
    rig.reset()
    return rig


def run_case(machine, case):
    build_case(machine, case)
    rig = rig_for(machine)
    ret = machine.call(FUNC, limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise RuntimeError(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return observe(machine, rig, ret)


def check_case(machine, case):
    got = run_case(machine, case)
    want = predict(case)
    diff = first_diff(want, got)
    if diff is not None:
        raise SystemExit(f"case {case}: {diff}")


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    got = run_case(machine, case)
    want = predict(case, bend=name)
    diff = first_diff(want, got)
    if diff is not None:
        return diff
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261216)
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
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} chatdlg_controls_release")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, name, case)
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