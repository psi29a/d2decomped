# SPDX-License-Identifier: GPL-3.0-or-later
"""The driver thunk FUN_004f6510 of game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python renderer_cel_clipped.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004f6510

`FUN_004f6510` (`0x4f6510..0x4f6533`, `RET 0x14`) is the video driver's slot
`+0x98`, "a cel inside a clip rectangle" (video-drivers.md's table, the GDI
implementation `0x512250`), which the automap reaches through this thunk. The
thunk takes five dwords and forwards them:

```text
004f6513  MOV EAX,[EBP + 0x18]    ; the fifth argument
004f6516  MOV ECX,[EBP + 0x14]    ; the fourth
004f6519  MOV EDX,[EBP + 0x10]    ; the third
004f651c  PUSH EAX
004f651d  MOV EAX,[0x007c8cc0]    ; the driver table
004f6522  MOV EAX,[EAX + 0x98]    ; this slot
004f6528  PUSH ECX
004f6529  MOV ECX,[EBP + 0x8]     ; the first argument
004f652c  PUSH EDX
004f6530  CALL EAX
004f6532  POP EBP
004f6533  RET 0x14
```

So the driver sees the first argument in ECX, the second in EDX and the other
three on the stack in their original order, cleans them itself (the thunk's own
`RET 0x14` covers only its five), and whatever the driver leaves in EAX comes
back. The neighbouring thunks `FUN_004f5d60` and `FUN_004f5d90` guard a null
driver table; this one has no such test.

## The oracle

It points `DAT_007C8CC0` at a synthetic table of its own, puts a hooked stand-in
in the slot `+0x98` and another in `+0x9c`, runs the thunk over random argument
sets, and compares the recorded call (ECX, EDX and the three stack dwords), EAX,
ESP after the `RET 0x14` and the return address. `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught. Checks
game.exe only: d2d draws cels through its own renderer (video-drivers.md).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4F6510
NAME = "renderer_cel_clipped"
DRIVER_TABLE = 0x7C8CC0
SLOT, NEXT_SLOT = 0x98, 0x9C
# Two ordinary game.exe functions stand in for the driver's entries; the hooks
# record what the thunk handed them and pop the three stack arguments.
STAND_IN, NEXT_STAND_IN = 0x408090, 0x408A60
STACK_ARGS = 3
ANSWER = 0x5151_1234
ESP_AFTER_RET = emu.STACK + emu.STACK_SIZE - 0x1000


def _u32(value):
    return value & 0xFFFFFFFF


def _reg(machine, register):
    return _u32(machine.mu.reg_read(register))


class CaseFailure(Exception):
    """One case that does not match the model."""


def build(seed, **overrides):
    """One case: the thunk's five arguments and the driver's answer."""
    rng = random.Random(seed)
    cfg = {"args": tuple(rng.getrandbits(32) for _ in range(5)),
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
        machine.w32(self.table + SLOT, STAND_IN)
        machine.w32(self.table + NEXT_SLOT, NEXT_STAND_IN)
        machine.hook(STAND_IN, self.slot, STACK_ARGS)
        machine.hook(NEXT_STAND_IN, self.next_slot, STACK_ARGS)

    def slot(self, machine):
        self.events.append(("slot", _reg(machine, UC_X86_REG_ECX),
                            _reg(machine, UC_X86_REG_EDX),
                            machine.arg(0), machine.arg(1), machine.arg(2)))
        return self.answer

    def next_slot(self, machine):
        self.events.append(("next", _reg(machine, UC_X86_REG_ECX),
                            _reg(machine, UC_X86_REG_EDX),
                            machine.arg(0), machine.arg(1), machine.arg(2)))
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
    a, b, c, d, e = (_u32(value) for value in cfg["args"])
    if claim == "first_arg_is_edx":
        first, second = b, b
    elif claim == "second_arg_is_ecx":
        first, second = a, a
    else:
        first, second = a, b
    stack = (c, d, e)
    if claim == "stack_order_reversed":
        stack = (e, d, c)
    name = "next" if claim == "slot_offset_is_wrong" else "slot"
    eax = 0 if claim == "slot_return_dropped" else _u32(cfg["answer"])
    return {"events": [(name, first, second) + tuple(stack)], "eax": eax,
            "esp": ESP_AFTER_RET, "eip": emu.RET_MAGIC}


def verify(rig, cfg, claim=None):
    """Run one case and compare the run with the model, field by field."""
    got = rig.run(cfg)
    want = model(cfg, claim)
    for key in ("events", "eax", "esp", "eip"):
        if got[key] != want[key]:
            raise CaseFailure(f"{key}: got {got[key]} want {want[key]}")


FIXED = (
    ("plain", dict(args=(1, 2, 3, 4, 5))),
    ("nulls", dict(args=(0, 0, 0, 0, 0))),
    ("high_bits", dict(args=(0x8000_0000, 0xFFFF_FFFF, 0x7FFF_FFFF, 1, 0))),
    ("answer_zero", dict(args=(9, 8, 7, 6, 5), answer=0)),
    ("rect_like", dict(args=(0x40, 0x30, 0x100, 0x80, 0x1))),
)

CLAIMS = (
    "first_arg_is_edx",
    "second_arg_is_ecx",
    "stack_order_reversed",
    "slot_offset_is_wrong",
    "slot_return_dropped",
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