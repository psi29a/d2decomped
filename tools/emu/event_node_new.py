# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00540df0 (event_node_new) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python event_node_new.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00540df0

FUN_00540df0 takes ECX game and EAX unit. It fetches a 0x30 event node from
the event list manager at game +0xb8 through FUN_00540c30 (the fetch zeroes
the node and grows a new block through FUN_00540bb0 when none has a free
node), then initialises the node: +0x8 = unit, +0x24 = the unit's current
event node (the null-safe getter FUN_00553980 reads unit +0xdc), that node's
+0x28 points back at the new node, +0x28 = 0, and the null-safe setter
FUN_00553970 stores the new node at unit +0xdc. +0x10 takes the unit's class
field (unit +0) or 6 for a null unit; +0xc takes the unit's frame field
(unit +0xc) or -1 for a null unit; the word at +2 has bits 1 and 2 cleared.
It returns the node.

The oracle hooks the fetch FUN_00540c30 (a stdcall with RET 4: game on the
stack, the manager in EAX): it logs [game, manager] and hands back a
pre-zeroed node. The getter/setter pair runs for real, since both are
null-safe. The oracle compares the fetch log, the returned node, the 0x30
node bytes, unit +0xdc and the old node's +0x28 back-pointer.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x540df0               # event_node_new itself
FETCH = 0x540c30              # the node fetch, a stdcall with RET 4
NODE_BLOCK = 0x30
GAME_BLOCK = 0xC0             # covers +0xb8, the manager slot
UNIT_BLOCK = 0xF0             # covers +0xdc, the unit's current event node
OLD_BLOCK = 0x30
LIMIT = 2000


class Rig:
    """One case: the fetch hook and its log."""

    def __init__(self, machine, node):
        self.log = []
        self.node = node
        machine.hook(FETCH, self.on_fetch, 1)

    def on_fetch(self, e):
        sp = e.mu.reg_read(UC_X86_REG_ESP)
        self.log.append([e.r32(sp + 4), e.mu.reg_read(UC_X86_REG_EAX)])
        return self.node


def build_case(machine, case):
    """Lay out the node, the game block, the unit and its old event node."""
    node = machine.alloc(NODE_BLOCK)          # alloc zeroes
    game = machine.alloc(GAME_BLOCK)
    machine.w32(game + 0xb8, case["manager"])
    # the old node comes from unit +0xdc, so a null unit has none
    old = machine.alloc(OLD_BLOCK) if (case["want_old"] and not case["unit_null"]) else 0
    unit = 0
    if not case["unit_null"]:
        unit = machine.alloc(UNIT_BLOCK)
        machine.w32(unit + 0x0, case["u_class"])
        machine.w32(unit + 0xC, case["u_frame"])
        if old:
            machine.w32(unit + 0xDC, old)
    case["node"] = node
    case["game"] = game
    case["unit"] = unit
    case["old"] = old


def predict(case):
    """The expected (fetch log, node block, unit +0xdc, old +0x28), from inputs only."""
    log = [[case["game"], case["manager"]]]
    node = bytearray(NODE_BLOCK)
    node[0x2:0x4] = struct.pack("<H", 0 & 0xFFFD)   # the fetch zeroes the node, so the mask is a no-op
    node[0x8:0xC] = struct.pack("<I", case["unit"])
    old = case["old"]
    node[0xC:0x10] = struct.pack("<I", 0xFFFFFFFF if case["unit_null"] else case["u_frame"])
    node[0x10:0x14] = struct.pack("<I", 6 if case["unit_null"] else case["u_class"])
    node[0x24:0x28] = struct.pack("<I", old)
    if case["unit_null"]:
        return log, bytes(node), None, None
    return log, bytes(node), case["node"], (case["node"] if old else None)


def mutated_predict(name, case):
    """What a bent model would produce; each bend must diverge somewhere."""
    log, node_b, unit_dc, old28 = predict(case)
    node = bytearray(node_b)
    if name == "fetch_arg_wrong":
        log = [[case["node"], case["manager"]]]
    elif name == "class_field_wrong":
        if not case["unit_null"]:
            node[0x10:0x14] = struct.pack("<I", (case["u_class"] + 1) & 0xFFFFFFFF)
    elif name == "null_unit_class_zero":
        if case["unit_null"]:
            node[0x10:0x14] = struct.pack("<I", 0)
    elif name == "frame_field_wrong":
        if case["unit_null"]:
            node[0xC:0x10] = struct.pack("<I", 0)
        else:
            node[0xC:0x10] = struct.pack("<I", (case["u_frame"] + 1) & 0xFFFFFFFF)
    elif name == "unit_field_not_set":
        node[0x8:0xC] = struct.pack("<I", 0)
    elif name == "unit_link_skipped":
        unit_dc = case["old"]
    elif name == "old_forward_link_skipped":
        old28 = 0
    return log, bytes(node), unit_dc, old28


MUTATIONS = {
    "fetch_arg_wrong": "the fetch is called with the node block instead of the game block",
    "class_field_wrong": "the class field at +0x10 takes the unit class field plus one",
    "null_unit_class_zero": "a null unit still writes 0 as the class field at +0x10",
    "frame_field_wrong": "the frame field at +0xc takes the unit frame field plus one, or 0 for a null unit",
    "unit_field_not_set": "the node field +0x8 is left 0 instead of taking the unit",
    "unit_link_skipped": "the unit's +0xdc is left pointing at the old node instead of the new one",
    "old_forward_link_skipped": "the old node's +0x28 back-pointer is left 0 instead of the new node",
}


def make_case(rng):
    return {
        "unit_null": rng.random() < 0.25,
        "u_class": rng.randrange(1 << 32),
        "u_frame": rng.randrange(1 << 32),
        "want_old": rng.random() < 0.5,
        "manager": rng.randrange(1 << 32),
    }


FIXED_CASES = [
    # a unit with class 3 and frame 0x1234, and an old event node
    {"unit_null": False, "u_class": 3, "u_frame": 0x1234, "want_old": True, "manager": 0x5A5A},
    # a unit with class 0 and frame 0, no old node
    {"unit_null": False, "u_class": 0, "u_frame": 0, "want_old": False, "manager": 0},
    # a null unit: class 6 and frame -1, no old node
    {"unit_null": True, "u_class": 0, "u_frame": 0, "want_old": False, "manager": 7},
    # a unit with both fields 0xFFFFFFFF and an old node
    {"unit_null": False, "u_class": 0xFFFFFFFF, "u_frame": 0xFFFFFFFF, "want_old": True, "manager": 0x12345678},
    # a unit with class 6 and frame 0 and an old node
    {"unit_null": False, "u_class": 6, "u_frame": 0, "want_old": True, "manager": 3},
]


def node_diff(got, want):
    off = next((i for i, (a, b) in enumerate(zip(got, want, strict=True)) if a != b), -1)
    return f"node byte +{off:#x} is {got[off]:#02x}, the model says {want[off]:#02x}"


def check_case(machine, case):
    build_case(machine, case)
    want_log, want_node, want_unit_dc, want_old28 = predict(case)
    rig = Rig(machine, case["node"])
    got_ret = machine.call(FUNC, ecx=case["game"], regs={"eax": case["unit"]}, limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    got_log = list(rig.log)
    got_node = bytes(machine.mu.mem_read(case["node"], NODE_BLOCK))
    if got_log != want_log:
        raise SystemExit(f"case {case}: fetch log {got_log}, the model says {want_log}")
    if got_ret != case["node"]:
        raise SystemExit(f"case {case}: return {got_ret:#x}, the node is {case['node']:#x}")
    if got_node != want_node:
        raise SystemExit(f"case {case}: {node_diff(got_node, want_node)}")
    if case["unit"] and machine.r32(case["unit"] + 0xDC) != want_unit_dc:
        raise SystemExit(f"case {case}: unit +0xdc is {machine.r32(case['unit'] + 0xDC):#x}, "
                         f"the model says {want_unit_dc:#x}")
    if case["old"] and machine.r32(case["old"] + 0x28) != want_old28:
        raise SystemExit(f"case {case}: old +0x28 is {machine.r32(case['old'] + 0x28):#x}, "
                         f"the model says {want_old28:#x}")


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    build_case(machine, case)
    bent_log, bent_node, bent_unit_dc, bent_old28 = mutated_predict(name, case)
    rig = Rig(machine, case["node"])
    got_ret = machine.call(FUNC, ecx=case["game"], regs={"eax": case["unit"]}, limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    got_log = list(rig.log)
    got_node = bytes(machine.mu.mem_read(case["node"], NODE_BLOCK))
    if got_log != bent_log:
        return f"the real run logged {got_log}, the bent model says {bent_log}"
    if got_ret != case["node"]:
        return f"the real return is {got_ret:#x}, the bent model expects the node {case['node']:#x}"
    if got_node != bent_node:
        return node_diff(got_node, bent_node)
    if case["unit"] and machine.r32(case["unit"] + 0xDC) != bent_unit_dc:
        return (f"the real unit +0xdc is {machine.r32(case['unit'] + 0xDC):#x}, "
                f"the bent model says {bent_unit_dc:#x}")
    if case["old"] and machine.r32(case["old"] + 0x28) != bent_old28:
        return (f"the real old +0x28 is {machine.r32(case['old'] + 0x28):#x}, "
                f"the bent model says {bent_old28:#x}")
    return None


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
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} event_node_new")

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