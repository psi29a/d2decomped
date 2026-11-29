# SPDX-License-Identifier: GPL-3.0-or-later
"""Bone Armor's and Cyclone Armor's staged overlays, run by game.exe's own code.

    uv run python armor_overlays.py [--mutation-check]
    uv run python armor_overlays.py inc > armor_overlays_cases.inc.new && mv armor_overlays_cases.inc.new ../../tests/armor_overlays_cases.inc
    uv run python armor_overlays.py inc-tick > armor_tick_cases.inc.new && mv armor_tick_cases.inc.new ../../tests/armor_tick_cases.inc
    uv run python armor_overlays.py inc-remove > armor_remove_cases.inc.new && mv armor_remove_cases.inc.new ../../tests/armor_remove_cases.inc

Three claims, each with its own run:

`stage`: the client's state functions FUN_004d8b90 (Bone Armor, States setfunc 6) and
FUN_004d8e60 (Cyclone Armor, setfunc 8), ECX the unit and EDX the state. They read stats
0x84 / 0x85 (the pool and its max) and the old tier 0x163 off the state's list
(FUN_006256b0, FUN_00625d00: scripted), write the new tier (FUN_00627150: recorded) and
add (FUN_00470390: recorded) or remove (FUN_004d8660, EBX the row: recorded) overlays.
FUN_004d8a60 / FUN_004d8d90, the clears, run for real. The States row (the table at
0x744304 +0xbc, 0x3c bytes) is a fake one: overlay1..4 at +2..+8, castoverlay at +0xa.

`tick`: the client's overlay tick FUN_00470c30 (ECX the unit) over a list of kind 3 / 4 / 7
nodes (the record's +0x2c, next at +0xa4): each node once a tick, the counter +0x18 by the
rate +0x14 against the frames +0x1c; at the wrap kind 3 loops, kind 4 is removed
(FUN_0046e040: unlinked here) for kind 3 overlays of its +8 and +0xc, kind 7 for a kind 4 of
row 0x8c with 0x8d / 0x8e. FUN_00470390 is a hook that puts the new node at the head as it
does (kind, row, +8..+0x10, rate << 4, frames x 256), so a node made in a pass is ticked in
it too (its stamp +0x2c, 0, isn't the tick's).

`remove`: FUN_004d8660 (EBX the row, the unit on the stack), the removal both set functions call, over a
list of kind 3 / 4 / 7 / 9 nodes: FUN_00664740 (the row's 1ofN: scripted) and, for each of the rows from
the row on, FUN_0046f0c0 for real, which unlinks (FUN_0046e040, as `tick`'s) the first node from the head
of that row, or a kind 4 / 9 naming it at +8 / +0xc; the Overlay.txt count at [0x744304]+0xbc0 and its
table +0xbbc are faked so its row check passes. So a drop in tier while a cast's kind 4 is up takes that
cast for its front and an older layer's back: the counts then needn't match the tier.

The rules d2d ports (components/rules/ui/overlays.hpp): rules::armor_calls, the ordered calls, and
rules::ArmorOverlays::stage / ::tick, which apply them to the list and tick it.

`--mutation-check` breaks the models one defect at a time and requires each to differ.
"""
import argparse
import random
import sys

import emu

BONE, CYCLONE = 0x4D8B90, 0x4D8E60
TICK = 0x470C30
STATE = 3
ROWS = {0x8C: (12, 16), 0x8D: (24, 16), 0x8E: (24, 16), 0x8F: (2, 4), 0x90: (2, 2),
        0xCF: (11, 16), 0xD0: (11, 16), 0xD1: (11, 16), 0xD2: (11, 16), 0xD3: (11, 16), 0xD4: (11, 16)}   # frames, AnimRate
BONE_ROW = (0x8D, 0x8E, 0x8F, 0x90, 0x8C)      # overlay1..4, castoverlay (States bonearmor)
CYCLONE_ROW = (0xCF, 0xD1, 0xD3, -1, -1)       # cyclonearmor1..3front
MUTATIONS = ("tier-round", "no-clear", "null-tiers", "fall-one", "cyclone-order", "no-same-pass", "kind4-back-first", "remove-no-named", "remove-one-row")


def tier(pool, top):
    """0x4d8c79..0x4d8ca2: 3, 2 under (max / 3) x 2, 1 under max / 3 (signed, toward zero)."""
    third = int(top / 3)
    out = 3 if pool >= third else 2
    return out - 1 if pool < third * 2 else out


def stage_model(bone, rows, pool, top, old, mutation=None):
    """The calls a set function makes: ('tier', t), ('rm', row), ('add', kind, row, p5, p6)."""
    new = tier(pool, top)
    if mutation == "tier-round":
        new = 3 if pool * 3 >= top * 2 else 2 if pool * 3 >= top else 1
    out = [("tier", new)]
    front, back, null1, null2, cast = rows
    if bone:
        if new > old:
            if mutation != "no-clear":
                for row in (cast, cast, cast, front, front, front, back, back, back, null1, null2):
                    if row != -1:
                        out.append(("rm", row))
            if null1 != -1 and new >= (2 if mutation == "null-tiers" else 3):
                out.append(("add", 7, null1, 0, 0))
            if null2 != -1 and new >= 2:
                out.append(("add", 7, null2, 0, 0))
            if cast != -1 and front != -1 and back != -1:
                out.append(("add", 4, cast, front, back))
        elif new < old:
            for _ in range(1 if mutation == "fall-one" else old - new):
                out += [("rm", row) for row in (front, back) if row != -1]
        return out
    one, two, three = rows[0], rows[1], rows[2]
    if new > old:
        if mutation != "no-clear":
            for row in (one, two, three):
                if row != -1:
                    out += [("rm", row), ("rm", row + 1)]
        order = ((three, 3), (two, 2), (one, 1)) if mutation != "cyclone-order" else ((one, 1), (two, 2), (three, 3))
        for row, need in order:
            if row != -1 and new >= need:
                out += [("add", 3, row, 0, 0), ("add", 3, row + 1, 0, 0)]
    else:                                             # 0x4d8f5b: jle, an equal tier too
        # Each row tested against 0, not -1 (0x4d9028): a missing one (-1) still removes row 0, its "+ 1".
        pair = lambda row: [("rm", r) for r in (row, row + 1) if r != -1]
        if three != 0 and new <= 2:
            out += pair(three)
        if two != 0 and new <= 1:
            out += pair(two)
        if one != 0 and one <= 1:                     # 0x4d906e compares the row, not the tier
            out += pair(one)
    return out


class StageRig:
    """A set function over its hooked neighbours."""

    def __init__(self):
        self.e = m = emu.Emu()
        data = m.alloc(0x1000)
        self.table = m.alloc(0x3C * 8)
        m.w32(data + 0xBC, self.table)
        m.w32(data + 0xC4, 8)
        m.w32(data + 0xBC0, 0x200)                        # Overlay.txt rows, for FUN_00470390's own test (hooked anyway)
        m.w32(0x744304, data)
        self.unit = m.alloc(0x100)
        self.stats, self.calls = {}, []
        m.hook(0x6256B0, lambda _: 0x4444, 2)
        m.hook(0x625D00, lambda cur: self.stats.get(cur.arg(1), 0) & 0xFFFFFFFF, 3)
        m.hook(0x627150, self._set, 4)
        m.hook(0x4D8660, self._remove, 1)
        m.hook(0x470390, self._add, 6)

    def _set(self, cur):
        if cur.arg(1) == 0x163:
            self.calls.append(("tier", emu_signed(cur.arg(2))))
        return 0

    def _remove(self, cur):
        row = emu_signed(cur.mu.reg_read(emu.UC_X86_REG_EBX))
        if row != -1:
            self.calls.append(("rm", row))
        return 0

    def _add(self, cur):
        row = emu_signed(cur.mu.reg_read(emu.UC_X86_REG_EDX))
        self.calls.append(("add", cur.arg(0), row, emu_signed(cur.arg(2)), emu_signed(cur.arg(3))))
        return 0

    def run(self, bone, rows, pool, top, old):
        m = self.e
        row = self.table + 0x3C * STATE
        m.mu.mem_write(row, bytes(0x3C))
        for k, value in enumerate(rows):
            m.mu.mem_write(row + 2 + 2 * k, (value & 0xFFFF).to_bytes(2, "little"))
        self.stats = {0x84: pool, 0x85: top, 0x163: old}
        self.calls = []
        m.call(BONE if bone else CYCLONE, ecx=self.unit, edx=STATE)
        return self.calls


class TickRig:
    """FUN_00470c30 over a node list it ticks, FUN_00470390 / FUN_0046e040 hooked to add and unlink."""

    def __init__(self):
        self.now = 1000
        emu.Emu.w_GetTickCount = lambda _emu: (self.now, 0)   # the import stubs bind the class's (emu.py)
        self.e = m = emu.Emu()
        self.unit = m.alloc(0x100)
        self.record = m.alloc(0x100)
        m.hook(0x463E10, lambda _: self.record, 0)
        m.hook(0x46E040, self._unlink, 2)
        m.hook(0x470390, self._add, 6)

    def head(self):
        return self.e.r32(self.record + 0x2C)

    def _unlink(self, cur):
        node, m = cur.arg(1), self.e
        prev, at = None, self.head()
        while at and at != node:
            prev, at = at, m.r32(at + 0xA4)
        if at:
            nxt = m.r32(at + 0xA4)
            m.w32(prev + 0xA4 if prev else self.record + 0x2C, nxt)
        return 0

    def make(self, kind, row, p5=-1, p6=-1, counter=0, stamp=0):
        m = self.e
        node = m.alloc(0xA8)
        frames, rate = ROWS[row]
        for off, value in ((0, kind), (4, row), (8, p5), (0xC, p6), (0x10, 0), (0x14, rate << 4),
                           (0x18, counter), (0x1C, frames * 256), (0x2C, stamp)):
            m.w32(node + off, value & 0xFFFFFFFF)
        m.w32(node + 0xA4, self.head())
        m.w32(self.record + 0x2C, node)
        return node

    def _add(self, cur):
        row = emu_signed(cur.mu.reg_read(emu.UC_X86_REG_EDX))
        self.make(cur.arg(0), row, emu_signed(cur.arg(2)), emu_signed(cur.arg(3)))
        return 0

    def nodes(self):
        out, at, m = [], self.head(), self.e
        while at:
            out.append((m.r32(at), emu_signed(m.r32(at + 4)), m.r32(at + 0x18)))
            at = m.r32(at + 0xA4)
        return out

    def run(self, start, ticks):
        """The list after each of `ticks` ticks, from `start` [(kind, row, p5, p6, counter)], newest first."""
        self.e.w32(self.record + 0x2C, 0)
        for kind, row, p5, p6, counter in reversed(start):
            self.make(kind, row, p5, p6, counter, stamp=1)
        out = []
        for _ in range(ticks):
            self.now += 40
            self.e.call(TICK, ecx=self.unit)
            out.append(self.nodes())
        return out


def tick_model(start, ticks, mutation=None):
    """FUN_00470c30 on kinds 3 / 4 / 7 as d2d ports it: the list after each tick, newest first."""
    nodes = [{"kind": k, "row": r, "p5": a, "p6": b, "counter": c, "stamp": 1} for k, r, a, b, c in start]
    out = []
    for now in range(ticks):
        while True:
            node = next((n for n in nodes if n["stamp"] != ("t", now)), None)
            if node is None:
                break
            node["stamp"] = ("t", now)
            frames, rate = ROWS[node["row"]]
            node["counter"] += rate << 4
            if node["counter"] < frames * 256:
                continue
            if node["kind"] == 3:
                node["counter"] -= frames * 256
                continue
            nodes.remove(node)
            stamp = ("t", now) if mutation == "no-same-pass" else 0
            fresh = lambda kind, row, a=-1, b=-1, stamp=stamp: {"kind": kind, "row": row, "p5": a, "p6": b, "counter": 0, "stamp": stamp}
            if node["kind"] == 4:
                order = (node["p6"], node["p5"]) if mutation == "kind4-back-first" else (node["p5"], node["p6"])
                for row in order:
                    if row != -1:
                        nodes.insert(0, fresh(3, row))
            elif node["kind"] == 7:
                nodes.insert(0, fresh(4, 0x8C, 0x8D, 0x8E))
        out.append([(n["kind"], n["row"], n["counter"]) for n in nodes])
    return out


def emu_signed(word):
    word &= 0xFFFFFFFF
    return word - 0x100000000 if word & 0x80000000 else word


def stage_cases(count, seed):
    rng = random.Random(seed)
    for _ in range(count):
        bone = rng.random() < 0.5
        rows = list(BONE_ROW if bone else CYCLONE_ROW)
        if rng.random() < 0.15:
            rows[rng.randrange(5)] = -1
        top = rng.choice((0, 1, 2, 3, 30, 99, 100, 301, rng.randint(1, 2000)))
        pool = rng.choice((0, top, top // 3, top // 3 - 1, 2 * (top // 3), 2 * (top // 3) - 1, rng.randint(0, max(top, 1))))
        yield bone, tuple(rows), pool, top, rng.choice((0, 1, 2, 3))


def tick_cases(count, seed):
    rng = random.Random(seed)
    for _ in range(count):
        start = []
        for _ in range(rng.randrange(4)):
            kind = rng.choice((3, 4, 7))
            row = {3: rng.choice((0x8D, 0x8E, 0xCF)), 4: 0x8C, 7: rng.choice((0x8F, 0x90))}[kind]
            frames, rate = ROWS[row]
            p5, p6 = (0x8D, 0x8E) if kind == 4 else (-1, -1)
            if kind == 4 and rng.random() < 0.2:
                p6 = -1
            start.append((kind, row, p5, p6, rng.randrange(frames * 256)))
        yield start, rng.randint(1, 40)


class RemoveRig(TickRig):
    """FUN_004d8660 over a node list: FUN_0046f0c0 for real, FUN_00664740 the case's 1ofN."""

    def __init__(self):
        super().__init__()
        m = self.e
        data = m.alloc(0x1000)
        m.w32(data + 0xBC0, 0x400)                        # Overlay.txt rows
        m.w32(data + 0xBBC, m.alloc(0x84 * 0x400))
        m.w32(0x744304, data)
        self.one_of_n = 1
        m.hook(0x664740, lambda _: self.one_of_n, 1)

    def remove(self, start, row, one_of_n):
        """The list (kind, row) newest first after FUN_004d8660(row) on `start` [(kind, row, p5, p6)]."""
        self.e.w32(self.record + 0x2C, 0)
        for kind, node_row, p5, p6 in reversed(start):
            self.make(kind, node_row, p5, p6)
        self.one_of_n = one_of_n
        self.e.call(0x4D8660, self.unit, regs={"ebx": row & 0xFFFFFFFF})
        return [(kind, node_row) for kind, node_row, _ in self.nodes()]


def remove_model(start, row, one_of_n, mutation=None):
    """d2d's ArmorOverlays removal (remove_first per row of the 1ofN)."""
    nodes = list(start)
    if row == -1:
        return [(kind, node_row) for kind, node_row, _, _ in nodes]
    for offset in range(max(one_of_n, 0)):
        want = row + offset
        for at, (kind, node_row, p5, p6) in enumerate(nodes):
            named = kind in (4, 9) and mutation != "remove-no-named" and (p5 == want or p6 == want)
            if node_row == want or named:
                del nodes[at]
                break
        if mutation == "remove-one-row":
            break
    return [(kind, node_row) for kind, node_row, _, _ in nodes]


def remove_cases(count, seed):
    rng = random.Random(seed)
    rows = (0x8C, 0x8D, 0x8E, 0x8F, 0x90, 0xCF, 0xD0)
    for _ in range(count):
        start = []
        for _ in range(rng.randrange(7)):
            kind = rng.choice((3, 3, 4, 7, 9))
            p5, p6 = (rng.choice(rows), rng.choice(rows)) if kind in (4, 9) else (-1, -1)
            start.append((kind, rng.choice(rows), p5, p6))
        yield start, rng.choice(rows + (-1,)), rng.choice((1, 1, 1, 2, 0))


def check(stage, tick, mutation=None, remover=None):
    wrong = []
    for case in remove_cases(1500, 5) if remover else ():
        if (got := remover.remove(*case)) != remove_model(*case, mutation):
            wrong.append(("remove", case, got))
    for case in stage_cases(3000, 1):
        if (got := stage.run(*case)) != stage_model(*case, mutation):
            wrong.append(("stage", case, got))
    for start, ticks in tick_cases(400, 2):
        if (got := tick.run(start, ticks)) != tick_model(start, ticks, mutation):
            wrong.append(("tick", (start, ticks), got[-1]))
    return wrong


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", nargs="?", default="check", choices=("check", "inc", "inc-tick", "inc-remove"))
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    stage, tick, remover = StageRig(), TickRig(), RemoveRig()
    if args.mode == "inc-remove":
        print("// Stock game.exe 1.14d, FUN_004d8660 -> FUN_0046f0c0; generated by tools/emu/armor_overlays.py inc-remove.")
        print("// up to 6 nodes (kind row p5 p6, kind 0 none), the row, its 1ofN, then the list after (kind row, kind 0 ends)")
        for start, row, one_of_n in remove_cases(600, 6):
            got = remover.remove(start, row, one_of_n)
            first = [x for node in start for x in node] + [0, -1, -1, -1] * (6 - len(start))
            after = [x for node in got for x in node] + [0, -1] * (6 - len(got))
            print(f"    {{ {{ {', '.join(map(str, first))} }}, {row}, {one_of_n}, {{ {', '.join(map(str, after))} }} }},")
        return 0
    if args.mode == "inc-tick":
        print("// Stock game.exe 1.14d, FUN_00470c30 on kinds 3 / 4 / 7; generated by tools/emu/armor_overlays.py inc-tick.")
        print("// up to 3 nodes (kind row p5 p6 counter, kind 0 none), the ticks, then the list after (kind row counter, kind 0 ends)")
        for start, ticks in tick_cases(400, 4):
            got = tick.run(start, ticks)[-1]
            first = [x for node in start for x in node] + [0, -1, -1, -1, 0] * (3 - len(start))
            after = [x for node in got for x in node] + [0, -1, 0] * (8 - len(got))
            assert len(got) <= 8
            print(f"    {{ {{ {', '.join(map(str, first))} }}, {ticks}, {{ {', '.join(map(str, after))} }} }},")
        return 0
    if args.mode == "inc":
        print("// Stock game.exe 1.14d, FUN_004d8b90 / FUN_004d8e60's calls; generated by tools/emu/armor_overlays.py inc.")
        print("// bone, overlay1..4, castoverlay, pool, max, old tier, then calls: 0 tier t, 1 rm row, 2 add kind row p5 p6 (-1 ends)")
        for bone, rows, pool, top, old in stage_cases(1500, 3):
            flat = []
            for call in stage.run(bone, rows, pool, top, old):
                flat += {"tier": [0, call[1], 0, 0, 0], "rm": [1, call[1], 0, 0, 0], "add": [2, *call[1:]]}[call[0]]
            flat += [-1] * (5 * 20 - len(flat))
            print(f"    {{ {int(bone)}, {{ {', '.join(map(str, rows))} }}, {pool}, {top}, {old}, {{ {', '.join(map(str, flat))} }} }},")
        return 0
    wrong = check(stage, tick, remover=remover)
    if wrong:
        for kind, case, got in wrong[:8]:
            print(f"differ {kind} {case}: game.exe {got}")
        sys.exit(f"{len(wrong)} cases differ")
    print("ok: 3000 set-function cases, 400 tick runs and 1500 removals, no difference")
    if args.mutation_check:
        for name in MUTATIONS:
            if not check(stage, tick, name, remover):
                sys.exit(f"mutation {name} was not caught")
            print(f"mutation {name}: failed as required")
    return 0


if __name__ == "__main__":
    sys.exit(main())
