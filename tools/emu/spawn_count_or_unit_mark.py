#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00547d90 (spawn_count_or_unit_mark) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python spawn_count_or_unit_mark.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00547d90

FUN_00547d90 is the monster-spawn bookkeeping of the spawner (monsters.md's
"later in the spawn" list, quests.md "Remaining = the Den level's +0x2cc"):
ECX a base whose dwords at index*4 point at per-level records, EDX the room,
two stack words — a unit and a flag. The flag word decides (std callee, `RET 8`):
zero takes the counting path — FUN_0061a1b0(EDX) gives the level id, the record
at ECX[id*4] has its +0x2cc grown by one (the spawned count), and nothing else
changes; nonzero takes the marking path — FUN_00573570(unit word, mask 2, flag
1), which ORs bit 1 into the monster data's +0x5c word when its conditions
hold, and no counter moves.

The oracle hooks both callees: the room lookup records its room word and
answers with a per-case level id; the marker records its three words. The
counting path is checked by pre-filling each record with distinguishable
+0x2cc/+0x2d0 values, so an off-by-one index, a wrong counter offset or a
dropped increment shows; the marking path is checked by the recorded words and
by no counter moving. ESI must survive (the entry spills it), ESP returns to
where the call began (`RET 8` pops both stack words) and the blocks stay byte
for byte as they were. Fixed cases walk level 2 of four, level 0, a flag of 1
and a flag of -1; random cases draw the flag, the level and the values.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x547D90
ROOM_LEVEL = 0x61A1B0                       # FUN_0061a1b0(room), stdcall ret 4
UNIT_MARK = 0x573570                        # FUN_00573570(unit, mask, flag), ret 4
ENTRIES = 4                                 # the array ECX points at
RECORD_SIZE = 0x300                          # big enough to hold +0x2cc and +0x2d0
SPAWNED = 0x2CC                             # the counter this entry grows on one path
KILLED = 0x2D0                              # its neighbour, not moved here
ESI_IN = 0x1357CEFF                         # an incoming ESI that must survive


class CaseFailure(Exception):
    pass


class World:
    """One machine plus what the hooks saw; state cleared per run."""

    def __init__(self, machine):
        self.machine = machine
        self.rooms = []                      # the room word each lookup got
        self.level = 0                       # what the hooked lookup answers
        self.marks = []                      # (unit word, mask, flag) of each marker call
        machine.hook(ROOM_LEVEL, self._room, 1)
        machine.hook(UNIT_MARK, self._mark, 1)

    def _room(self, e):
        self.rooms.append(e.arg(0))
        return self.level

    def _mark(self, e):
        self.marks.append((e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return 0


def pattern(size, seed):
    """A block with no zero byte, so any write shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def build_case(machine, ctx_spec, seed):
    """Fresh array + records + unit; returns the context a model predicts from.

    ctx_spec: {"flag": int word or None (null path not exercised here), "level": id}
    """
    base = machine.alloc(ENTRIES * 4)
    machine.mu.mem_write(base, b"\x00" * (ENTRIES * 4))
    records = []
    for index in range(ENTRIES):
        record = machine.alloc(RECORD_SIZE)
        machine.mu.mem_write(record, pattern(RECORD_SIZE, seed + index))
        machine.w32(record + SPAWNED, 0x11110000 + index)
        machine.w32(record + KILLED, 0x22220000 + index)
        machine.w32(base + index * 4, record)
        records.append(record)
    unit = machine.alloc(RECORD_SIZE)
    machine.mu.mem_write(unit, pattern(RECORD_SIZE, seed + ENTRIES))
    return {"base": base, "records": records, "unit": unit, "spec": ctx_spec}


def entry_stack():
    """The ESP machine.call starts this entry at."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


def observe(world, ctx, flag_word):
    """The facts the model is scored against: what each hook saw, each
    record's two counters, ESI and ESP after a return."""
    world.rooms = []
    world.marks = []
    machine = world.machine
    machine.call(ADDR, ctx["unit"], flag_word, ecx=ctx["base"], edx=0x4B0C0D0E,
                       regs={"esi": ESI_IN}, limit=200)
    returned = machine.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC
    counters = {}
    for index, record in enumerate(ctx["records"]):
        counters[index] = (machine.r32(record + SPAWNED), machine.r32(record + KILLED))
    return {"rooms": tuple(world.rooms), "marks": tuple(world.marks), "counters": counters,
            "esi": machine.mu.reg_read(UC_X86_REG_ESI) if returned else ESI_IN,
            "esp": machine.mu.reg_read(UC_X86_REG_ESP) if returned else None,
            "returned": returned}


def predict(world_level, ctx, flag_word, mutation):
    """What a model of this entry says the observations are; `mutation` bends
    one part of it and must diverge on some fixed case."""
    counters = {index: (0x11110000 + index, 0x22220000 + index) for index in range(ENTRIES)}
    counting = (flag_word & 0xFFFFFFFF) == 0
    if mutation == "flag_test_inverted":
        counting = not counting
    if counting:
        rooms = () if mutation == "level_lookup_skipped" else (0x4B0C0D0E,)
        marks = ()
        level = world_level
        if mutation == "index_uses_unit_word":
            level = (ctx["unit"] >> 2) & (ENTRIES - 1)
        index = min(level * (2 if mutation == "entry_scale_is_eight" else 1), ENTRIES - 1)
        grown = KILLED if mutation == "counter_offset_wrong" else SPAWNED
        counters[index] = (counters[index][0] + (grown == SPAWNED),
                           counters[index][1] + (grown == KILLED))
    else:
        rooms = ()
        mask = 1 if mutation == "mark_mask_is_one" else 2
        marks = ((ctx["unit"], mask, 1),)
    return {"rooms": rooms, "marks": marks, "counters": counters, "esp": entry_stack()}


def check_case(world, ctx, flag_word, level, mutation=None):
    want = predict(level, ctx, flag_word, mutation)
    got = observe(world, ctx, flag_word)
    diffs = []
    if not got["returned"]:
        raise CaseFailure(f"{mutation or 'model'}: the entry did not return to RET_MAGIC")
    if got["rooms"] != want["rooms"]:
        diffs.append(f"rooms: got {got['rooms']}, model says {want['rooms']}")
    if got["marks"] != want["marks"]:
        diffs.append(f"marks: got {got['marks']}, model says {want['marks']}")
    for index, (spawned, killed) in want["counters"].items():
        got_spawned, got_killed = got["counters"][index]
        if got_spawned != spawned & 0xFFFFFFFF or got_killed != killed & 0xFFFFFFFF:
            diffs.append(f"record {index}: counters {(got_spawned, got_killed)}, model says {(spawned, killed)}")
    if got["esi"] != ESI_IN:
        diffs.append(f"esi: got {got['esi']:#x}, expected the incoming {ESI_IN:#x}")
    if want["esp"] is not None and got["esp"] != (want["esp"] & 0xFFFFFFFF):
        diffs.append(f"esp: got {got['esp']}, model says {want['esp']}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios; each bend must diverge from the real code on at least one.
FIXED_CASES = [
    (0, 2),          # counting path into record 2 of 4
    (0, 0),          # counting path into record 0
    (1, 3),          # marking path with a unit word
    (0xFFFFFFFF, 1), # marking path with -1 as the flag: any nonzero counts
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("index_uses_unit_word", "the level id comes from the unit word instead of the room lookup"),
    ("level_lookup_skipped", "the room lookup does not run and record 0 takes the count"),
    ("entry_scale_is_eight", "the array entries sit at index*8 instead of index*4"),
    ("counter_offset_wrong", "+0x2d0 grows instead of +0x2cc"),
    ("flag_test_inverted", "a zero flag marks and a nonzero counts"),
    ("mark_mask_is_one", "the marker is called with mask 1 instead of 2"),
]


def random_case(rng):
    flag = 0 if rng.random() >= 0.5 else rng.choice((1, -1, rng.getrandbits(32) | 1))
    level = rng.randrange(ENTRIES)
    return flag, level


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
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

    for case_index, (flag_word, level) in enumerate(cases):
        ctx = build_case(machine, {"level": level}, 0x1000 * (case_index + 1))
        world.level = level
        try:
            check_case(world, ctx, flag_word, level)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, (flag_word, level) in enumerate(FIXED_CASES):
            ctx = build_case(machine, {"level": level}, 0x1000 * (case_index + 1))
            world.level = level
            try:
                check_case(world, ctx, flag_word, level, mutation=name)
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