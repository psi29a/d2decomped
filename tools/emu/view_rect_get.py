# SPDX-License-Identifier: GPL-3.0-or-later
"""The View.cpp rectangle getter FUN_00476070 of game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python view_rect_get.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00476070

`FUN_00476070` (`0x476070..0x476093`, `RET 0xc`) reads four dwords out of a
view record and hands them to four caller-owned slots:

```text
00476073  MOV EAX,[ECX + 0x4]     ; the record's first field
00476076  MOV [EDX],EAX           ; EDX is the first output
00476078  MOV EDX,[ECX + 0x8]
0047607b  MOV EAX,[EBP + 0x8]
0047607e  MOV [EAX],EDX
00476080  MOV EDX,[ECX + 0xc]
00476083  MOV EAX,[EBP + 0xc]
00476086  MOV [EAX],EDX
00476088  MOV ECX,[ECX + 0x10]
0047608b  MOV EDX,[EBP + 0x10]
0047608e  MOV [EDX],ECX
```

So it is a thiscall with the record in ECX, the first output pointer in EDX and
three more on the stack, and it copies `+4`, `+8`, `+0xc` and `+0x10` in that
order. EAX is left holding the third output pointer. Nothing reads the record's
`+0` or `+0x14` here.

Four callers: `FUN_0044c990` at `0x44c9c8` (the view of `0x7a0640`, whose
rectangle the camera point comes from), `d2d_speech_text_update` (`FUN_004a0e70`)
at `0x4a0e9c`, `FUN_00453330` at `0x453370` and `FUN_004b1c80` at `0x4b1ce4`.
chat.md's "The screen point" paragraph reads the four fields as `{0, 0, W,
H - 40}` with no side panel.

## The oracle

It lays a record out with a tag at `+0` and a sentinel at `+0x14`, four output
slots around it, runs the function and compares the four slots, EAX, the two
fields it leaves alone, ESP after the `RET 0xc` and the return address.
`--mutation-check` plants one defect at a time in the model and requires each
of them to be caught. Checks game.exe only: d2d has its own view record
(frontier-ring.md).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x476070
NAME = "view_rect_get"
FIELDS = (0x4, 0x8, 0xC, 0x10)
TAG, SENTINEL = 0x5A5A_0000, 0xA5A5_0000
PRESET = 0x1234_5678
ESP_AFTER_RET = emu.STACK + emu.STACK_SIZE - 0x1000


def _u32(value):
    return value & 0xFFFFFFFF


def _reg(machine, register):
    return _u32(machine.mu.reg_read(register))


class CaseFailure(Exception):
    """One case that does not match the model."""


def build(seed, **overrides):
    """One case: the record's five dwords and whether the slots start preset."""
    rng = random.Random(seed)
    cfg = {"tag": rng.choice((0, TAG, rng.getrandbits(32))),
           "fields": tuple(rng.getrandbits(32) for _ in FIELDS),
           "sentinel": rng.choice((0, SENTINEL, rng.getrandbits(32))),
           "preset": rng.random() < 0.5}
    cfg.update(overrides)
    return cfg


class Rig:
    """One emulator for many runs: the record and the slots are the oracle's."""

    def __init__(self, machine):
        self.machine = machine
        self.record = machine.alloc(0x40)
        self.slots = [machine.alloc(4) for _ in FIELDS]

    def run(self, cfg):
        m = self.machine
        m.w32(self.record, cfg["tag"])
        for offset, value in zip(FIELDS, cfg["fields"], strict=True):
            m.w32(self.record + offset, value)
        m.w32(self.record + 0x14, cfg["sentinel"])
        for slot in self.slots:
            m.w32(slot, PRESET if cfg["preset"] else 0)
        m.call(FUNC, self.slots[1], self.slots[2], self.slots[3],
               ecx=self.record, edx=self.slots[0], limit=10_000)
        return {"outputs": tuple(m.r32(slot) for slot in self.slots),
                "eax": _reg(m, UC_X86_REG_EAX),
                "tag": m.r32(self.record), "sentinel": m.r32(self.record + 0x14),
                "esp": _reg(m, UC_X86_REG_ESP), "eip": _reg(m, UC_X86_REG_EIP)}


def model(rig, cfg, claim=None):
    """What the function should do, from the disassembly and the case only."""
    fields = [_u32(value) for value in cfg["fields"]]
    if claim == "fields_shifted":
        fields = fields[1:] + [_u32(cfg["sentinel"])]
    if claim == "first_is_the_tag":
        fields[0] = _u32(cfg["tag"])
    if claim == "third_output_is_the_fourth":
        fields[2] = fields[3]
    if claim == "edx_output_ignored" and cfg["preset"]:
        fields[0] = PRESET
    slot = 0 if claim == "eax_is_the_first_slot" else 2
    return {"outputs": tuple(_u32(value) for value in fields),
            "eax": rig.slots[slot], "tag": _u32(cfg["tag"]),
            "sentinel": _u32(cfg["sentinel"]), "esp": ESP_AFTER_RET,
            "eip": emu.RET_MAGIC}


def verify(rig, cfg, claim=None):
    """Run one case and compare the run with the model, field by field."""
    got = rig.run(cfg)
    want = model(rig, cfg, claim)
    for key in ("outputs", "eax", "tag", "sentinel", "esp", "eip"):
        if got[key] != want[key]:
            raise CaseFailure(f"{key}: got {got[key]} want {want[key]}")


FIXED = (
    ("plain", dict(fields=(0, 0, 640, 480 - 40))),
    ("preset_slots", dict(fields=(1, 2, 3, 4), preset=True)),
    ("tag_and_sentinel", dict(tag=TAG, sentinel=SENTINEL,
                              fields=(0x11, 0x22, 0x33, 0x44))),
    ("high_fields", dict(fields=(0x8000_0000, 0xFFFF_FFFF, 1, 0))),
    ("third_is_the_wide", dict(fields=(7, 8, 0x7FFF_FFFF, 9))),
)

CLAIMS = (
    "fields_shifted",
    "first_is_the_tag",
    "third_output_is_the_fourth",
    "edx_output_ignored",
    "eax_is_the_first_slot",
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

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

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
            for index, (_label, overrides) in enumerate(FIXED):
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