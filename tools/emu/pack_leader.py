# SPDX-License-Identifier: GPL-3.0-or-later
"""A pack whose leader dies: game.exe's own lists against d2d's leader_died.

For real: FUN_005b2830 (a MonStats party: who attaches to whom, with which of the AI control's two bits),
FUN_0058f030 / FUN_0058f100 (attach, list prepend), FUN_005a09e0's end 0x5a0b84..0x5a0ba0 (a unique
attaching itself), and at each death FUN_0058f6c0 with FUN_0058f530, LAB_0058f660 and FUN_005dd220 /
005dd230. Hooked: the party's placement FUN_005b23c0 (answers the next made unit), its count draw
FUN_004cc790, FUN_006510c0, the base class FUN_00463830, the pool FUN_0040b430 and the unit lookup
FUN_00552f60 (a unit of the case, or none for one no longer about). A unique's minions are attached and
listed by two calls with FUN_005a0c00's arguments (0x5a0ca6). d2d's side is tests/game/test_pack_leader_death.cpp
(leader_died) on the same cases.

    uv run python pack_leader.py inc 600 1 > ../../tests/pack_leader_cases.inc
    uv run python pack_leader.py --mutation-check

A case is `unique set_boss boss_xfer members gone | kills`: the units 0 (the leader) .. members, `gone` a bit
mask of those the lookup no longer finds, the kills in order. Its answer has, per kill, every unit's owner
(-1 none) and, when the list passed on, the new leader's list head first, each unit once: a leader elected
again keeps its earlier term's nodes behind the new ones, so a unit can be listed twice. A unique that owns
itself prints -1: d2d doesn't set that word.
"""
# gaps-runs: 005b2830 0058f030 0058f100 0058f6c0 0058f530 005dd220 005dd230
import argparse
import random
import struct
import sys

from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

PARTY, ATTACH, LIST_ADD, DIED = 0x5B2830, 0x58F030, 0x58F100, 0x58F6C0
UNIQUE_SELF, UNIQUE_END = 0x5A0B84, 0x5A0BA0
FIRST_ID = 100


class Pack:
    """game.exe's AI controls and member lists for one case's units."""
    def __init__(self, patch=None):
        """An emulator with the leaves hooked, `patch` a mutant's (address, bytes)."""
        self.e = e = emu.Emu()
        if patch:
            address, code = patch
            e.mu.mem_write(address, code)
            e.mu.ctl_remove_cache(address, address + len(code))
        self.mark = e.brk
        self.units, self.gone, self.members, self.made = [], 0, 0, 0
        e.hook(0x40B430, lambda e: e.alloc(e.mu.reg_read(emu.UC_X86_REG_EDX)), 3)
        e.hook(0x552F60, lambda e: self.find(e.arg(0)), 1)
        e.hook(0x6510C0, lambda e: 0, 3)
        e.hook(0x463830, lambda e: 1, 0)
        e.hook(0x4CC790, lambda e: self.members, 1)
        e.hook(0x5B23C0, lambda e: self.next_member(), 4)

    def find(self, unit_id):
        """FUN_00552f60: the case's unit of that id, 0 for a gone one."""
        index = unit_id - FIRST_ID
        return self.units[index] if 0 <= index < len(self.units) and not self.gone >> index & 1 else 0

    def next_member(self):
        self.made += 1
        return self.units[self.made]

    def control(self, index):
        return self.e.r32(self.e.r32(self.units[index] + 0x14) + 0x28)

    def build(self, unique, set_boss, boss_xfer, members, gone):
        e = self.e
        e.brk = self.mark
        self.members, self.made, self.gone = members, 0, gone
        game = e.alloc(0x100)
        stats, rows = e.alloc(0x1000), e.alloc(0x1A8 * 4)
        e.w32(0x744304, stats)
        e.w32(stats + 0xA78, rows)
        e.w32(stats + 0xA80, 4)
        row = rows + 0x1A8
        e.mu.mem_write(row + 0xC, bytes([set_boss << 4 | boss_xfer << 5]))
        e.mu.mem_write(row + 0x26, struct.pack("<hh", 2, -1))
        e.mu.mem_write(row + 0x2C, bytes([members, members]))
        self.units = []
        for index in range(members + 1):
            unit, data, control = e.alloc(0x100), e.alloc(0x40), e.alloc(0x40)
            e.w32(unit, 1)
            e.w32(unit + 4, 1 if index == 0 else 2)
            e.w32(unit + 0xC, FIRST_ID + index)
            e.w32(unit + 0x14, data)
            e.w32(data + 0x28, control)
            e.w32(control + 0x2C, 0xFFFFFFFF)
            e.w32(control + 0x30, 1)
            self.units.append(unit)
        if unique:
            stack = emu.STACK + emu.STACK_SIZE - 0x2000
            e.mu.reg_write(UC_X86_REG_ESP, stack)
            e.mu.reg_write(UC_X86_REG_ESI, self.units[0])
            e.mu.reg_write(UC_X86_REG_EDI, game)
            e.mu.emu_start(UNIQUE_SELF, UNIQUE_END)
            for index in range(1, members + 1):
                e.call(ATTACH, FIRST_ID, 1, 0, 0, ecx=game, edx=self.units[index])
                e.call(LIST_ADD, self.units[index], ecx=game, edx=self.units[0])
        else:
            block = e.alloc(0x40)
            e.w32(block, game)
            e.w32(block + 0xC, 1)
            e.call(PARTY, regs={"eax": block, "ebx": self.units[0]}, require_return=True)

    def owner(self, index):
        word = self.e.r32(self.control(index) + 0x2C)
        return -1 if word == 0xFFFFFFFF else word - FIRST_ID

    def listed(self, index):
        node, out = self.e.r32(self.control(index) + 0x34), []
        while node:
            out.append(self.e.r32(node) - FIRST_ID)
            node = self.e.r32(node + 4)
            if len(out) > 32:
                raise RuntimeError("the list doesn't end")
        return out

    def run(self, case):
        unique, set_boss, boss_xfer, members, gone, kills = case
        self.build(unique, set_boss, boss_xfer, members, gone)
        answer = []
        for dead in kills:
            led = self.owner(dead) == dead
            self.e.call(DIED, ecx=self.units[dead], require_return=True)
            owners = [self.owner(i) for i in range(members + 1)]
            heir = owners[dead]
            if unique and owners[0] == 0:
                owners[0] = -1
            text = " ".join(map(str, owners))
            if led and heir not in (-1, dead):              # passed on: the new list, each unit once
                text += " > " + " ".join(map(str, dict.fromkeys(self.listed(heir))))
            answer.append(text)
        return " / ".join(answer)


def cases(count, seed):
    """`count` random packs and kill orders from `seed`."""
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        unique = int(rng.random() < 0.2)
        set_boss, boss_xfer = int(rng.random() < 0.85), int(rng.random() < 0.7)
        members = rng.randrange(0, 6)
        gone = 0
        for index in range(1, members + 1):
            gone |= int(rng.random() < 0.12) << index
        alive = [i for i in range(members + 1) if not gone >> i & 1]
        kills = rng.sample(alive, rng.randrange(1, len(alive) + 1))
        if rng.random() < 0.7:                              # the leader first, mostly
            kills.sort(key=lambda i: i != 0)
        out.append((unique, set_boss, boss_xfer, members, gone, kills))
    return out


def line(case):
    """The case as the .inc file writes it."""
    return " ".join(map(str, case[:5])) + " | " + " ".join(map(str, case[5]))


def answers(todo, patch=None):
    """game.exe's answer to each case; a mutant that runs off answers an error."""
    pack = Pack(patch)
    out = []
    for case in todo:
        try:
            out.append(pack.run(case))
        except Exception as error:                          # a mutant may run off: no answer, so not caught by it
            if not patch:
                raise
            out.append(f"error {type(error).__name__}")
    return out


MUTANTS = {
    "a leader without BossXfer elects too (0x58f6f9 je never taken)": (0x58F6FB, b"\x90\x90"),
    "the party's BossXfer bit read from SetBoss (0x5b293a)": (0x5B293C, struct.pack("<I", 0x6CE278)),
    "the dead leader left out of the new list (0x58f5f4)": (0x58F5F4, b"\x83\xc4\x04\x90\x90"),
    "a disbanded member keeps unit 100 (0x58f698 owner -1)": (0x58F69B, struct.pack("<I", FIRST_ID)),
    "a unique attaches with the hand-on bit (0x5a0b90 push 0)": (0x5A0B90, b"\x6a\x01"),
}


def main():
    """Writes the fixture, or runs the cases and the mutants."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", nargs="?", choices=["inc"])
    parser.add_argument("count", nargs="?", type=int, default=600)
    parser.add_argument("seed", nargs="?", type=int, default=1)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    todo = cases(args.count, args.seed)
    real = answers(todo)
    if args.mode == "inc":
        print(f"// Written by tools/emu/pack_leader.py inc {args.count} {args.seed}; game.exe's answers.")
        for case, answer in zip(todo, real):
            print(f'{{ "{line(case)}", "{answer}" }},')
        return 0
    print(f"ok: {len(todo)} cases run")
    if args.mutation_check:
        missed = 0
        for name, patch in MUTANTS.items():
            differ = sum(a != b and not b.startswith("error") for a, b in zip(real, answers(todo, patch), strict=True))
            print(f"{'caught' if differ else 'MISSED'}: {name}: {differ} differ")
            missed += not differ
        return 1 if missed else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
