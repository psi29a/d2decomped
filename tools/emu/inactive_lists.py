# SPDX-License-Identifier: GPL-3.0-or-later
"""The inactive lists of SUnitInactive.cpp worked as game.exe works them: rooms put away, looked up, dropped from and taken back.

    uv run python inactive_lists.py [--runs 400] [--seed 1] [--mutation-check]
    uv run python inactive_lists.py --tables      # which levels and monsters are kept at all (needs the MPQs)

# gaps-runs: FUN_00541c50

Each run is one game with its five act lists (game +0xd8) and up to 60 steps,
on game.exe's own code:
- save: FUN_00541d20 with create 1 finds or makes the room's node, then a
  record goes on its item (+8), monster (+0xc) or other (+0x10) list, at the
  head as FUN_00541b10, FUN_005421a0 and FUN_00542e10 put it;
- find: FUN_00541d20 with create 0;
- drop: FUN_00543140 with a type and a class. Type 1 is FUN_00541c50, which no
  other oracle runs: the first monster record of the class in list order goes,
  its minion list (FUN_0058f350) and map AI (FUN_00666130, when it has one)
  freed before it;
- take: FUN_005418c0, a room coming back: the node goes and its other and item
  lists are handed over. Its monster list is FUN_005424f0's, read before.
After every step the answer, the frees in order and all five lists are compared
with a plain model: a list per act, sorted by x going down, a new node behind
its equals in x.

Hooked: the pool's allocator and free (FUN_0040b430, FUN_0040b480),
FUN_0058f350, FUN_00666130 and the room getters FUN_00619730, FUN_0061a1b0,
FUN_006427f0. d2d has no such lists (docs/research/re/inactive-monsters.md).
"""
import argparse
import random
import struct
import sys
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

FIND, TAKE, REMOVE = 0x541D20, 0x5418C0, 0x543140
LISTS, POOL = 0xD8, 0x1C
ITEMS, MONSTERS, OTHERS, NEXT_NODE = 0x8, 0xC, 0x10, 0x14
NEXT = {ITEMS: 0x0, MONSTERS: 0x58, OTHERS: 0x30}      # each list's record link
SIZE = {ITEMS: 0x10, MONSTERS: 0x5C, OTHERS: 0x34}
POOL_WORD = 0x00770000
MUTATIONS = ("newest first among equal x", "drop the last of a class", "drop every one of a class",
             "class not cut to 16 bits", "map AI never freed", "take leaves the node", "take frees nothing", "find makes a node")


class Rig:
    """game.exe's lists, and what the hooked callees were asked."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        self.freed = []
        self.room = (0, 0, 0)
        machine.hook(0x40B430, self.allocate, 3)
        machine.hook(0x40B480, self.free, 3)
        machine.hook(0x58F350, lambda e: self.freed.append(("minions", e.mu.reg_read(UC_X86_REG_EDX))) or 0, 0)
        machine.hook(0x666130, lambda e: self.freed.append(("map ai", e.mu.reg_read(UC_X86_REG_EDX))) or 0, 0)
        machine.hook(0x619730, self.rect, 2)
        machine.hook(0x61A1B0, lambda e: 1, 1)
        machine.hook(0x6427F0, lambda e: self.room[2], 1)
        self.game = machine.alloc(0x200)
        machine.w32(self.game + POOL, POOL_WORD)
        self.outs = machine.alloc(8)

    def allocate(self, e):
        assert e.mu.reg_read(UC_X86_REG_ECX) == POOL_WORD
        block = e.alloc(e.mu.reg_read(UC_X86_REG_EDX))
        e.mu.mem_write(block, b"\xcc" * e.mu.reg_read(UC_X86_REG_EDX))      # game.exe has to clear what it needs
        return block

    def free(self, e):
        assert e.mu.reg_read(UC_X86_REG_ECX) == POOL_WORD
        self.freed.append((e.arg(1), e.mu.reg_read(UC_X86_REG_EDX)))
        return 1

    def rect(self, e):
        e.mu.mem_write(e.arg(1), struct.pack("<8i", self.room[0], self.room[1], 40, 40, 0, 0, 0, 0))
        return 0

    def find(self, act, at_x, at_y, create):
        return self.machine.call(FIND, self.game, act, at_y & 0xFFFFFFFF, create, regs={"EBX": at_x & 0xFFFFFFFF})

    def lists(self):
        """Every act's nodes as [x, y, {list: [record...]}], read back out of the game."""
        machine, out = self.machine, []
        for act in range(5):
            nodes, node = [], machine.r32(self.game + LISTS + 4 * act)
            while node:
                kept = {}
                for which, link in NEXT.items():
                    records, record = [], machine.r32(node + which)
                    while record:
                        records.append(record)
                        record = machine.r32(record + link)
                    kept[which] = records
                nodes.append([machine.s32(node), machine.s32(node + 4), kept])
                node = machine.r32(node + NEXT_NODE)
            out.append(nodes)
        return out


class Model:
    """The same lists as plain Python lists, with one rule wrong when `wrong` names it."""

    def __init__(self, wrong=None):
        self.acts = [[] for _ in range(5)]
        self.facts = {}          # record -> (type, class, minion list, map AI)
        self.wrong = wrong

    def find(self, act, at_x, at_y, create):
        nodes = self.acts[act]
        for node in nodes:
            if (node[0], node[1]) == (at_x, at_y):
                return node
        if not create and self.wrong != "find makes a node":
            return None
        stops = (lambda x: x <= at_x) if self.wrong == "newest first among equal x" else (lambda x: x < at_x)
        place = next((index for index, node in enumerate(nodes) if stops(node[0])), len(nodes))
        nodes.insert(place, [at_x, at_y, {ITEMS: [], MONSTERS: [], OTHERS: []}])
        return nodes[place]

    def drop(self, act, unit_type, class_id):
        """What FUN_00543140 frees, in order."""
        which = MONSTERS if unit_type == 1 else OTHERS
        wanted = class_id if self.wrong == "class not cut to 16 bits" else class_id & 0xFFFF
        found = [(node, record) for node in self.acts[act] for record in node[2][which]
                 if self.facts[record][:2] == (unit_type, wanted)]
        if self.wrong == "drop the last of a class": found = found[-1:]
        elif self.wrong != "drop every one of a class": found = found[:1]
        freed = []
        for node, record in found:
            node[2][which].remove(record)
            if which == MONSTERS:
                freed.append(("minions", self.facts[record][2]))
                if self.facts[record][3] and self.wrong != "map AI never freed":
                    freed.append(("map ai", self.facts[record][3]))
            freed.append((0x8C if which == MONSTERS else 0x324, record))
        return freed

    def take(self, act, at_x, at_y):
        node = self.find(act, at_x, at_y, False) if self.wrong != "find makes a node" else next(
            (entry for entry in self.acts[act] if (entry[0], entry[1]) == (at_x, at_y)), None)
        if node is None: return 0, 0
        if self.wrong != "take leaves the node": self.acts[act].remove(node)
        return tuple(node[2][which][0] if node[2][which] else 0 for which in (OTHERS, ITEMS))


def run(rig, rng, wrong=None):
    """One game: None, or the first step the model and game.exe disagree on."""
    machine, model = rig.machine, Model(wrong)
    for act in range(5): machine.w32(rig.game + LISTS + 4 * act, 0)
    places = [(rng.choice((0, 8, 40, 80, 400)), rng.choice((0, 40, 80, 1200, -40))) for _ in range(6)]
    for step in range(rng.randint(5, 60)):
        act = rng.choice((0, 0, 0, rng.randrange(5)))
        at_x, at_y = rng.choice(places)
        what = rng.choice(("save", "save", "save", "find", "drop", "drop", "take"))
        class_id = rng.choice((0x92, 0x200, 0x202, 0x20F, 0x21C))
        unit_type = rng.choice((1, 1, 1, 2, 3))
        rig.freed.clear()
        said = f"step {step} {what} act {act} at {at_x},{at_y}"
        if what == "save":
            node = rig.find(act, at_x, at_y, 1)
            which = rng.choice((MONSTERS, MONSTERS, OTHERS, ITEMS))
            kind = 1 if which == MONSTERS else rng.choice((2, 3))
            record = machine.alloc(SIZE[which])
            minions, map_ai = (rng.choice((0, 0x1230)), rng.choice((0, 0x4560))) if which == MONSTERS else (0, 0)
            if which == MONSTERS:
                machine.w32(record + 0x20, minions)
                machine.w32(record + 0x24, map_ai)
            if which == OTHERS: machine.w32(record + 0xC, class_id)
            if which != ITEMS: machine.w32(record + 8, class_id if which == MONSTERS else kind)
            machine.w32(record + NEXT[which], machine.r32(node + which))
            machine.w32(node + which, record)
            model.facts[record] = (kind, class_id, minions, map_ai)
            model.find(act, at_x, at_y, True)[2][which].insert(0, record)
            got = want = None
        elif what == "find":
            node = rig.find(act, at_x, at_y, 0)
            wanted = model.find(act, at_x, at_y, False)
            got = (machine.s32(node), machine.s32(node + 4)) if node else None
            want = (wanted[0], wanted[1]) if wanted else None
        elif what == "drop":
            asked = class_id | rng.choice((0, 0x10000))
            machine.call(REMOVE, asked, act, ecx=rig.game, edx=unit_type)
            got, want = list(rig.freed), model.drop(act, unit_type, asked)
        else:
            rig.room = (at_x, at_y, act)
            node = rig.find(act, at_x, at_y, 0)
            machine.call(TAKE, rig.outs, rig.outs + 4, regs={"EAX": 0x1000, "EBX": rig.game})
            got = machine.r32(rig.outs), machine.r32(rig.outs + 4), rig.freed
            want = *model.take(act, at_x, at_y), [(0xB6, node)] if node and wrong != "take frees nothing" else []
        if got != want: return f"{said}: game.exe {got}, model {want}"
        if rig.lists() != model.acts: return f"{said}: the lists differ"
    return None


def tables(exe):
    """Levels.txt SaveMonsters (FUN_00642820) and MonStats2.txt restore (+0x130) as game.exe has them loaded."""
    machine = emu.Emu(exe)
    emu.serve_files(machine)
    machine.crt_init()
    machine.call(0x619300, 0, 1, 1)
    data = machine.r32(0x744304)
    print("levels with SaveMonsters 0:", [level for level in range(1, 137) if not machine.call(0x642820, level)])
    kept = {0: [], 1: [], 2: []}
    for row in range(machine.r32(data + 0xA80)):
        extra = struct.unpack("<h", machine.read(machine.r32(data + 0xA78) + row * 0x1A8 + 0x18, 2))[0]
        if 0 <= extra < machine.r32(data + 0xA98):
            kept[machine.read(machine.r32(data + 0xA90) + extra * 0x134 + 0x130, 1)[0]].append(row)
    print("restore 0 (never kept):", kept[0])
    print("restore 1:", len(kept[1]), "classes")
    print("restore 2 (always kept, a corpse too):", kept[2])


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", help="game.exe 1.14d")
    parser.add_argument("--runs", type=int, default=400)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--tables", action="store_true")
    args = parser.parse_args()
    exe = args.exe or str(Path(emu.data_path()) / "bin" / "game.exe")
    if args.tables:
        tables(exe)
        return
    rig = Rig(exe)
    start = rig.machine.brk
    for wrong in (None, *(MUTATIONS if args.mutation_check else ())):
        rng, said = random.Random(args.seed), None
        for number in range(args.runs):
            rig.machine.brk = start
            if said := run(rig, rng, wrong):
                said = f"run {number} {said}"
                break
        if wrong is None:
            if said: sys.exit(f"FAIL {said}")
            print(f"ok: {args.runs} games of the inactive lists")
        elif said: print(f"caught '{wrong}': {said[:140]}")
        else: sys.exit(f"FAIL '{wrong}' not caught")


if __name__ == "__main__":
    main()
