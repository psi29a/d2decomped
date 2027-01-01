# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004f6450 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python renderer_unit_cel.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004f6450

`FUN_004f6450` (`0x4f6450..0x4f647d`, 46 bytes) is the thunk of video-driver
slot `+0x80`, the unit's cel (video-drivers.md; the two call sites are in the
unit draw `FUN_00470ec0`, at 0x471308 and 0x47136c).  It takes seven stack
dwords and `ret 0x1c`:

    EAX = a7; ECX = a6; EDX = a5; PUSH EAX
    EAX = a4; PUSH ECX; ECX = a3; PUSH EDX
    EDX = a2; PUSH EAX
    EAX = [0x7c8cc0]; EAX = [EAX+0x80]      ; the driver table, slot +0x80
    PUSH ECX; ECX = a1; CALL EAX            ; RET 0x14: five dwords, the driver cleans
    POP EBP; RET 0x1c

So the driver sees `this` = a1 in `ECX`, a2 in `EDX` and five stack dwords in
the order a3, a4, a5, a6, a7 — the pushes run a7 down to a3, so a3 lands lowest
and is the first stack argument.  The thunk cleans the seven dwords of its own
frame, and the driver's EAX is what comes back.

The driver table at `0x7c8cc0` is replaced with a synthetic one whose slot
`+0x80` and neighbour `+0x84` point at two ordinary game.exe functions hooked
with `nstack = 5`, so they stand in for driver entries: they record the
registers and the five dwords and pop them.  The observables of a case are those
events, EAX, EIP and the ESP after the `ret`.  `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4F6450
NAME = "renderer_unit_cel"
DRIVER_TABLE = 0x7C8CC0
SLOT, NEXT_SLOT = 0x80, 0x84
# Two ordinary game.exe functions stand in for the driver's entries; the hooks
# record what the thunk handed them and pop the five stack arguments.
STAND_IN, NEXT_STAND_IN = 0x408090, 0x408A60
STACK_ARGS = 5
ANSWER = 0x5151_1234
ESP_AFTER_RET = emu.STACK + emu.STACK_SIZE - 0x1000


def _u32(value):
    return value & 0xFFFFFFFF


def _reg(machine, register):
    return _u32(machine.mu.reg_read(register))


class CaseFailure(Exception):
    """One case that does not match the model."""


def build(seed, **overrides):
    """One case: the thunk's seven arguments and the driver's answer."""
    rng = random.Random(seed)
    cfg = {"args": tuple(rng.getrandbits(32) for _ in range(7)),
           "answer": rng.choice((ANSWER, 0, rng.getrandbits(32)))}
    cfg.update(overrides)
    return cfg


class Rig:
    """One emulator for many runs: a synthetic driver table and two stand-ins."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.answer = 0
        self.table = machine.alloc(0x200)
        machine.w32(DRIVER_TABLE, self.table)
        machine.hook(STAND_IN, self.slot, STACK_ARGS)
        machine.hook(NEXT_STAND_IN, self.next_slot, STACK_ARGS)

    def slot(self, machine):
        self.events.append(("slot", _reg(machine, UC_X86_REG_ECX),
                            _reg(machine, UC_X86_REG_EDX),
                            machine.arg(0), machine.arg(1), machine.arg(2),
                            machine.arg(3), machine.arg(4)))
        return self.answer

    def next_slot(self, machine):
        self.events.append(("next", _reg(machine, UC_X86_REG_ECX),
                            _reg(machine, UC_X86_REG_EDX),
                            machine.arg(0), machine.arg(1), machine.arg(2),
                            machine.arg(3), machine.arg(4)))
        return self.answer

    def run(self, cfg):
        machine = self.machine
        self.events = []
        self.answer = cfg["answer"]
        machine.w32(self.table + SLOT, STAND_IN)
        machine.w32(self.table + NEXT_SLOT, NEXT_STAND_IN)
        machine.call(FUNC, *cfg["args"], limit=10_000)
        return {"events": list(self.events), "eax": _reg(machine, UC_X86_REG_EAX),
                "esp": _reg(machine, UC_X86_REG_ESP),
                "eip": _reg(machine, UC_X86_REG_EIP)}


def model(cfg, claim=None):
    """What the thunk should do, from the disassembly and the case only."""
    a, b, c, d, e, f, g = (_u32(value) for value in cfg["args"])
    if claim == "first_arg_is_edx":
        first, second = b, b
    elif claim == "second_arg_is_ecx":
        first, second = a, a
    else:
        first, second = a, b
    stack = (c, d, e, f, g)
    if claim == "stack_order_reversed":
        stack = (g, f, e, d, c)
    elif claim == "third_arg_duplicated":
        stack = (b, d, e, f, g)
    name = "next" if claim == "slot_offset_is_wrong" else "slot"
    eax = 0 if claim == "slot_return_dropped" else _u32(cfg["answer"])
    esp = ESP_AFTER_RET - 4 if claim == "cleanup_off_by_four" else ESP_AFTER_RET
    return {"events": [(name, first, second) + stack], "eax": eax, "esp": esp,
            "eip": emu.RET_MAGIC}


def verify(rig, cfg, claim=None):
    """Run one case and compare the run with the model, field by field."""
    got = rig.run(cfg)
    want = model(cfg, claim)
    for key in ("events", "eax", "esp", "eip"):
        if got[key] != want[key]:
            raise CaseFailure(f"{key}: got {got[key]} want {want[key]}")


FIXED = (
    ("plain", dict(args=(1, 2, 3, 4, 5, 6, 7))),
    ("nulls", dict(args=(0, 0, 0, 0, 0, 0, 0))),
    ("high_bits", dict(args=(0x8000_0000, 0xFFFF_FFFF, 0x7FFF_FFFF, 1, 0, 2, 3))),
    ("answer_zero", dict(args=(9, 8, 7, 6, 5, 4, 3), answer=0)),
    ("point_like", dict(args=(0x40, 0x30, 0x100, 0x80, 0x1, 0x2, 0x0))),
    ("two_of_a_kind", dict(args=(0xABCD, 0xABCD, 0, 0xABCD, 1, 1, 2))),
)

CLAIMS = (
    "first_arg_is_edx",
    "second_arg_is_ecx",
    "stack_order_reversed",
    "third_arg_duplicated",
    "slot_offset_is_wrong",
    "slot_return_dropped",
    "cleanup_off_by_four",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--count", type=int, default=48)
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

    rig = Rig(emu.Emu(str(exe)))

    made = 0
    for name, overrides in FIXED:
        cfg = build(args.seed + made, **overrides)
        try:
            verify(rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(args.seed + made)
        try:
            verify(rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            for index, (_name, overrides) in enumerate(FIXED):
                cfg = build(args.seed + 900000 + index, **overrides)
                try:
                    verify(rig, cfg, claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 60:
                cfg = build(args.seed + 9000 + probe)
                try:
                    verify(rig, cfg, claim)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()