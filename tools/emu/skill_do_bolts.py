# SPDX-License-Identifier: GPL-3.0-or-later
"""Charged Bolt's do (srvdofunc 17, FUN_005c9300) and Inferno's (19, FUN_005c8ca0), run by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python skill_do_bolts.py --mutation-check
    uv run python skill_do_bolts.py inc > ../../tests/skill_do_bolts_cases.inc

Both run on the loaded Skills.txt rows with their calcs (FUN_00646ca0) and the missile pick (FUN_005d3cf0) for
real. Hooked: the target point (FUN_0056d2c0), the unit's position (FUN_0045adf0 / FUN_0045ae20), the missile
maker (FUN_0059fa30, which keeps a copy of the 0x5c-byte request), the unit's skill in use (FUN_00620250, a
planted record; FUN_006444a0 / FUN_00644560 read and write its +0x18 for real), the next do's filing
(FUN_00553c70), and the monster branch's state test, event calls and end.

A case line is `skill level count "missile" frames`: do 17's bolts a do (frames 0), or the one flame of an
armed Inferno do and how long it lasts. tests/game/test_skill_do_bolts.cpp replays them; the monsters' own
PrimeBolt and ImpBolt are only checked against the reading.

Not covered: what FUN_0059fa30 makes of the request, a bolt's wiggle (FUN_005c9290, missiles.py), the starts.
"""
# gaps-runs: 005c8ca0, 005c9300, 005d3cf0, 006444a0, 00644560, 00646ca0
import struct
import sys

import drlg
import emu

BOLTS_DO, BREATH_DO, WIGGLE = 0x5C9300, 0x5C8CA0, 0x5C9290
BOLTS, BREATH = (38, 186, 322), (41, 230)          # Charged Bolt, PrimeBolt, ImpBolt; Inferno, Arctic Blast
MONSTER_BOLTS = (186, 322)                           # only monsters have them
LEVELS = (1, 2, 3, 7, 12, 20, 22, 23, 30, 45, 60)
ROW = 0x23C
AT, POINT = (500, 700), (520, 690)
MUTANTS = ("one_bolt_more", "bolts_unclamped", "flame_on_first_do", "flame_one_frame_more")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"skill_do_bolts: {what}")


class Game:
    """game.exe with its tables loaded, a caster and the callees hooked."""

    def __init__(self):
        """Plant the hooks."""
        e = self.e = drlg.boot()
        tables = e.r32(0x744304)
        self.rows = e.r32(tables + 0xB98)
        need(e.r32(tables + 0xBA0) > max(BOLTS + BREATH), "tables not loaded")
        lines = e.mpq_file("data\\global\\excel\\missiles.txt").decode("latin-1").split("\r\n")
        self.missile_names = [line.split("\t")[0] for line in lines[1:] if line and line.split("\t")[0] != "Expansion"]
        self.game, self.unit, self.entry = (e.alloc(0x200) for _ in range(3))
        self.log, self.made, self.state_on = [], [], True

        def note(name, answer=0, nargs=0):
            """A callee that records its stack words."""
            def run(e):
                """Record and answer."""
                self.log.append((name, *(e.arg(k) for k in range(nargs))))
                return answer
            return run

        def point(e):
            """FUN_0056d2c0: the unit's target point."""
            e.w32(e.arg(0), POINT[0])
            e.w32(e.arg(1), POINT[1])
            return 1

        def make(e):
            """FUN_0059fa30(ECX game, EDX request)."""
            self.made.append(struct.unpack("<23I", e.read(e.mu.reg_read(emu.UC_X86_REG_EDX), 0x5C)))
            return 0

        e.hook(0x56D2C0, point, 2)
        e.hook(0x59FA30, make, 0)
        e.hook(0x45ADF0, lambda e: AT[0], 0)
        e.hook(0x45AE20, lambda e: AT[1], 0)
        e.hook(0x620250, lambda e: self.entry, 1)
        e.hook(0x553C70, note("refile", nargs=1), 1)
        e.hook(0x639DF0, lambda e: int(self.state_on), 2)
        e.hook(0x540E60, note("unfile", nargs=2), 2)
        e.hook(0x5417D0, note("file", nargs=3), 4)
        e.hook(0x5C8C10, note("end"), 0)

    def missile(self, skill):
        """The row's srvmissilea."""
        return struct.unpack("<h", self.e.read(self.rows + skill * ROW + 0x48, 2))[0]

    def reset(self, kind):
        """A fresh unit of `kind` with a fresh skill record."""
        self.e.mu.mem_write(self.unit, bytes(0x200))
        self.e.mu.mem_write(self.entry, bytes(0x200))
        self.e.w32(self.unit, kind)
        self.log, self.made = [], []

    def bolts(self, skill, level):
        """One do 17: the requests it makes."""
        self.reset(0)
        need(self.e.call(BOLTS_DO, skill, level, ecx=self.game, edx=self.unit, limit=20_000_000) == 1, "do 17 refused")
        need(self.e.r32(self.unit + 0xC4) & 0x40, "do 17 left unit flag 0x40 clear")
        for k, request in enumerate(self.made):
            want = {0: 0x21, 1: self.unit, 4: self.missile(skill), 5: AT[0], 6: AT[1], 7: POINT[0], 8: POINT[1],
                    11: skill, 12: level, 21: WIGGLE, 22: k}
            for word, value in want.items():
                need(request[word] == value, f"do 17 skill {skill} level {level} bolt {k} word {word}: {request[word]:#x}")
        return self.made

    def breath(self, skill, level, dos=3):
        """A player's `dos` dos of one channel: the frames of each flame, None for a do with none."""
        self.reset(0)
        flames = []
        for _ in range(dos):
            self.log, self.made = [], []
            done = self.e.call(BREATH_DO, skill, level, self.missile(skill), ecx=self.game, edx=self.unit, limit=20_000_000)
            need(done == 1 and self.log == [("refile", 1)], f"do 19: {done}, {self.log}")
            need(self.e.r32(self.entry + 0x18) == 1, "do 19 didn't arm the record")
            need(len(self.made) <= 1, "do 19 made more than a flame")
            for request in self.made:
                want = {0: 0x8020, 1: self.unit, 2: self.unit, 4: self.missile(skill), 7: POINT[0], 8: POINT[1],
                        11: skill, 12: level}
                for word, value in want.items():
                    need(request[word] == value, f"do 19 skill {skill} word {word}: {request[word]:#x}")
            flames.append(self.made[0][19] if self.made else None)
        return flames

    def monster_breath(self, skill):
        """A monster's armed do 19: it writes 1 to +0x18 before reading it as the end frame, so ends at once."""
        self.reset(1)
        self.e.w32(self.entry + 0x18, 5000)
        self.e.w32(self.game + 0xA8, 1000)
        need(self.e.call(BREATH_DO, skill, 1, self.missile(skill), ecx=self.game, edx=self.unit, limit=20_000_000) == 1,
             "monster do 19 refused")
        need(self.log == [("end",)] and self.e.r32(self.unit + 0x44) == 0xB00, f"monster do 19: {self.log}")


def rows(game):
    """Every case line, from game.exe."""
    for skill in BOLTS:
        for level in LEVELS:
            yield skill, level, len(game.bolts(skill, level)), game.missile_names[game.missile(skill)], 0
    for skill in BREATH:
        for level in LEVELS:
            first, second, third = game.breath(skill, level)
            need(first is None and second == third and second is not None, f"do 19 skill {skill}: {first} {second} {third}")
            yield skill, level, 1, game.missile_names[game.missile(skill)], second


def model(skill, level, mutant=None):
    """The reading: (count, frames), from Skills.txt's calc1 (min(24, ln12), lvl+2, ln12/2)."""
    if skill in BOLTS:
        count = min(24, 3 + (level - 1)) if skill == 38 else level + 2
        if mutant == "bolts_unclamped" and skill == 38:
            count = 3 + (level - 1)
        return count + (mutant == "one_bolt_more"), 0
    par = (20, 3) if skill == 41 else (35, 2)
    return 1, (par[0] + (level - 1) * par[1]) // 2 + (mutant == "flame_one_frame_more")


def main():
    """Check the reading and its mutants, or print the test's cases."""
    game = Game()
    got = list(rows(game))
    if "inc" in sys.argv[1:]:
        print("// Stock game.exe 1.14d, FUN_005c9300 (srvdofunc 17) and FUN_005c8ca0 (19); generated by tools/emu/skill_do_bolts.py.")
        print("// skill, level, missiles a do makes, their row, frames a flame lasts (0: the row's own)")
        for skill, level, count, name, frames in got:
            if skill in MONSTER_BOLTS:              # d2d casts these from the monster's AI (ai.cpp), not Fight::fire
                continue
            print(f'    {{ {skill}, {level}, {count}, "{name}", {frames} }},')
        return
    for skill in BREATH:
        game.monster_breath(skill)

    def differ(mutant):
        """How many lines the reading gets wrong."""
        bad = sum((count, frames) != model(skill, level, mutant) for skill, level, count, _, frames in got)
        if mutant == "flame_on_first_do":
            bad += sum(game.breath(skill, 1, 1)[0] is None for skill in BREATH)
        return bad

    need(differ(None) == 0, f"{differ(None)} lines differ from the reading")
    print(f"ok: {len(got)} do 17 / do 19 cases, {len(BREATH)} monster breaths end at once")
    if "--mutation-check" in sys.argv[1:]:
        for mutant in MUTANTS:
            caught = differ(mutant)
            need(caught > 0, f"mutant {mutant} not caught")
            print(f"ok: mutant {mutant} caught ({caught})")


if __name__ == "__main__":
    main()
