# SPDX-License-Identifier: GPL-3.0-or-later
"""Two things a save keeps that d2d doesn't: the Iron Golem's item ("kf") and a hotkey's charged item (game.exe 1.14d).

    uv run python golem_hotkey_save.py check

# gaps-runs: FUN_00569a00 FUN_0056ae50 FUN_0056ace0 FUN_00568dc0 FUN_0056af20 FUN_0056af31 FUN_00569ec0

Real: the "kf" writer and reader (with the reader of an item and its fillers), the item's place in the list on save, the
place back to an id on load, the hotkey word's decoder. The item codec (LAB_005313c0's family), the pet and skill lookups
and the inventory walk are answered here: an item is one byte {number of fillers}.
"""
import argparse

import emu
from unicorn.x86_const import UC_X86_REG_EDX

IRON_GOLEM = 0x123


class Rig:
    def __init__(self, exe=None):
        e = self.e = emu.Emu(exe)
        self.game, self.unit, self.golem, self.item = e.alloc(0x200), e.alloc(0x200), e.alloc(0x200), e.alloc(0x200)
        self.buffer, self.cursor, self.client = e.alloc(0x400), e.alloc(8), 0x5151
        e.w32(self.unit + 0x60, 1); e.w32(self.golem + 0x60, 2)
        self.lists = {1: [], 2: [self.item]}
        # An inventory node is list x 0x100 + index + 1.
        e.hook(0x63B2C0, lambda _: e.arg(0) * 0x100 + 1 if self.lists[e.arg(0)] else 0, 1)
        e.hook(0x63DFA0, lambda _: self.after(e.arg(0)), 1)
        e.hook(0x63DFD0, lambda _: self.lists[e.arg(0) >> 8][(e.arg(0) & 0xFF) - 1], 1)
        e.hook(0x574EC0, lambda _: self.golem if self.has_golem else 0, 2)
        e.hook(0x6439B0, lambda _: int(self.has_skill), 1)
        e.hook(0x6439F0, lambda _: int(self.has_skill), 0)
        e.hook(0x620210, lambda _: 0, 2)
        e.hook(0x5316D0, self.write_item, 5)
        e.hook(0x62AE20, lambda _: e.w32(e.arg(3) + 0x14, e.read(e.arg(0), 1)[0]) or 0, 5)
        e.hook(0x558CB0, lambda _: (e.w32(e.arg(4), 1), self.log.append("item"), self.made)[2], 6)
        e.hook(0x564CB0, lambda _: 0, 0)
        e.hook(0x624690, lambda _: self.log.append(("mode", e.arg(1))) or 0, 2)
        e.hook(0x451F50, lambda _: 7, 0)
        e.hook(0x562660, lambda _: self.log.append("filler in") or 1, 7)
        e.hook(0x628110, lambda _: 0, 1)
        e.hook(0x5531C0, lambda _: 1, 1)
        e.hook(0x538700, lambda _: self.log.append(("kept for the golem", e.mu.reg_read(UC_X86_REG_EDX))) or 0, 0)
        self.made = e.alloc(0x200)
        e.w32(self.made + 0xC, 77)

    def after(self, node): return node + 1 if (node & 0xFF) < len(self.lists[node >> 8]) else 0

    def write_item(self, e):
        self.log.append("written")
        e.mu.mem_write(e.arg(1), bytes([2, 0, 0]))                       # an item with two fillers, then they
        return 3

    def save(self, expansion, golem, cls=IRON_GOLEM, skill=1):
        e = self.e
        self.log, self.has_golem, self.has_skill = [], golem, skill
        e.w32(self.game + 0x70, expansion); e.w32(self.golem + 4, cls)
        e.mu.mem_write(self.buffer, b"\xee" * 16); e.w32(self.cursor, self.buffer)
        answer = e.call(0x569A00, self.cursor, self.buffer + 0x400, 0x60, 1, ecx=self.game, edx=self.unit)
        size = e.r32(self.cursor) - self.buffer
        return answer, e.read(self.buffer, size).hex(), self.log

    def load(self, expansion, data, skill=1):
        e = self.e
        self.log, self.has_skill = [], skill
        e.w32(self.game + 0x70, expansion)
        e.mu.mem_write(self.buffer, data + bytes(8)); e.w32(self.cursor, self.buffer)
        answer = e.call(0x56AE50, self.cursor, self.buffer + len(data), 0x60, ecx=self.game, edx=self.unit)
        return answer, e.r32(self.cursor) - self.buffer, self.log

    def places(self, ids):
        """Each id's place as saved, and what that place gives in the list `ids` again."""
        e = self.e
        self.lists[1] = []
        for number in ids:
            item = e.alloc(0x20)
            e.w32(item + 0xC, number)
            self.lists[1].append(item)
        out = []
        for number in (*ids, 999, 0xFFFFFFFF):
            place = e.call(0x568DC0, number, edx=self.unit)
            out.append((number, place, e.call(0x56AF20, place, edx=self.unit) if place else None))
        return out

    def hotkey(self, word):
        e, out = self.e, self.e.alloc(16)
        source = e.put(word.to_bytes(4, "little"))
        e.call(0x569EC0, out + 4, out + 8, ecx=source, edx=out)
        return tuple(e.s32(out + 4 * index) for index in range(3))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("mode", choices=("check",))
    parser.add_argument("--exe")
    rig = Rig(parser.parse_args().exe)
    want = {"a golem": ((1, 1), (0, "6b6601020000", ["written"])), "no golem": ((1, 0), (0, "6b6600", [])),
            "a clay golem": ((1, 1, 0x121), (0, "6b6600", [])), "without the skill": ((1, 1, IRON_GOLEM, 0), (0, "6b6600", [])), "classic": ((0, 1), (0, "", []))}
    for name, (case, answer) in want.items():
        got = rig.save(*case)
        print(f"save, {name}:", *got)
        if got != answer: raise SystemExit(f"not {answer}")
    golem = bytes.fromhex("6b6601020000")
    loads = {"a golem": ((1, golem), (0, 6)), "none": ((1, bytes.fromhex("6b6600")), (0, 3)), "a golem without the skill": ((1, golem, 0), (0x17, 0)),
             "another tag": ((1, b"kg\0"), (0x17, 0)), "classic": ((0, b"kf\0"), (0, 0))}
    for name, (case, answer) in loads.items():
        got = rig.load(*case)
        print(f"load, {name}:", *got)
        if got[:2] != answer: raise SystemExit(f"not {answer}")
    places = rig.places([31, 32, 40])
    print("hotkey items (id, place saved, id loaded):", places)
    if places != [(31, 1, 31), (32, 2, 32), (40, 3, 40), (999, 0, None), (0xFFFFFFFF, 0, None)]: raise SystemExit("the places are wrong")
    for word, answer in ((0x0000FFFF, (-1, 0, -1)), (0x00038036, (0x36, 1, 3)), (0x00000036, (0x36, 0, -1)), (0x0002_7036, (0x36, 0, 2))):
        got = rig.hotkey(word)
        print(f"hotkey word {word:08x}: skill, left, place", got)
        if got != answer: raise SystemExit(f"not {answer}")


if __name__ == "__main__":
    main()
