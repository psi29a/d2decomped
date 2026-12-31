# SPDX-License-Identifier: GPL-3.0-or-later
"""The lightning at the Cairn Stones as they open: game.exe 1.14d's client do 24 (missile cairnstones) and its bolts.

    uv run python cairn_stones.py                     # tests/game/cairn_stones_cases.inc is still game.exe's
    uv run python cairn_stones.py --mutation-check
    uv run python cairn_stones.py cases               # write it

A case: the control's seed, its age and frames left, the stone it remembers (its class, 0 none), the walls (client_shows.py's
`blocked`), row 384's CltParam1 and CltParam2, and a step the stones stand apart by. The control stands on StoneAlpha, as
LAB_0046aee0 makes it; its room's list holds the five stones (classes 17 to 21) and four units that aren't stones. The
answer: each piece (its row, spot, aim, height, fall and frames, -1 its row's own, -2 the frames to its aim), the stone
remembered after, the control's seed and each stone's.
The rig and what it stands in for are client_shows.py's: the finders, positions, room and wall tests and the maker
FUN_004cd540, whose request is what's read. tests/game/test_cairn_stones.cpp runs client_missile_do on the cases.
--mutation-check changes game.exe's code in turn: every change must show.
"""
# gaps-runs: 004d4bb0, 004ce4b0
import argparse
import sys
from pathlib import Path

import client_shows as shows

CONTROL, BOLT, SPARK = 288, 384, 290
DO, PIECE = 0x4D4BB0, (0x4CE320, 0x4CE4B0)
OUT = Path(__file__).resolve().parents[2] / "tests" / "game" / "cairn_stones_cases.inc"
# The room's list: (unit type, class). 16 and 22 are no stones, nor is a monster or an item of a stone's class.
UNITS = ((2, 16), (2, 17), (1, 18), (2, 18), (2, 19), (4, 19), (2, 20), (2, 21), (2, 22))
# (address, bytes, what): one change of game.exe's own code each.
MUTATIONS = ((0x4D4C15, b"\x7f", "the first bolts' last frame"), (0x4D4C19, b"\x7c", "the first bolts' first frame"),
             (0x4D4C46, b"\x7c", "125 frames of bolts on the stones -> 124"), (0x4D4C51, b"\x0f\x8c", "the stones' bolts' last frame"),
             (0x4D4C76, b"\x12", "class 17 passed by"), (0x4D4C7F, b"\x15", "class 21 passed by"), (0x4D4C68, b"\x83\x3e\x01", "monsters for objects"),
             (0x4D4CD2, b"\x03", "sparks each fourth frame"), (0x4D4D7E, b"\x02", "one in two remembered"),
             (0x4D4D8B, b"\x90" * 10, "none remembered after the first"), (0x4CE376, b"\x90\x90", "the seed without the age"),
             (0x4CE4E9, b"\x01", "a bolt falling 1 a frame left lying"), (0x4CE4FF, b"\x90\x90", "a bolt that rises"))


class Rig:
    def __init__(self):
        self.game = game = shows.Game()
        game.stones = [game.unit(what, number, 200 + at, 0, 0) for at, (what, number) in enumerate(UNITS)]
        game.prepare(DO, PIECE)
        self.table = game.exe.r32(game.exe.r32(0x744304) + 0xB64)

    def run(self, case):
        low, age, left, told, walls, height, fall, apart = case
        game, exe = self.game, self.game.exe
        exe.w32(self.table + BOLT * 420 + 0x58, height)
        exe.w32(self.table + BOLT * 420 + 0x5C, fall)
        game.case = dict(kind="cairn_control", walls=walls, skill=0, level=1, found=1, told=0, x=0, y=0)
        game.events, game.made = [], 0
        game.set_unit(game.owner, 0, 0, 0, 0)
        game.set_unit(game.first, 3, CONTROL, 0, 0, (low, 666))
        for at, ((what, number), unit) in enumerate(zip(UNITS, game.stones, strict=True)):
            x, y = place(number, apart)
            game.set_unit(unit, what, number, x, y, (low ^ number, 666))
            exe.w32(unit["at"] + 0xE8, game.stones[at + 1]["at"] if at + 1 < len(UNITS) else 0)
        exe.w32(0x5000 + game.room + 0x74, game.stones[0]["at"])
        remembered = next((unit for unit, (what, number) in zip(game.stones, UNITS, strict=True) if what == 2 and number == told), None)
        game.first.update(age=age, left=left, d28=remembered["id"] if remembered else 0, d2c=0)
        exe.call(DO, regs={"ecx": game.first["at"]})
        out = []
        for event in game.events:
            if "row" not in event:
                assert event.get("self") == "d28", event
                continue
            to = event["to"] if isinstance(event["to"], tuple) else (0, 0)
            frames = -2 if event.get("reach") else event["frames"] if event["frames"] != "" else -1
            z, down = event.get("pos", (0, 0, 0)), event.get("vel", event.get("raw_vel", (0, 0, 0)))
            assert z[:2] == (0, 0) and down[:2] == (0, 0), event
            out.append((event["row"], event["x"], event["y"], *to, z[2], down[2] if "raw_vel" not in event else 999, frames))
        kept = game.first["d28"]
        after = [exe.r32(unit["at"] + 0x20) for (what, number), unit in zip(UNITS, game.stones, strict=True) if what == 2 and 17 <= number <= 21]
        return out, next((number for unit, (_, number) in zip(game.stones, UNITS, strict=True) if unit["id"] == kept), 0), exe.r32(game.first["at"] + 0x20), after


def place(number, apart):
    """Where a unit of this class stands off the control: StoneAlpha under it."""
    if not 17 <= number <= 21:
        return 9, 9
    x, y = ((0, 0), (3, -2), (-4, 1), (2, 5), (-3, -6))[number - 17]
    return x * apart, y * apart


def cases():
    roll = shows.Seed(24)
    out = []
    for left in (0, 1, 39, 40, 41, 42, 48, 56, 160, 163, 164, 165, 166, 168, 256, 258, 259, 260, 261, 300):
        for age in (300 - left, 299 - left if left < 300 else 0):
            out += [(roll.next(), age, left, told, walls, 280, 70, 1) for told in (0, 17, 20) for walls in (0, 1)]
    out += [(roll.next(), roll(300), 41 + roll(124), (0, 17, 18, 19, 20, 21)[roll(6)], roll(2), 40 + roll(300), (70, 9, 1, 0)[roll(4)], roll(3)) for _ in range(120)]
    out += [(roll.next(), roll(300), 48 + 8 * roll(15), (0, 17, 18, 19, 20, 21)[roll(6)], 0, 280, 70, 1 + roll(2)) for _ in range(80)]
    return out


def lines(rig):
    out = []
    for case in cases():
        made, told, seed, stones = rig.run(case)
        pieces = " ".join(",".join(map(str, piece)) for piece in made)
        out.append(f'    {{ "{" ".join(map(str, case))}", "{pieces}", "{told} {seed} {" ".join(map(str, stones))}" }},')
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("what", nargs="?", choices=("check", "cases"), default="check")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    found = lines(Rig())
    text = "\n".join(["// Generated by tools/emu/cairn_stones.py (game.exe 1.14d's FUN_004d4bb0 and FUN_004ce4b0); don't edit, run it with `cases`.", *found, ""])
    if args.what == "cases":
        OUT.write_text(text, encoding="utf-8", newline="\n")
        print(f"{OUT}: {len(found)} cases")
        return
    if OUT.read_text(encoding="utf-8") != text:
        sys.exit(f"{OUT.name} isn't what game.exe says now")
    print(f"{len(found)} cases, as {OUT.name} has them")
    if args.mutation_check:
        missed = 0
        for address, code, what in MUTATIONS:
            rig = Rig()
            rig.game.exe.mu.mem_write(address, code)
            if lines(rig) == found:
                missed += 1
                print(f"  not seen: {what}")
        print(f"mutations: {len(MUTATIONS) - missed} of {len(MUTATIONS)} seen")
        if missed:
            sys.exit(1)
    print("ok")


if __name__ == "__main__":
    main()
