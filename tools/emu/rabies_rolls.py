# SPDX-License-Identifier: GPL-3.0-or-later
"""Rabies' two to-hit rolls (game.exe 1.14d): the start's decides whether the skill starts at all.

    uv run python rabies_rolls.py check

# gaps-runs: FUN_0056f640 FUN_005c79e0 FUN_005c8ad0 FUN_005c7c20 FUN_0056c840 FUN_005c7690

Real: the skill starter FUN_0056f640 through its table to start 57 (FUN_005c79e0) or 56 (FUN_005c7690, Feral Rage), and
Rabies' do FUN_005c8ad0 with FUN_005c7c20 and FUN_0056c840. Answered here: the to-hit roll (FUN_0057ec10), the calcs, the
damage builders, the mana cost, the infection; the calls are logged in order.
"""
import argparse
import struct

import emu

RABIES, FERAL_RAGE = 238, 232


class Rig:
    def __init__(self, exe=None):
        e = self.e = emu.Emu(exe)
        self.log, self.rolls = [], []
        tables, self.skills, self.unit = e.alloc(0x1000), e.alloc(0x23C * 400), e.alloc(0x200)
        self.node, self.target, self.game = e.alloc(0x80), e.alloc(0x200), e.alloc(0x200)
        e.w32(0x744304, tables)
        for offset, value in ((0xB98, self.skills), (0xBA0, 400), (0xC4, 300)): e.w32(tables + offset, value)
        for skill, start, etype in ((RABIES, 57, 5), (FERAL_RAGE, 56, 0)):
            row = self.row(skill)
            e.mu.mem_write(row + 5, b"\1")                                      # InTown, so no room test
            e.mu.mem_write(row + 0x2C, struct.pack("<h", start))
            e.mu.mem_write(row + 0x80, struct.pack("<h", -1))
            e.mu.mem_write(row + 0x12E, struct.pack("<H", 1 if skill == RABIES else 0))   # ResultFlags
            e.w32(row + 0x130, 2)                                                # HitFlags
            e.mu.mem_write(row + 0x1DC, bytes([etype]))
        say = lambda name, answer=0: lambda _: self.log.append(name) or answer
        e.hook(0x620BB0, lambda _: 1, 1)
        e.hook(0x620250, lambda _: self.node, 1)
        e.hook(0x643CE0, lambda _: self.skill, 3)
        e.hook(0x553540, lambda _: self.target, 2)
        e.hook(0x6449F0, lambda _: 57, 4)
        e.hook(0x646CA0, lambda _: 0, 4)
        e.hook(0x57EC10, lambda _: self.log.append("roll") or self.rolls.pop(0), 2)
        e.hook(0x540E60, lambda _: 0, 2)
        e.hook(0x57DBF0, self.record, 3)
        e.hook(0x57D4F0, say("resolve"), 2)
        e.hook(0x5C7DB0, say("infect"), 4)
        e.hook(0x56E0C0, say("element"), 2)
        e.hook(0x644F20, lambda _: self.length, 4)
        e.hook(0x56C160, lambda _: 1, 0)
        e.hook(0x56BFE0, say("mana taken", 1), 2)


    def row(self, skill): return self.skills + skill * 0x23C

    def record(self, e):
        record = e.arg(1)
        self.log.append(("record", e.r32(record), e.r16(record + 4) & 1, e.r32(record + 0x2C)))
        return 0

    def start(self, skill, roll):
        self.skill, self.log, self.rolls = skill, [], [roll]
        self.e.w32(self.node + 0x18, 7)
        answer = self.e.call(0x56F640, skill, 5, 0, ecx=self.game, edx=self.unit)
        return answer, self.e.r32(self.node + 0x18), self.log

    def do(self, kept, roll, length):
        self.skill, self.log, self.rolls, self.length = RABIES, [], [roll], length
        self.e.w32(self.node + 0x18, kept)
        answer = self.e.call(0x5C8AD0, RABIES, 5, ecx=self.game, edx=self.unit)
        return answer, self.e.r32(self.node + 0x18), self.log


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("mode", choices=("check",))
    parser.add_argument("--exe")
    rig = Rig(parser.parse_args().exe)
    for skill, name in ((RABIES, "Rabies"), (FERAL_RAGE, "Feral Rage")):
        for roll in (1, 0): print(f"{name} start, roll {'hit' if roll else 'miss'}:", *rig.start(skill, roll))
    for kept, roll, length in ((1, 1, 100), (1, 0, 100), (1, 1, 4), (0, 1, 100)):
        print(f"Rabies do, kept {kept}, its own roll {'hit' if roll else 'miss'}, length {length}:", *rig.do(kept, roll, length))


if __name__ == "__main__":
    main()
