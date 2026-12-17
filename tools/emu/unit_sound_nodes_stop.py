# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004caa10 (unit_sound_nodes_stop) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_sound_nodes_stop.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004caa10

FUN_004caa10 takes the unit in ECX and answers with a plain RET. A null unit is
fatal (message id 0xc2c), which this oracle does not exercise. With a unit it walks
the linked list at unit + 0x78 (the unit's active-sound-node list; next pointer at
node + 4, node data at node + 0). For each node it resolves the data through
FUN_004b9ca0, gates the resolved value through FUN_004818f0, and when the gate is
non-zero calls FUN_004ba790(data, unit, 0), the stop-sound entry point. The walk
ends when the next pointer is zero.

The three callees touch globals this oracle does not model, so they are hooked:
resolve returns a per-case value for the node data, gate returns a per-case value
for the resolved value, and stop logs its arguments. The list walk, the gating
branch and the stop call run against the real function. The observable is the
ordered log of resolve, gate and stop calls.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4CAA10               # the stop-walk itself
RESOLVE = 0x4B9CA0            # FUN_004b9ca0: node data -> resolved slot (hooked)
GATE = 0x4818F0               # FUN_004818f0: resolved -> gate byte (hooked)
STOP = 0x4BA790               # FUN_004ba790: stop-sound entry (hooked, RET 4)
UNIT_BLOCK = 0x90
NODE_BLOCK = 0x10
LIMIT = 2000


class Rig:
    """One case: the hook handlers and the call log."""

    def __init__(self, machine, case):
        self.log = []
        self.resolve_map = {node["data"]: node["resolved"] for node in case["nodes"]}
        self.gate_map = {node["resolved"]: node["gate"] for node in case["nodes"]}
        machine.hook(RESOLVE, self.on_resolve, 0)
        machine.hook(GATE, self.on_gate, 0)
        machine.hook(STOP, self.on_stop, 1)

    def reset(self, case):
        self.log = []
        self.resolve_map = {node["data"]: node["resolved"] for node in case["nodes"]}
        self.gate_map = {node["resolved"]: node["gate"] for node in case["nodes"]}

    def on_resolve(self, e):
        data = e.mu.reg_read(UC_X86_REG_ECX)
        resolved = self.resolve_map[data]
        self.log.append(("resolve", data, resolved))
        return resolved

    def on_gate(self, e):
        resolved = e.mu.reg_read(UC_X86_REG_ECX)
        gate = self.gate_map[resolved]
        self.log.append(("gate", resolved, gate))
        return gate

    def on_stop(self, e):
        data = e.mu.reg_read(UC_X86_REG_ECX)
        unit = e.mu.reg_read(UC_X86_REG_EDX)
        pushed = e.r32(e.mu.reg_read(UC_X86_REG_ESP) + 4)
        self.log.append(("stop", data, unit, pushed))
        return 0


def build_case(machine, case):
    """Lay out the unit and its node chain; return the unit address."""
    unit = machine.alloc(UNIT_BLOCK)
    machine.mu.mem_write(unit, bytes(UNIT_BLOCK))
    head = 0
    prev = None
    for node in case["nodes"]:
        block = machine.alloc(NODE_BLOCK)
        machine.mu.mem_write(block, bytes(NODE_BLOCK))
        machine.w32(block + 0x0, node["data"])
        if prev is not None:
            machine.w32(prev + 0x4, block)
        else:
            head = block
        prev = block
    machine.w32(unit + 0x78, head)
    case["unit"] = unit
    return unit


def predict(case):
    """The expected call log, from inputs only."""
    log = []
    for node in case["nodes"]:
        data, resolved, gate = node["data"], node["resolved"], node["gate"]
        log.append(("resolve", data, resolved))
        log.append(("gate", resolved, gate))
        if gate != 0:
            log.append(("stop", data, case["unit"], 0))
    return log


def mutated_predict(name, case):
    """What a bent model would log; each bend must diverge somewhere."""
    log = []
    for node in case["nodes"]:
        data, resolved, gate = node["data"], node["resolved"], node["gate"]
        log.append(("resolve", data, resolved))
        log.append(("gate", resolved, gate))
        if name == "gate_inverted":
            stop = gate == 0
        elif name == "stop_skipped":
            stop = False
        elif name == "always_stop":
            stop = True
        elif name == "gate_equals_one_only":
            stop = gate == 1
        else:
            stop = gate != 0
        if stop:
            if name == "stop_args_swapped":
                log.append(("stop", case["unit"], data, 0))
            else:
                log.append(("stop", data, case["unit"], 0))
        if name == "walk_stops_at_first_node":
            break
    return log


MUTATIONS = {
    "gate_inverted": "the stop fires when the gate is zero",
    "stop_skipped": "the stop is not called",
    "always_stop": "each node is stopped whatever the gate",
    "walk_stops_at_first_node": "only the first node is processed",
    "stop_args_swapped": "the stop receives the unit and data the wrong way round",
    "gate_equals_one_only": "the stop needs the gate to be exactly 1",
}


def make_case(rng):
    count = rng.randint(0, 4)
    nodes = []
    for index in range(count):
        nodes.append({
            "data": 0x100 + index * 0x40,
            "resolved": 0x5000 + index * 0x40,
            "gate": rng.choice([0, 1, 2]),
        })
    return {"nodes": nodes}


FIXED_CASES = [
    {"nodes": [{"data": 0x100, "resolved": 0x5000, "gate": 1}]},                 # one gated on
    {"nodes": [{"data": 0x100, "resolved": 0x5000, "gate": 0}]},                 # one gated off
    {"nodes": [{"data": 0x100, "resolved": 0x5000, "gate": 2}]},                 # gate above one
    {"nodes": [{"data": 0x100, "resolved": 0x5000, "gate": 0},
               {"data": 0x140, "resolved": 0x5040, "gate": 1}]},                 # off then on
    {"nodes": [{"data": 0x100, "resolved": 0x5000, "gate": 1},
               {"data": 0x140, "resolved": 0x5040, "gate": 2}]},                 # on then above one
    {"nodes": []},                                                               # empty list
    {"nodes": [{"data": 0x100, "resolved": 0x5000, "gate": 2},
               {"data": 0x140, "resolved": 0x5040, "gate": 0},
               {"data": 0x180, "resolved": 0x5080, "gate": 1}]},                 # mixed three
]


def rig_for(machine, case):
    """One Rig per emulator: its three hooks are installed once."""
    rig = getattr(machine, "_unit_sound_nodes_stop_rig", None)
    if rig is None:
        rig = machine._unit_sound_nodes_stop_rig = Rig(machine, case)
    rig.reset(case)
    return rig


def check_case(machine, case):
    build_case(machine, case)
    want = predict(case)
    rig = rig_for(machine, case)
    machine.call(FUNC, ecx=case["unit"], limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    got = list(rig.log)
    if got != want:
        raise SystemExit(f"case {case}: log is {got}, the model says {want}")


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    build_case(machine, case)
    bent = mutated_predict(name, case)
    rig = rig_for(machine, case)
    machine.call(FUNC, ecx=case["unit"], limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    got = list(rig.log)
    if got == bent:
        return None
    return f"the real run logged {got}, the bent model says {bent}"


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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} unit_sound_nodes_stop")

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