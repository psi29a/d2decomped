# SPDX-License-Identifier: GPL-3.0-or-later
"""The self state do (srvdofunc 18, FUN_005c9480), run by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python self_state_do.py --mutation-check
    uv run python self_state_do.py inc > ../../tests/self_state_do_cases.inc

Each player skill of the do runs on its loaded Skills.txt row, its length and stat calcs (FUN_00646ca0) and
the two stat writers (FUN_005c6cc0: aurastat1..6, FUN_005c6dc0: passivestat1..5, with FUN_00627150) for real,
on a unit with no items and no other skill. Hooked: the state group's clear (FUN_0056c740,
tools/emu/armor_group.py), the state put (FUN_0056e970, which keeps the request), the stat list write
(FUN_006270b0), the speed refresh (FUN_00623f50), the event calls (FUN_005c0b50, FUN_0056e740) and the unit's
state bit (FUN_00639e30).

A case line is `skill level frames {{stat, value}...}`: how long the state lasts (0: until it is spent) and
what its list holds besides the skill and level (stats 350 and 351). tests/game/test_self_state_do.cpp replays
them.

Not covered: synergies, the events' own functions, what a timed-out state's callback does.
"""
# gaps-runs: 005c6cc0, 005c6dc0, 005c9480, 00627150, 00646ca0
import struct
import sys

import drlg
import emu

DO, ROW = 0x5C9480, 0x23C
SKILLS = (40, 50, 60, 68, 117, 235, 258, 267, 278)       # the player skills with srvdofunc 18
LEVELS = (1, 2, 7, 8, 9, 16, 17, 20, 23, 28, 30, 45, 60)
ATTACK_RATE, OTHER_ANIM_RATE = 68, 69
MUTANTS = ("frame_longer", "no_anim_rate", "no_passive")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"self_state_do: {what}")


class Game:
    """game.exe with its tables loaded, a caster and the callees hooked."""

    def __init__(self):
        """Plant the hooks."""
        e = self.e = drlg.boot()
        tables = e.r32(0x744304)
        self.rows = e.r32(tables + 0xB98)
        need(e.r32(tables + 0xBA0) > max(SKILLS), "tables not loaded")
        self.game, self.caster, self.list, self.skill_list = (e.alloc(0x400) for _ in range(4))
        self.puts, self.stats, self.events = [], {}, []

        def put(e):
            """FUN_0056e970(ECX request): keep it, answer the state's list."""
            self.puts.append(struct.unpack("<9I", e.read(e.mu.reg_read(emu.UC_X86_REG_ECX), 36)))
            return self.list

        def write(e):
            """FUN_006270b0(list, stat, value, layer)."""
            need(e.arg(0) == self.list and e.arg(3) == 0, "stat write")
            self.stats[e.arg(1)] = e.arg(2)
            return 0

        def event(e):
            """FUN_0056e740(.., event, skill, level, func, 1, state)."""
            self.events.append((e.arg(0), e.arg(3)))
            return 0

        e.hook(0x56C740, lambda e: 0, 1)
        e.hook(0x56E970, put, 0)
        e.hook(0x6270B0, write, 4)
        e.hook(0x623F50, lambda e: 0, 3)
        e.hook(0x5C0B50, lambda e: 0, 2)
        e.hook(0x56E740, event, 6)
        e.hook(0x639E30, lambda e: 0, 3)

    def word(self, skill, offset):
        """A signed word of the skill's row."""
        return struct.unpack("<h", self.e.read(self.rows + skill * ROW + offset, 2))[0]

    def do(self, skill, level):
        """One cast: (frames, {stat: value})."""
        e = self.e
        self.puts, self.stats, self.events = [], {}, []
        e.mu.mem_write(self.caster, bytes(0x400))
        e.mu.mem_write(self.skill_list, bytes(0x400))
        e.w32(self.caster + 4, 1)
        e.w32(self.caster + 0xA8, self.skill_list)       # no skills: every synergy reads 0
        done = e.call(DO, skill, level, ecx=self.game, edx=self.caster, limit=20_000_000)
        need(done == self.list and len(self.puts) == 1, f"skill {skill} level {level}: do 18 refused")
        request = self.puts[0]
        state = self.word(skill, 0x80)
        need(request[0] == request[1] == self.caster and request[2:4] == (skill, level) and request[7] == state
             and request[5] == 0xFFFFFFFF, f"skill {skill}: request {request}")
        need(e.r32(self.caster + 0xC4) & 0x40, "unit flag 0x40 left clear")
        need((self.stats.pop(0x15E), self.stats.pop(0x15F)) == (skill, level), "stats 350 / 351")
        want = []
        for k in range(3):                               # auraevent1..3 at +0x84, their funcs at +0x8a
            if self.word(skill, 0x84 + 2 * k) < 0:
                break
            want.append((self.word(skill, 0x84 + 2 * k), self.word(skill, 0x8A + 2 * k)))
        need(self.events == want, f"skill {skill}: events {self.events}, row {want}")
        return request[4], dict(sorted(self.stats.items()))


def model(got, skill, level, mutant):
    """What a mutant would have game.exe write."""
    frames, stats = got[skill, level]
    stats = dict(stats)
    if mutant == "frame_longer" and frames:
        frames += 1
    if mutant == "no_anim_rate":
        stats.pop(OTHER_ANIM_RATE, None)
    if mutant == "no_passive":
        stats.pop(181, None)
    return frames, stats


def main():
    """Run every case, check the mutants, or print the test's cases."""
    game = Game()
    got = {(skill, level): game.do(skill, level) for skill in SKILLS for level in LEVELS}
    if "inc" in sys.argv[1:]:
        print("// Stock game.exe 1.14d, FUN_005c9480 (srvdofunc 18); generated by tools/emu/self_state_do.py.")
        print("// skill, level, frames the state lasts (0: until spent), then its list's (stat, value) pairs")
        for (skill, level), (frames, stats) in got.items():
            pairs = ", ".join(f"{{ {stat}, {value - (value >> 31 << 32)} }}" for stat, value in stats.items())
            print(f"    {{ {skill}, {level}, {frames}, {{ {{ {pairs} }} }} }},")
        return
    # The shapes the reading expects.
    need(all(got[skill, level][0] == 0 for skill in (68, 235) for level in LEVELS), "the bone and cyclone armors time out")
    need(all(stats.get(ATTACK_RATE) == stats.get(OTHER_ANIM_RATE) for _, stats in got.values()), "attackrate not copied")
    need(all(181 in got[267, level][1] for level in LEVELS), "Fade's passive stat")
    print(f"ok: {len(got)} self state casts")
    if "--mutation-check" in sys.argv[1:]:
        for mutant in MUTANTS:
            caught = sum(model(got, skill, level, mutant) != got[skill, level] for skill, level in got)
            need(caught > 0, f"mutant {mutant} not caught")
            print(f"ok: mutant {mutant} caught ({caught})")


if __name__ == "__main__":
    main()
