# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00548a80 (units_other_act) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python units_other_act.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00548a80

FUN_00548a80 answers whether two units live in different acts. EAX the first unit, one stack
argument (ret 0x4) the second. For each it walks the same three-call chain, stdcall at each step:
unit_room (FUN_00620bb0) gives the room, room_level_id (FUN_0061a1b0) the level id, level_act_index
(FUN_006427f0) the act. The first act is kept in BL (`MOV BL,AL`, so its high bytes are dropped), the
second in AL, then `SUB BL,AL` / `NEG BL` / `SBB EBX,EBX` / `AND EBX,2` turn the borrow of the byte
comparison into 2 when the two acts differ and 0 when they agree. EBX and EBP are the only
callee-saved registers and both come back.

The oracle hooks the three callees, which return scripted rooms, level ids and acts from per-unit
blocks, and logs each argument so the order of the two chains is visible. Observations are the
returned EAX, the six-entry call log, and EBX and EBP after the return, with EBX seeded to a sentinel
whose high bits a wrong epilogue would leak. Fixed cases walk equal acts, two orderings of a pair of
differing acts and a pair whose full dwords differ under one low byte; each planted defect diverges on
at least one of them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x548A80
UNIT_ROOM = 0x620BB0                       # unit_room(unit): the room block or 0
ROOM_LEVEL = 0x61A1B0                      # room_level_id(room): the level id
ACT_INDEX = 0x6427F0                       # level_act_index(level id): the act, 0 = Act 1
DIFFERS = 2                                # what the function answers when the acts differ
SAME = 0
EBX_SEED = 0xFFFF0000                      # a callee-saved value with high bits set
LIMIT = 200
FRAME = 0x5A5A5A5A                         # a value a missing POP EBP would leave behind


class CaseFailure(Exception):
    pass


class World:
    def __init__(self, machine):
        self.machine = machine
        self.events = []                    # ("room", unit) / ("level", room) / ("act", level id)
        self.rooms = {}                     # unit block -> room block
        self.levels = {}                    # room block -> level id
        self.acts = {}                      # level id -> act
        self.unit_a = machine.alloc(0x20)
        self.unit_b = machine.alloc(0x20)
        self.room_a = machine.alloc(0x20)
        self.room_b = machine.alloc(0x20)
        self.level_a = 101
        self.level_b = 202
        machine.hook(UNIT_ROOM, self._room, 1)
        machine.hook(ROOM_LEVEL, self._level, 1)
        machine.hook(ACT_INDEX, self._act, 1)

    def _room(self, e):
        unit = e.arg(0) & 0xFFFFFFFF
        self.events.append(("room", unit))
        return self.rooms.get(unit, 0)

    def _level(self, e):
        room = e.arg(0) & 0xFFFFFFFF
        self.events.append(("level", room))
        return self.levels.get(room, 0)

    def _act(self, e):
        level = e.arg(0) & 0xFFFFFFFF
        self.events.append(("act", level))
        return self.acts.get(level, 0)


def build_ctx(world, spec):
    """A case: the two units, their rooms, the level ids and the two acts. A case that names one
    unit for both walks the same block twice, so its second chain resolves through the first's
    room and level."""
    same = bool(spec.get("same_unit"))
    full_a = spec.get("full_a", spec.get("act_a", 0)) & 0xFFFFFFFF
    full_b = full_a if same else spec.get("full_b", spec.get("act_b", 0)) & 0xFFFFFFFF
    ctx = {"unit_a": world.unit_a,
           "unit_b": world.unit_a if same else world.unit_b,
           "room_a": world.room_a,
           "room_b": world.room_a if same else world.room_b,
           "level_a": world.level_a,
           "level_b": world.level_a if same else world.level_b,
           "full_a": full_a, "full_b": full_b}
    world.rooms = {world.unit_a: world.room_a}
    world.levels = {world.room_a: world.level_a}
    world.acts = {world.level_a: full_a}
    if not same:
        world.rooms[world.unit_b] = world.room_b
        world.levels[world.room_b] = world.level_b
        world.acts[world.level_b] = full_b
    return ctx


def chain(unit, room, level):
    return [("room", unit), ("level", room), ("act", level)]


def predict(ctx, mutation):
    """What a model of this function emits for one case; `mutation` bends the logic and must
    diverge on some fixed case."""
    first = chain(ctx["unit_a"], ctx["room_a"], ctx["level_a"])
    second = chain(ctx["unit_b"], ctx["room_b"], ctx["level_b"])
    events = second + first if mutation == "chains_swapped" else first + second
    act_b = ctx["full_a"] if mutation == "second_unit_ignored" else ctx["full_b"]
    compared = (ctx["full_a"], act_b) if mutation == "act_uses_full_dword" else \
               (ctx["full_a"] & 0xFF, act_b & 0xFF)
    differs = compared[0] != compared[1]
    if mutation == "borrow_dropped":
        eax = DIFFERS if ((ctx["full_b"] - ctx["full_a"]) & 0xFF) & DIFFERS else SAME
    elif mutation == "equal_acts_returns_2":
        eax = SAME if differs else DIFFERS
    elif mutation == "differs_returns_1":
        eax = 1 if differs else SAME
    else:
        eax = DIFFERS if differs else SAME
    ebx = SAME if mutation == "epilogue_drops_ebx" else EBX_SEED
    ebp = FRAME if mutation == "epilogue_drops_ebp" else 0
    return (eax, events, ebx, ebp)


def check_case(world, ctx, mutation=None):
    want = predict(ctx, mutation)
    machine = world.machine
    world.events = []
    eax = machine.call(ADDR, ctx["unit_b"], regs={"eax": ctx["unit_a"], "ebx": EBX_SEED}, limit=LIMIT)
    got = (eax & 0xFFFFFFFF, list(world.events),
           machine.mu.reg_read(UC_X86_REG_EBX) & 0xFFFFFFFF, machine.mu.reg_read(UC_X86_REG_EBP))
    diffs = []
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run did not return to its caller (eip {machine.mu.reg_read(UC_X86_REG_EIP):08x})")
    if got != want:
        diffs.append(f"(eax, calls, ebx, ebp): got {got}, model says {want}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios: equal acts, a pair of differing acts in both orderings, and a pair whose
# full dwords differ under one low byte.
FIXED_CASES = [
    {"act_a": 0, "act_b": 0},
    {"act_a": 0, "act_b": 1},
    {"act_a": 1, "act_b": 0},
    {"act_a": 1, "full_a": 0x101, "act_b": 1, "full_b": 0x201},
    {"act_a": 2, "act_b": 2, "same_unit": True},
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("equal_acts_returns_2", "equal acts answer 2"),
    ("differs_returns_1", "differing acts answer 1"),
    ("act_uses_full_dword", "the acts are compared as full dwords"),
    ("second_unit_ignored", "the second unit's act is taken to be the first's"),
    ("borrow_dropped", "the answer is bit 1 of the difference byte"),
    ("chains_swapped", "the second unit's chain is walked first"),
    ("epilogue_drops_ebx", "the return leaves EBX holding the caller's value"),
    ("epilogue_drops_ebp", "the return leaves EBP holding the frame pointer"),
]


def random_case(rng):
    spec = {"act_a": rng.randrange(0, 5), "act_b": rng.randrange(0, 5)}
    if rng.random() < 0.2:
        spec["full_a"] = spec["act_a"] | (rng.randrange(1, 8) << 8)
    if rng.random() < 0.2:
        spec["full_b"] = spec["act_b"] | (rng.randrange(1, 8) << 8)
    if rng.random() < 0.15:
        spec["same_unit"] = True
    return spec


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
    world = World(machine)
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, spec in enumerate(cases):
        ctx = build_ctx(world, spec)
        try:
            check_case(world, ctx)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, spec in enumerate(FIXED_CASES):
            ctx = build_ctx(world, spec)
            try:
                check_case(world, ctx, mutation=name)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()