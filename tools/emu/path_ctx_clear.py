# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's path-context clear, FUN_005a61f0.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u path_ctx_clear.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 005a61f0

FUN_005a61f0 (`path_ctx_clear`) is a thiscall on a unit (ECX) with a plain `RET`. It
clears the three fields of the unit's path context — the type at +0x18, the pace
percent at +0x1c and the step count at +0x20 (monster-ai.md:276 reads those three as
the path ctx the pace helpers write and FUN_005a63f0 takes back) — and returns the
context pointer. monster-ai.md:275 lists its caller FUN_005deb60, which runs it when a
move of mode 0xf meets state 0x3c.

Two gates stand in front: the unit's type word (+0x00) has to be 1 (a monster,
structs.tsv unit row) and its data pointer (+0x14) has to be non-null. A gate that
fails stores through a null base — EAX is 0 there, so the writes land at 0x18..0x20 —
which is an access violation in the shipped binary. The oracle maps a page at 0 so
those three writes are observable instead of fatal.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5A61F0
UNIT_TYPE = 0x0
UNIT_DATA = 0x14
DATA_CTX = 0x2C
DATA_ALT = 0x30
F_TYPE, F_PCT, F_STEPS = 0x18, 0x1C, 0x20
PLANTED = 0x2C                 # the word a null data pointer would read at +0x2c
BLOCK = 0x40
MONSTER = 1


class CaseFailure(Exception):
    pass


class Case:
    """One unit: its type word, whether it has data, and the junk the blocks hold."""

    def __init__(self, rng, unit_type=MONSTER, has_data=True):
        self.unit_type = unit_type
        self.has_data = has_data
        self.junk = bytes(rng.randrange(1, 256) for _ in range(BLOCK))


class Scene:
    def __init__(self, machine, case):
        self.machine = machine
        self.unit = machine.alloc(BLOCK)
        self.data = machine.alloc(BLOCK)
        self.ctx = machine.alloc(BLOCK)
        self.alt = machine.alloc(BLOCK)
        for block in (self.unit, self.data, self.ctx, self.alt):
            machine.mu.mem_write(block, case.junk)
        machine.w32(self.unit + UNIT_TYPE, case.unit_type)
        machine.w32(self.unit + UNIT_DATA, self.data if case.has_data else 0)
        machine.w32(self.data + DATA_CTX, self.ctx)
        machine.w32(self.data + DATA_ALT, self.alt)
        machine.w32(PLANTED, self.ctx)
        self.before = {name: machine.read(getattr(self, name), BLOCK)
                       for name in ("unit", "data", "ctx", "alt")}

    def image(self, target):
        return self.machine.read(target, BLOCK) if target else self.machine.read(0, BLOCK)


def model(case, scene, claim=None):
    """The pointer the call returns and the pointer whose three fields it writes."""
    if case.unit_type != MONSTER:
        target = scene.data if claim == "type_gate_dropped" else 0
    elif not case.has_data:
        target = scene.ctx if claim == "data_gate_dropped" else 0
    else:
        target = scene.alt if claim == "ctx_offset_wrong" else scene.ctx
    returned = 0 if claim == "returns_null" else target
    writes = {F_TYPE: "keep" if claim == "type_store_dropped" else "zero",
              F_PCT: "keep" if claim == "pct_store_dropped" else "zero"}
    writes[F_STEPS] = "word" if claim == "steps_word_store" else "byte"
    return returned, target, writes


def describe(case, scene):
    return (f"type {case.unit_type} data {scene.data:#x} (has data {case.has_data}) "
            f"ctx {scene.ctx:#x}")


def verify(machine, scene, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    returned, target, writes = model(case, scene, claim)
    before = scene.image(target)
    got = machine.call(ADDR, ecx=scene.unit)
    if got != returned:
        raise CaseFailure(f"{describe(case, scene)}: returns {got:#x}, model wants {returned:#x}")
    after = scene.image(target)
    for offset in (F_TYPE, F_PCT):
        kind = writes[offset]
        want = 0 if kind != "keep" else int.from_bytes(before[offset:offset + 4], "little")
        if int.from_bytes(after[offset:offset + 4], "little") != want:
            raise CaseFailure(f"{describe(case, scene)}: the word at {target:#x}+{offset:#x} is "
                              f"{int.from_bytes(after[offset:offset + 4], 'little'):#x}, "
                              f"model wants {want:#x}")
    if writes[F_STEPS] == "word":
        want_steps = bytes(4)
    else:
        want_steps = b"\x00" + before[F_STEPS + 1:F_STEPS + 4]
    if after[F_STEPS:F_STEPS + 4] != want_steps:
        raise CaseFailure(f"{describe(case, scene)}: the bytes at {target:#x}+{F_STEPS:#x} are "
                          f"{after[F_STEPS:F_STEPS + 4].hex()}, model wants "
                          f"{want_steps.hex()}")
    for name in ("unit", "data", "ctx", "alt"):
        block = getattr(scene, name)
        if block == target or (target == 0 and block < BLOCK):
            continue
        if machine.read(block, BLOCK) != scene.before[name]:
            raise CaseFailure(f"{describe(case, scene)}: the {name} block moved")
    return got


CLAIMS = (
    "type_gate_dropped",
    "data_gate_dropped",
    "ctx_offset_wrong",
    "type_store_dropped",
    "pct_store_dropped",
    "steps_word_store",
    "returns_null",
)

FIXED = (
    Case(random.Random(1)),                                   # a monster with data
    Case(random.Random(2), unit_type=0),                      # a player
    Case(random.Random(3), unit_type=2),                      # an object
    Case(random.Random(4), unit_type=3),                      # a missile
    Case(random.Random(5), unit_type=5),                      # a warp
    Case(random.Random(6), has_data=False),                   # a monster without data
)


def build(rng):
    """A random unit: a type from the table, data or no data, junk in the blocks."""
    return Case(rng, rng.choice((0, 1, 2, 3, 4, 5)), rng.choice((True, True, False)))


def main():
    parser = argparse.ArgumentParser(description="the path context clear")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", default=20261214, type=int)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    machine.mu.mem_map(0, 0x1000, 7)          # the guard path stores through a null base

    made = 0
    for case in FIXED:
        scene = Scene(machine, case)
        try:
            verify(machine, scene, case)
        except CaseFailure as err:
            raise SystemExit(f"fixed case failed: {err}") from None
        made += 1
    rng = random.Random(args.seed)
    while made < args.count:
        case = build(rng)
        scene = Scene(machine, case)
        try:
            verify(machine, scene, case)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {args.seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005a61f0 path_ctx_clear")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            note = ""
            for probe in range(len(FIXED) + 20):
                case = FIXED[probe % len(FIXED)] if probe < len(FIXED) else build(rng)
                scene = Scene(machine, case)
                try:
                    verify(machine, scene, case, claim)
                except CaseFailure as err:
                    caught = True
                    note = str(err)
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005a61f0.{claim} — {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()