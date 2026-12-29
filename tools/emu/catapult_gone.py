# SPDX-License-Identifier: GPL-3.0-or-later
"""A catapult spotter's look for its catapult, FUN_005edf70 with FUN_005429b0: is it dead?

    uv run python catapult_gone.py [--cases 5000] [--seed 1] [--mutation-check]
    uv run python catapult_gone.py --out ../../tests/catapult_gone_cases.inc

# gaps-runs: FUN_005edf70

Each case is an act of rooms on a grid, some up with units in them, some put
away with their monsters on the act's inactive list, and one spotter. Run for
real: FUN_005edf70, FUN_005429b0, the room lookups FUN_00463740, FUN_00619790,
FUN_00619da0 and FUN_00619730, the act of a level FUN_006427f0, the dead test
FUN_005541b0, the inactive node lookup FUN_00541d20 and the facing
FUN_0063ee10 / FUN_006510c0 (its table at 0x6ea9d0 is game.exe's own). Hooked:
the spotter's room (FUN_00620bb0) and a room's level (FUN_0061a1b0).

The model is the rule a port needs. The catapult's class is the spotter's less
19. Behind the spotter, against its class's TransLvl (0 is +y, 1 and 2 are +x,
3 is -x), look one, two, then three of its own room's sizes away from its
room's corner. At each: the room up that holds the spot (its own room, its near
list, then the act's rooms) with a dead one in it, else the put-away room whose
corner is exactly the spot with a dead one on record. The first found answers 1.

--out writes 400 of the cases for tests/game/test_catapult_gone.cpp, half with
the catapult gone, the rest those a wrong rule would get wrong first. A real
level's rooms don't overlap and d2d has no flag 0x10000 (its modes say dead), so
these cases have neither. A row is the spotter's class, its room (of 5 x 5, row
by row), the rooms and game.exe's answer. A room is U (up), W (up, two wide),
H (up, half as high), A (put away), B (put away, two wide) or . (none), then its
monsters: t / d its catapult dying / dead, l its catapult alive, o another dead.
"""
import argparse
import random
import struct
import sys
from pathlib import Path

import emu

GONE = 0x5EDF70
FACING = {0: (0, 1), 1: (1, 0), 2: (1, 0), 3: (-1, 0)}      # 0x6ea9d0 by TransLvl
SPOTTERS = {516: 0, 517: 1, 518: 2, 519: 3}                 # MonStats row -> TransLvl (+0x4b)
SIEGE_LEVEL = 111
MUTATIONS = ("looks ahead", "one room only", "four rooms", "any dead monster", "live ones count",
             "put-away rooms ignored", "put-away corner anywhere", "act rooms ignored", "flag 0x10000 ignored")


def make_case(rng):
    """Rooms at (x, y) of 40 x 40, or 80 wide now and then, and who is in them."""
    spotter = rng.choice(tuple(SPOTTERS))
    rooms = []
    left, top = rng.choice((400, 1200)), rng.choice((400, 2000))     # an x or y of 0 is an internal error
    for row in range(5):
        for column in range(5):
            wide = 80 if rng.random() < 0.05 else 40
            state = rng.choice(("up", "up", "away", "none"))
            units = [(rng.choice((1, 1, 1, 0, 2)), rng.choice((spotter - 19, spotter - 19, spotter, 497, 453)),
                      rng.choice((0, 1, 2, 12)), rng.random() < 0.05) for _ in range(rng.choice((0, 0, 1, 2)))]
            rooms.append({"x": left + 40 * column, "y": top + 40 * row, "w": wide, "h": 40, "state": state,
                          "near": rng.random() < 0.5, "units": units})
    own = rng.randrange(len(rooms))
    rooms[own]["state"] = "up"
    if rng.random() < 0.05: rooms[own]["h"] = 20
    return spotter, own, rooms


def dead(unit, wrong):
    """FUN_005541b0: mode 0 or 12, or unit flag 0x10000."""
    return unit[2] in (0, 12) or (unit[3] and wrong != "flag 0x10000 ignored")


def model(case, wrong=None):
    spotter, own_index, rooms = case
    own = rooms[own_index]
    step_x, step_y = FACING[SPOTTERS[spotter]]
    if wrong == "looks ahead": step_x, step_y = -step_x, -step_y
    def there(unit):
        return unit[0] == 1 and (unit[1] == spotter - 19 or wrong == "any dead monster") and (dead(unit, wrong) or wrong == "live ones count")
    def holds(room, at_x, at_y):
        return room["x"] <= at_x < room["x"] + room["w"] and room["y"] <= at_y < room["y"] + room["h"]
    near = [room for room in rooms if room["state"] == "up" and room["near"]]
    act = [room for room in rooms if room["state"] == "up"] if wrong != "act rooms ignored" else []
    for tries in range(1, {"one room only": 2, "four rooms": 5}.get(wrong, 4)):
        at_x, at_y = own["x"] - step_x * own["w"] * tries, own["y"] - step_y * own["h"] * tries
        holder = next((room for room in [own, *near, *act] if holds(room, at_x, at_y)), None)
        if holder and any(there(unit) for unit in holder["units"]): return 1
        if wrong == "put-away rooms ignored": continue
        for room in rooms:
            corner = holds(room, at_x, at_y) if wrong == "put-away corner anywhere" else (room["x"], room["y"]) == (at_x, at_y)
            if room["state"] == "away" and corner and any(there(unit) for unit in room["units"]): return 1
    return 0


class Rig:
    """game.exe with a made-up MonStats table for the spotters' TransLvl."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(exe)
        table = machine.alloc(520 * 0x1A8)
        for row, facing in SPOTTERS.items(): machine.mu.mem_write(table + row * 0x1A8 + 0x4B, bytes([facing]))
        machine.w32(0x96C6A8, table)
        machine.w32(0x96C6B0, 520)
        machine.hook(0x620BB0, lambda e: self.room, 1)
        machine.hook(0x61A1B0, lambda e: SIEGE_LEVEL, 1)
        self.room = 0
        self.start = machine.brk

    def run(self, case):
        spotter, own, rooms = case
        machine = self.machine
        machine.brk = self.start
        game, act = machine.alloc(0x200), machine.alloc(0x40)
        machine.w32(game + 0xBC + 4 * 4, act)                      # act 5's
        up, near, nodes = [], [], []
        for index, room in enumerate(rooms):
            if room["state"] == "up":
                block = machine.alloc(0x80)
                machine.mu.mem_write(block + 0x4C, struct.pack("<4i", room["x"], room["y"], room["w"], room["h"]))
                head = 0
                for unit_type, class_id, mode, flagged in reversed(room["units"]):
                    unit = machine.alloc(0xF0)
                    for offset, value in ((0, unit_type), (4, class_id), (0x10, mode), (0xC4, 0x10000 if flagged else 0), (0xE8, head)):
                        machine.w32(unit + offset, value)
                    head = unit
                machine.w32(block + 0x74, head)
                up.append(block)
                if room["near"]: near.append(block)
                if index == own: self.room = block
            elif room["state"] == "away":
                head = 0
                for unit_type, class_id, mode, _ in reversed(room["units"]):
                    if unit_type != 1: continue                    # another list's
                    record = machine.alloc(0x5C)
                    is_dead = mode in (0, 12)
                    for offset, value in ((8, class_id), (0x18, 4 if is_dead else 2), (0x58, head)): machine.w32(record + offset, value)
                    head = record
                nodes.append((room["x"], room["y"], head))
        for block, following in zip(up, [*up[1:], 0]): machine.w32(block + 0x7C, following)
        machine.w32(act + 0x10, up[0])
        listed = machine.alloc(4 * max(len(near), 1))
        for index, block in enumerate(near): machine.w32(listed + 4 * index, block)
        machine.w32(self.room, listed)
        machine.w32(self.room + 0x24, len(near))
        nodes.sort(key=lambda node: node[0])                       # x going down once linked
        head = 0
        for at_x, at_y, records in nodes:
            node = machine.alloc(0x18)
            for offset, value in ((0, at_x), (4, at_y), (0xC, records), (0x14, head)): machine.w32(node + offset, value)
            head = node
        machine.w32(game + 0xD8 + 4 * 4, head)
        unit = machine.alloc(0xF0)
        machine.w32(unit, 1)
        machine.w32(unit + 4, spotter)
        return machine.call(GONE, ecx=game, edx=unit, limit=1_000_000)


def plain(case):
    """The case as `row` can write it: no rooms that overlap, none both wide and short, no flag 0x10000."""
    spotter, own, rooms = case
    kept = [dict(room, units=[(*unit[:3], False) for unit in room["units"]]) for room in rooms]
    for index in range(len(kept) - 1):
        if index % 5 == 4: kept[index]["w"] = 40
        elif kept[index]["w"] == 80 and kept[index]["state"] != "none":
            if index + 1 == own: kept[index]["w"] = 40
            else: kept[index + 1]["state"] = "none"
    for room in kept:
        if room["w"] == 80: room["h"] = 40
    return spotter, own, kept


def row(case, answer):
    spotter, own, rooms = case
    cells = []
    for room in rooms:
        cell = {"none": ".", "up": "W" if room["w"] == 80 else "H" if room["h"] == 20 else "U", "away": "B" if room["w"] == 80 else "A"}[room["state"]]
        for unit_type, class_id, mode, _ in room["units"] if room["state"] != "none" else ():
            if unit_type != 1: continue
            if class_id == spotter - 19: cell += {0: "t", 12: "d"}.get(mode, "l")
            elif mode in (0, 12): cell += "o"
        cells.append(cell)
    return f'{{ {spotter}, {own}, "{" ".join(cells)}", {"true" if answer else "false"} }},'


def write_cases(path, rig, cases):
    cases = [plain(case) for case in cases]
    answers = [rig.run(case) for case in cases]
    for case, answer in zip(cases, answers):
        if answer != model(case): sys.exit(f"FAIL {case}: game.exe {answer}, model {model(case)}")
    rules = [wrong for wrong in MUTATIONS if wrong != "flag 0x10000 ignored"]
    told = {wrong: [number for number, case in enumerate(cases) if model(case, wrong) != answers[number]] for wrong in rules}
    first = {number for numbers in told.values() for number in numbers[:40]}
    chosen = []
    for wanted in (1, 0):
        ranked = sorted((number for number, answer in enumerate(answers) if answer == wanted), key=lambda number: (number not in first, number))
        chosen += ranked[:200]
    for wrong in rules:
        if not set(told[wrong]) & set(chosen): sys.exit(f"FAIL no case tells '{wrong}'")
    lines = [row(cases[number], answers[number]) for number in sorted(chosen)]
    Path(path).write_text("// Generated by tools/emu/catapult_gone.py --out.\n" + "\n".join(lines) + "\n", newline="\n")
    print(f"wrote {len(lines)} cases, {sum(answers[number] for number in chosen)} with the catapult gone")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", help="game.exe 1.14d")
    parser.add_argument("--cases", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--out", help="write the test's cases here")
    args = parser.parse_args()
    rig = Rig(args.exe or str(Path(emu.data_path()) / "bin" / "game.exe"))
    rng = random.Random(args.seed)
    cases = [make_case(rng) for _ in range(args.cases)]
    # A record carries the mode only (FUN_005421a0 0x54240f), not the flag, so no put-away unit is flagged.
    for _, _, rooms in cases:
        for room in rooms:
            if room["state"] == "away": room["units"] = [(*unit[:3], False) for unit in room["units"]]
    if args.out: return write_cases(args.out, rig, cases)
    answers = [rig.run(case) for case in cases]
    for number, (case, answer) in enumerate(zip(cases, answers)):
        if answer != model(case): sys.exit(f"FAIL case {number} {case}: game.exe {answer}, model {model(case)}")
    print(f"ok: {len(cases)} cases, {sum(answers)} with the catapult gone")
    for wrong in MUTATIONS if args.mutation_check else ():
        differ = sum(answer != model(case, wrong) for case, answer in zip(cases, answers))
        if not differ: sys.exit(f"FAIL '{wrong}' not caught")
        print(f"caught '{wrong}': {differ} cases")


if __name__ == "__main__":
    main()
