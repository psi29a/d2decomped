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
import os
import re
import struct
import sys

from capstone import CS_ARCH_X86, CS_MODE_32, Cs
from unicorn import UcError

import drlg
import emu

DO, ROW = 0x5C9480, 0x23C
SKILLS = (40, 50, 60, 68, 117, 235, 258, 267, 278)       # the player skills with srvdofunc 18
LEVELS = (1, 2, 7, 8, 9, 16, 17, 20, 23, 28, 30, 45, 60)
ATTACK_RATE, OTHER_ANIM_RATE = 68, 69
MUTATED = ((DO, 441), (0x5C6CC0, 246), (0x5C6DC0, 251))     # entry, size: the mutation check's functions
CASES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../tests/self_state_do_cases.inc")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"self_state_do: {what}")


class Mismatch(SystemExit):
    """A cast that ended with an answer the row doesn't give."""


def check(cond, what):
    """do()'s own tests: a mutant that fails one is caught, where the emulator's own stop isn't."""
    if not cond:
        raise Mismatch(f"self_state_do: {what}")


class Game:
    """game.exe with its tables loaded, a caster and the callees hooked."""

    def __init__(self):
        """Plant the hooks."""
        e = self.e = drlg.boot()
        tables = e.r32(0x744304)
        self.rows = e.r32(tables + 0xB98)
        need(e.r32(tables + 0xBA0) > max(SKILLS), "tables not loaded")
        self.game, self.caster, self.list, self.skill_list = (e.alloc(0x400) for _ in range(4))
        self.puts, self.stats, self.events, self.strays = [], {}, [], []

        def put(e):
            """FUN_0056e970(ECX request): keep it, answer the state's list."""
            self.puts.append(struct.unpack("<9I", e.read(e.mu.reg_read(emu.UC_X86_REG_ECX), 36)))
            return self.list

        def write(e):
            """FUN_006270b0(list, stat, value, layer): one to another list or layer is kept for do() to refuse."""
            if e.arg(0) != self.list or e.arg(3) != 0:
                self.strays.append((e.arg(0), e.arg(1), e.arg(3)))
                return 0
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
        self.puts, self.stats, self.events, self.strays = [], {}, [], []
        e.mu.mem_write(self.caster, bytes(0x400))
        e.mu.mem_write(self.skill_list, bytes(0x400))
        e.w32(self.caster + 4, 1)
        e.w32(self.caster + 0xA8, self.skill_list)       # no skills: every synergy reads 0
        done = e.call(DO, skill, level, ecx=self.game, edx=self.caster, limit=20_000_000, require_return=True)
        check(not self.strays, f"skill {skill}: stat writes {self.strays}")
        check(done == self.list and len(self.puts) == 1, f"skill {skill} level {level}: do 18 refused")
        request = self.puts[0]
        state = self.word(skill, 0x80)
        check(request[0] == request[1] == self.caster and request[2:4] == (skill, level) and request[7] == state
              and request[5] == 0xFFFFFFFF, f"skill {skill}: request {request}")
        check(e.r32(self.caster + 0xC4) & 0x40, "unit flag 0x40 left clear")
        check((self.stats.pop(0x15E, None), self.stats.pop(0x15F, None)) == (skill, level), "stats 350 / 351")
        want = []
        for k in range(3):                               # auraevent1..3 at +0x84, their funcs at +0x8a
            if self.word(skill, 0x84 + 2 * k) < 0:
                break
            want.append((self.word(skill, 0x84 + 2 * k), self.word(skill, 0x8A + 2 * k)))
        check(self.events == want, f"skill {skill}: events {self.events}, row {want}")
        return request[4], dict(sorted(self.stats.items()))


def frozen():
    """tests/self_state_do_cases.inc, the table d2d replays: {(skill, level): (frames, {stat: value})}."""
    table = {}
    with open(CASES, encoding="utf-8") as lines:
        for line in lines:
            if not line.lstrip().startswith("{"):
                continue
            skill, level, frames, *pairs = map(int, re.findall(r"-?\d+", line))
            table[skill, level] = frames, {stat: value & 0xFFFFFFFF for stat, value in zip(pairs[::2], pairs[1::2])}
    return table


def branches(e, start, size):
    """The condition byte of each conditional jump in a function."""
    for insn in Cs(CS_ARCH_X86, CS_MODE_32).disasm(bytes(e.mu.mem_read(start, size)), start):
        if 0x70 <= insn.bytes[0] <= 0x7F:
            yield insn.address
        elif insn.bytes[0] == 0x0F and 0x80 <= insn.bytes[1] <= 0x8F:
            yield insn.address + 1


def flip(e, at):
    """Turn a jump's condition round in the emulator's game.exe."""
    e.mu.mem_write(at, bytes([e.read(at, 1)[0] ^ 1]))
    e.mu.ctl_remove_cache(at, at + 1)


def mutants(game, table):
    """Turn each function's jumps round, one at a time: some answer must leave the table. A crash, a stop by the
    emulator or a run cut at its limit doesn't count."""
    for start, size in MUTATED:
        tried = caught = 0
        for at in branches(game.e, start, size):
            tried += 1
            flip(game.e, at)
            try:
                caught += any(game.do(skill, level) != answer for (skill, level), answer in table.items())
            except Mismatch:                             # do()'s own test of the request, the flag or the events
                caught += 1
            except (UcError, RuntimeError, SystemExit):
                pass
            finally:
                flip(game.e, at)
        need(caught > 0, f"no mutant of {start:08x} caught")
        print(f"ok: {start:08x}, {caught} of {tried} turned jumps caught")
    need(all(game.do(*case) == answer for case, answer in table.items()), "game.exe not put back")


def main():
    """Run every case against the test's table, turn game.exe's jumps round, or print the cases."""
    game = Game()
    got = {(skill, level): game.do(skill, level) for skill in SKILLS for level in LEVELS}
    if "inc" in sys.argv[1:]:
        print("// Stock game.exe 1.14d, FUN_005c9480 (srvdofunc 18); generated by tools/emu/self_state_do.py.")
        print("// skill, level, frames the state lasts (0: until spent), then its list's (stat, value) pairs")
        for (skill, level), (frames, stats) in got.items():
            pairs = ", ".join(f"{{ {stat}, {value - (value >> 31 << 32)} }}" for stat, value in stats.items())
            print(f"    {{ {skill}, {level}, {frames}, {{ {{ {pairs} }} }} }},")
        return
    table = frozen()
    need(got == table, "game.exe's answers aren't tests/self_state_do_cases.inc")
    # The shapes the reading expects.
    need(all(got[skill, level][0] == 0 for skill in (68, 235) for level in LEVELS), "the bone and cyclone armors time out")
    need(all(stats.get(ATTACK_RATE) == stats.get(OTHER_ANIM_RATE) for _, stats in got.values()), "attackrate not copied")
    need(all(181 in got[267, level][1] for level in LEVELS), "Fade's passive stat")
    print(f"ok: {len(got)} self state casts")
    if "--mutation-check" in sys.argv[1:]:
        mutants(game, table)


if __name__ == "__main__":
    main()
