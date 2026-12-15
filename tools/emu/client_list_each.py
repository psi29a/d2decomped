# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's client list walk, FUN_0052ded0.

    cd tools/emu
    (ulimit -v 8000000; timeout 600 .venv/bin/python -u client_list_each.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 0052ded0

The walk `send_message_to_clients` (FUN_0054aa40) ends in, described in
plrmsg-send-gate.md. Thiscall with the connection struct in ECX, the callback in
EDX and one stack word (`RET 4`), the packet the callback receives.

    if (!this)                                   report line 0x1578, exit -1
    if (IsBadCodePtr(callback))                  report line 0x1579, exit -1
    for (node = this->[0x88]; node; node = node->[0x4a8])
        if (node->[4] == 4) callback(node in ECX, packet in EDX)

The report is the internal-error path of runtime-support.md: `FUN_00408090`
hands back its caller's return address, `FUN_00408a60` gets the tag, that
address and the line, and `FUN_00681e09` exits. Both reports come from the same
three words, so the address is 0x52dee7 either way.

The oracle replaces the IsBadCodePtr import, the report and the exit, leaves
`FUN_00408090` native and puts a stand-in at the callback, which records the
node and the packet it is handed. Fixed cases cover the empty list, each kind,
a mixed list, both fatal lines, a null callback with nothing to call and a long
list; the 13 fixed cases leave the rest up to `--count` random. `--mutation-check`
plants defects in the model and requires each to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP, UC_X86_REG_EDI)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x52DED0
BAD_PTR = 0x6CC34C                          # the IsBadCodePtr import slot
REPORT = 0x408A60                           # the internal-error report
EXIT = 0x681E09                             # the exit; it does not come back
TAG = 0x6CC837                              # the report's first word
RETURN_WORD = 0x52DEE7                      # what FUN_00408090 hands back here
LINE_NULL, LINE_BAD = 0x1578, 0x1579
LINE_OFF = 0x157A                           # a planted wrong line
LIST_HEAD = 0x88                            # the connection struct's list head
NODE_KIND = 0x04
NODE_NEXT = 0x4A8
KIND = 4
STRUCT = 0x90                               # the bytes of the struct the body reads
NODE = 0x4B0                                # the bytes of one node
ANSWER = 0x7A7A7A7A                         # what the callback stand-in returns
KEPT = ((UC_X86_REG_EBX, 0x5150), (UC_X86_REG_ESI, 0x61626364),
        (UC_X86_REG_EDI, 0x71727374), (UC_X86_REG_EBP, 0x41424344))
CALL_LIMIT = 20000


class CaseFailure(Exception):
    pass


class FatalPath(Exception):
    """The internal-error exit was reached, which game.exe never returns from."""


class Node:
    """One list node: a kind word at +4 and the next node at +0x4a8."""

    def __init__(self, machine, kind=KIND):
        self.address = machine.alloc(NODE)
        self.kind = kind & 0xFFFFFFFF


class Case:
    """One walk: the struct, its list, the callback and the packet."""

    def __init__(self, machine, callback, nodes, this=True, packet=0x1234, bad=0,
                 decoy=None):
        self.struct = machine.alloc(STRUCT) if this else 0
        self.nodes = list(nodes)
        self.decoy = decoy
        self.bad = bad & 0xFFFFFFFF
        self.packet = packet & 0xFFFFFFFF
        self.callback = callback


class World:
    """The rig: the import, the report, the exit and the callback stand-in."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        slot = machine.r32(BAD_PTR)
        name, _ = machine.slots[slot]
        machine.slots[slot] = (name, self.on_bad)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT, self.on_exit, 0)
        self.callback = self.stand_in()

    def stand_in(self):
        """The address the walk calls its callback through."""
        machine = self.machine
        addr = emu.STUB + 16 * (len(machine.slots) + 1)
        machine.slots[addr] = ("callback", self.on_call)
        return addr

    def reset(self, case):
        """Build the struct and the list the case describes."""
        machine = self.machine
        self.events = []
        self.case = case
        if case.struct == 0:
            return
        machine.mu.mem_write(case.struct, b"\0" * STRUCT)
        machine.w32(case.struct + LIST_HEAD, case.nodes[0].address if case.nodes else 0)
        if case.decoy is not None:
            machine.w32(case.struct + LIST_HEAD - 4, case.decoy)
        for index, node in enumerate(case.nodes):
            machine.w32(node.address + NODE_KIND, node.kind)
            following = case.nodes[index + 1].address if index + 1 < len(case.nodes) else 0
            machine.w32(node.address + NODE_NEXT, following)

    def on_bad(self, machine):
        self.events.append(("bad", machine.arg(0)))
        return self.case.bad, 1

    def on_report(self, machine):
        self.events.append(("report", machine.arg(0), machine.arg(1), machine.arg(2)))
        return 0

    def on_exit(self, machine):
        self.events.append(("exit", machine.arg(0)))
        raise FatalPath("the exit ran")

    def on_call(self, machine):
        self.events.append(("call", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX)))
        return ANSWER, 0


def entry_stack():
    """The ESP machine.call starts FUN_0052ded0 at: a return word plus one word."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 8


def model(case, claim=None):
    """The recorded events and whether the exit ran, from the case alone."""
    events = []
    line = None
    if case.struct == 0:
        if claim != "null_this_tolerated":
            line = LINE_OFF if claim == "null_this_line_wrong" else LINE_NULL
    else:
        events.append(("bad", case.callback))
        bad = case.bad
        if claim == "bad_result_inverted":
            bad = 0 if bad else 1
        if bad:
            line = LINE_OFF if claim == "bad_ptr_line_wrong" else LINE_BAD
    if line is not None:
        if claim != "report_dropped":
            events.append(("report", TAG, RETURN_WORD, line))
        if claim != "exit_dropped":
            events.append(("exit", 0 if claim == "exit_value_wrong" else 0xFFFFFFFF))
        return events, True

    nodes = case.nodes
    if claim == "first_node_skipped":
        nodes = nodes[1:]
    elif claim == "call_order_reversed":
        nodes = list(reversed(nodes))
    elif claim == "head_offset_wrong" and case.decoy is not None:
        nodes = [n for n in nodes if n.address == case.decoy]
    if claim != "walk_dropped":
        wanted = KIND + 1 if claim == "type_value_wrong" else KIND
        for node in nodes:
            if claim == "type_test_dropped" or node.kind == wanted:
                target = case.struct if claim == "callback_node_wrong" else node.address
                packet = case.callback if claim == "callback_arg_wrong" else case.packet
                events.append(("call", target, packet))
    return events, False


CLAIMS = (
    "null_this_tolerated",
    "null_this_line_wrong",
    "bad_ptr_line_wrong",
    "bad_result_inverted",
    "report_dropped",
    "exit_dropped",
    "exit_value_wrong",
    "type_test_dropped",
    "type_value_wrong",
    "head_offset_wrong",
    "first_node_skipped",
    "call_order_reversed",
    "walk_dropped",
    "callback_node_wrong",
    "callback_arg_wrong",
)


def fixed_cases(machine, callback):
    """Cases: the empty list, each kind, a mixed list, both fatal lines, a long list."""
    return [
        Case(machine, callback, []),
        Case(machine, callback, [Node(machine)]),
        Case(machine, callback, [Node(machine, kind=3)]),
        Case(machine, callback, [Node(machine, kind=3), Node(machine), Node(machine, kind=5)]),
        Case(machine, callback, [Node(machine), Node(machine, kind=KIND), Node(machine, kind=0)]),
        Case(machine, callback, [Node(machine) for _ in range(8)]),
        Case(machine, callback, [], this=False),
        Case(machine, callback, [Node(machine)], this=False),
        Case(machine, callback, [], bad=1),
        Case(machine, callback, [Node(machine)], bad=1),
        Case(machine, 0, []),
        Case(machine, callback, [Node(machine, kind=7)], packet=0xFFFFFFFF),
        Case(machine, callback, [Node(machine), Node(machine)], decoy=1),
    ]


def random_cases(rng, machine, count, callback):
    cases = []
    for _ in range(count):
        nodes = [Node(machine, rng.choice((0, 1, 4, 4, 5, rng.getrandbits(32))))
                 for _ in range(rng.randrange(0, 6))]
        decoy = rng.randrange(len(nodes)) if nodes and rng.random() < 0.3 else None
        cases.append(Case(machine, callback, nodes, this=rng.random() < 0.9,
                          packet=rng.getrandbits(32), decoy=decoy,
                          bad=rng.choice((0, 0, 0, 1))))
    return cases


def describe(case):
    kinds = ",".join(str(n.kind) for n in case.nodes)
    return (f"this={case.struct:#x} nodes=[{kinds}] decoy={case.decoy} "
            f"callback={case.callback:#x} packet={case.packet:#x} bad={case.bad:#x}")


def verify(machine, world, case, claim=None):
    """One real walk against the model, or against a bent model when claimed."""
    world.reset(case)
    sp = entry_stack()
    events, want_fatal = model(case, claim)
    fatal = False
    try:
        machine.call(ADDR, case.packet, ecx=case.struct, edx=case.callback,
                     limit=CALL_LIMIT,
                     regs={"ebx": KEPT[0][1], "esi": KEPT[1][1],
                           "edi": KEPT[2][1], "ebp": KEPT[3][1]})
    except FatalPath:
        fatal = True
    diffs = []
    if world.events != events:
        diffs.append(f"the events were {world.events}, the model wants {events}")
    if fatal != want_fatal:
        diffs.append(f"the exit ran {fatal}, the model wants {want_fatal}")
    if not fatal:
        left = machine.mu.reg_read(UC_X86_REG_ESP)
        if left != sp + 8:
            diffs.append(f"ESP left at {left:#x}, the model wants {sp + 8:#x}")
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
        for register, want_value in KEPT:
            if machine.mu.reg_read(register) != want_value:
                diffs.append(f"register {register:#x} moved (wanted {want_value:#x})")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--count", type=int, default=32)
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
    world = World(machine)
    cases = fixed_cases(machine, world.callback)
    cases += random_cases(random.Random(args.seed), machine,
                          max(0, args.count - len(cases)), world.callback)
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_0052ded0 client_list_each")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_0052ded0.{claim}")
            print(f"caught FUN_0052ded0.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()