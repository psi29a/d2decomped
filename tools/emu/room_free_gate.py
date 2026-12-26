# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the gate on freeing a room1 (FUN_0061ba30, asked by FUN_0061a3f0) in stock game.exe 1.14d.

Runs FUN_0061ba30 (ECX room2) on made-up levels: a room2's flags (+0x28, bit
0x400000 the pin FUN_0061bac0 sets), status (+0x44) and level (+0x58, whose
act +0x1b4 has its client bit +0x8c clear, id +0x1d0 and room list +0x10,
next +0x24). Each answer is diffed against room_may_go (components/game/
gamedata/gamedata.cpp), copied line for line. Then FUN_0061bac0 and the
FUN_0061aed0 thunk are run on the same rooms: (room, 0) sets the pin,
(room, 1) clears it, nothing else of the flags changes.

Run: .venv/bin/python room_free_gate.py [--mutation-check] [cases] [seed]
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
GATE, PIN, PIN_THUNK = 0x61BA30, 0x61BAC0, 0x61AED0
TOWNS = (1, 0x28, 0x4B, 0x67, 0x6D)
SUMMIT = 0x78
ROOM2_OF_ROOM1 = 0x10            # FUN_0061aed0 passes room1 +0x10 (its room2) to FUN_0061bac0
MUTATIONS = ("ignore_pin", "status_one_ok", "town_rule_off", "summit_off", "first_room_only", "level_rule_everywhere")
mutation = None


class Mismatch(Exception):
    """Stock execution disagreed with room_may_go."""


def require(condition, message):
    """Raise Mismatch with `message` unless `condition` holds."""
    if not condition:
        raise Mismatch(message)


def model(level_id, pinned, status, level_statuses):
    """room_may_go with room_near = this room's status < 2 and level_near = some room's status < 2."""
    room_near = status < 2
    level_near = any(value < 2 for value in level_statuses)
    if mutation == "ignore_pin":
        pinned = False
    if mutation == "status_one_ok":
        room_near = status < 1
    if pinned or room_near:
        return 0
    towns = TOWNS if mutation != "town_rule_off" else ()
    summit = (SUMMIT,) if mutation != "summit_off" else ()
    gated = level_id in towns or level_id in summit or mutation == "level_rule_everywhere"
    if mutation == "first_room_only":
        level_near = level_statuses[0] < 2
    return 0 if gated and level_near else 1


def run_case(machine, rng):
    """One random level through game.exe's FUN_0061ba30 and the model; raises Mismatch on a difference."""
    act = machine.alloc(0x200)
    level = machine.alloc(0x200)
    machine.w32(level + 0x1B4, act)
    machine.w32(act + 0x8C, rng.choice((0, 0xFFFFFFFE, 0x100)))      # bit 0, the client's, clear: the server
    level_id = rng.choice(TOWNS + (SUMMIT, 2, 0x27, 0x4A, 0x79, 0x77, 0, 0x66, rng.randrange(0, 137)))
    machine.w32(level + 0x1D0, level_id)
    count = rng.randrange(1, 6)
    rooms = [machine.alloc(0x100) for _ in range(count)]
    statuses = []
    for index, room in enumerate(rooms):
        machine.mu.mem_write(room, rng.randbytes(0x100))
        status = rng.choice((0, 1, 2, 2, 3, 4)) if rng.random() < 0.8 else rng.randrange(0, 256)
        statuses.append(status)
        machine.mu.mem_write(room + 0x44, bytes((status,)))
        machine.w32(room + 0x58, level)
        machine.w32(room + 0x24, rooms[index + 1] if index + 1 < count else 0)
        machine.w32(room + 0x28, machine.r32(room + 0x28) & 0xFFBFFFFF | (0x400000 if rng.random() < 0.3 else 0))
    machine.w32(level + 0x10, rooms[0])
    for index, room in enumerate(rooms):
        flags = machine.r32(room + 0x28)
        want = model(level_id, bool(flags & 0x400000), statuses[index], statuses)
        got = machine.call(GATE, ecx=room) & 0xFFFFFFFF
        state = f"level {level_id:#x} statuses {statuses} room {index} flags {flags:#x}"
        require(got == want, f"{state}: game.exe {got}, d2d {want}")
        require(machine.r32(room + 0x28) == flags, f"{state}: the gate wrote the flags")
        edge = rng.choice((0, 1, 0x80000000))
        if rng.random() < 0.5:
            machine.call(PIN, ecx=room, edx=edge)
            require(machine.r32(room + 0x28) == (flags & ~0x400000 if edge else flags | 0x400000),
                    f"{state}: FUN_0061bac0 on {edge:#x} left flags {machine.r32(room + 0x28):#x}")
            machine.w32(room + 0x28, flags)
        machine.call(PIN_THUNK, 0, edge)                                 # a null room1: nothing happens
        thunk_room1 = machine.alloc(0x40)
        machine.w32(thunk_room1 + ROOM2_OF_ROOM1, room)
        machine.call(PIN_THUNK, thunk_room1, edge)
        require(machine.r32(room + 0x28) == (flags & ~0x400000 if edge else flags | 0x400000),
                f"{state}: FUN_0061aed0(room, {edge:#x}) left flags {machine.r32(room + 0x28):#x}")


def check(exe, cases, seed):
    """Run `cases` random levels; returns how many were compared."""
    machine = emu.Emu(exe=exe)
    rng = random.Random(seed)
    for _ in range(cases):
        run_case(machine, rng)
    return cases


def main():
    """Check FUN_0061ba30 against the model, then (asked) that each planted defect is caught."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", nargs="?", type=int, default=2000)
    parser.add_argument("seed", nargs="?", type=int, default=1)
    parser.add_argument("--exe")
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or str(Path(emu.data_path()) / "bin" / "game.exe")
    require(hashlib.sha256(Path(exe).read_bytes()).hexdigest() == GAME_SHA256,
            "requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {check(exe, options.cases, options.seed)} FUN_0061ba30 room gate cases")
    if options.mutation_check:
        global mutation
        for defect in MUTATIONS:
            mutation = defect
            try:
                check(exe, options.cases, options.seed)
            except Mismatch:
                print(f"mutation {defect}: failed as required")
            else:
                raise RuntimeError(f"mutation {defect} was not detected")
        mutation = None


if __name__ == "__main__":
    main()
