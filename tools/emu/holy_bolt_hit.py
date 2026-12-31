# SPDX-License-Identifier: GPL-3.0-or-later
"""What Holy Bolt shows on what it meets: game.exe 1.14d's client hit 9.

    uv run python holy_bolt_hit.py                     # tests/game/holy_bolt_hit_cases.inc is still game.exe's
    uv run python holy_bolt_hit.py --mutation-check
    uv run python holy_bolt_hit.py cases               # write it

FUN_004cf3c0 (ECX the missile, EDX the unit it struck). A case: the row's CltHitPar1 and CltHitPar2, its ProgOverlay and
CltHitSubMissile1, whether the unit is one its owner's skill heals (1 a pet, FUN_00464ec0; 2 an ally, FUN_00464f70), the
unit's type (0 a player, 1 a monster, -1 no unit; it passes any other by) and its MonStats undead bits (1 lUndead, 2 hUndead, 4 demon). The answer: what it returns (0: the
missile passes on with no HitSound, FUN_004d2d70), the overlay put on the unit and the row laid (-1 none).
Hooked: the owner, both heal tests, the overlay (FUN_00470390) and the maker (FUN_004cd540). The class tests, FUN_0063e990
and FUN_0063e940, are game.exe's own. tests/game/test_holy_bolt_hit.cpp runs rules::client_holy_touch on the cases.
--mutation-check changes game.exe's code in turn: every change must show.
"""
# gaps-runs: 004cf3c0
import argparse
import itertools
import struct
import sys
from pathlib import Path

import emu
from unicorn import x86_const

HIT, TABLES = 0x4CF3C0, 0x744304
OUT = Path(__file__).resolve().parents[2] / "tests" / "game" / "holy_bolt_hit_cases.inc"
BITS = {1: 0x08, 2: 0x10, 4: 0x20}
# (address, bytes, what): one change of game.exe's own code each.
MUTATIONS = ((0x4CF418, b"\x01", "heals with CltHitPar1 1 no more"), (0x4CF42D, b"\x75\x3d", "a pet struck as a foe"),
             (0x4CF439, b"\x90\x90", "all of them healed"), (0x4CF444, b"\x0f\x8c", "overlay 0 put on"), (0x4CF47D, b"\x01", "demons for CltHitPar2 1"),
             (0x4CF488, b"\xeb", "any monster struck"), (0x4CF498, b"\x74", "all but demons struck"), (0x4CF4A6, b"\x01", "a player with CltHitPar2 1"),
             (0x4CF4AE, b"\x7e", "row 0 as none"), (0x4CF4E1, b"\xcb", "another row laid"))


class Rig:
    def __init__(self):
        self.e = e = emu.Emu()
        block = e.alloc(0xC00)
        self.missiles, self.monsters = e.alloc(0x1A4 * 2), e.alloc(0x1A8 * 2)
        e.w32(TABLES, block)
        for at, value in ((0xB64, self.missiles), (0xB6C, 2), (0xA78, self.monsters), (0xA80, 2)):
            e.w32(block + at, value)
        self.missile, self.unit, self.owner = e.alloc(0x100), e.alloc(0x100), e.alloc(0x100)
        e.w32(self.missile, 3)
        e.w32(self.missile + 4, 1)
        e.hook(0x4639D0, lambda _e: self.owner, 0)
        e.hook(0x464EC0, lambda _e: int(self.heals == 1), 0)
        e.hook(0x464F70, lambda _e: int(self.heals == 2), 0)
        e.hook(0x64A280, lambda _e: 101, 1)
        e.hook(0x64A210, lambda _e: 7, 1)
        e.hook(0x470390, self.overlay, 6)
        e.hook(0x4CD540, self.lay, 0)

    def overlay(self, e):
        self.shown = e.s32(e.mu.reg_read(x86_const.UC_X86_REG_ESP) + 4) and struct.unpack("<i", struct.pack("<I", e.mu.reg_read(x86_const.UC_X86_REG_EDX)))[0]
        assert e.mu.reg_read(x86_const.UC_X86_REG_ECX) == self.unit
        return 0

    def lay(self, e):
        block = e.mu.reg_read(x86_const.UC_X86_REG_ECX)
        words = [e.s32(block + 4 * at) for at in range(23)]
        # From the missile's own spot, for its owner, at its skill and level: nothing else asked.
        assert words == [0, self.owner, self.missile, 0, words[4], 0, 0, 0, 0, 0, 0, 101, 7, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0], words
        self.row = words[4]
        return 0

    def run(self, case):
        par1, par2, overlay, sub, self.heals, what, bits = case
        e, row = self.e, self.missiles + 0x1A4
        self.shown = self.row = -1
        e.w32(row + 0x6C, par1)
        e.w32(row + 0x70, par2)
        e.mu.mem_write(row + 0x36, struct.pack("<h", overlay))
        e.mu.mem_write(row + 0x2C, struct.pack("<h", sub))
        e.mu.mem_write(self.monsters + 0x1A8 + 0xD, bytes([sum(flag for bit, flag in BITS.items() if bits & bit)]))
        e.w32(self.unit, max(what, 0))
        e.w32(self.unit + 4, 1)
        returned = e.call(HIT, regs={"ecx": self.missile, "edx": self.unit if what >= 0 else 0})
        return returned, self.shown, self.row


def cases():
    out = [(par1, par2, 5, 204, heals, what, bits) for par1, par2, heals in itertools.product((0, 1), (0, 1, 2), (0, 1, 2))
           for what, bits in ((-1, 0), (0, 0), *((1, bits) for bits in range(8)))]
    return out + [(1, 1, overlay, sub, heals, 1, 1) for overlay in (-1, 0, 1, 300) for sub in (-1, 0, 1, 500) for heals in (0, 1, 2)]


def lines(rig):
    return [f"    {{ {', '.join(map(str, (*case, *rig.run(case))))} }}," for case in cases()]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("what", nargs="?", choices=("check", "cases"), default="check")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    found = lines(Rig())
    text = "\n".join(["// Generated by tools/emu/holy_bolt_hit.py (game.exe 1.14d's FUN_004cf3c0); don't edit, run it with `cases`.", *found, ""])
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
            rig.e.mu.mem_write(address, code)
            if lines(rig) == found:
                missed += 1
                print(f"  not seen: {what}")
        print(f"mutations: {len(MUTATIONS) - missed} of {len(MUTATIONS)} seen")
        if missed:
            sys.exit(1)
    print("ok")


if __name__ == "__main__":
    main()
