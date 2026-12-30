# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00647320, the item skill entries (Skills.cpp): one per item and skill, as the oracle.

    D2_MPQ_DIR=/path/to/mpqs uv run python item_skill_grant.py [--mutation-check]
    uv run python item_skill_grant.py inc > ../../tests/item_skill_grant_cases.inc

Stdcall, `ret 0x18`: unit, item id, skill, level, charges, remove. It works on the unit's skill list (+0xa8:
+4 first node, +8 left, +0xc right, +0x10 used; a node is +0 row, +4 next, +8 mode, +0x28 level, +0x34 item id,
+0x38 charges, +0x3c 1). Run on a made-up list and a made-up Skills table (row +0 id, +0x10 the mode byte).
Hooked, arguments checked: the pool alloc and free (FUN_0040b430 / FUN_0040b480) and the left / right hand reset
(FUN_00643bc0 / FUN_00643c50, unit, 0, -1). The CRT memset runs. The guards are run too: a null unit, a unit
that isn't a player, level 0 or less, a skill outside the table, no skill list.

d2d's side is charged_skills (tests/game/test_item_skill_grant.cpp): `inc` freezes grant sequences with no two grants of
one (item, skill), the only kind d2d is claimed for; a repeat overwrites level and charges here, and d2d keeps the
first (docs/research/re/skills-core-verified.md).
"""
import random
import sys

from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

GRANT, ROWS, ROW, FILE = 0x647320, 64, 0x23C, 0x6DAB88
MODES = {7, 8, 10, 11, 18}


def check(what, got, want):
    """Raise unless got is want."""
    if got != want:
        raise AssertionError(f"{what}: got {got!r}, want {want!r}")


class Game:
    """game.exe's function under Unicorn, its callees hooked."""
    def __init__(self, exe=None):
        """Lay out the memory and hook the callees."""
        e = self.e = emu.Emu(exe)
        tables, rows = e.alloc(0x1000), e.alloc(ROWS * ROW)
        e.w32(0x744304, tables)
        e.w32(tables + 0xBA0, ROWS)
        e.w32(tables + 0xB98, rows)
        self.rows, self.mode = rows, {}
        for i in range(ROWS):
            self.mode[i] = (0, 7, 8, 9, 10, 11, 12, 18, 0x80)[i % 9]
            e.w32(rows + i * ROW, i)
            e.mu.mem_write(rows + i * ROW + 0x10, bytes([self.mode[i]]))
        self.unit, self.list = e.alloc(0x100), e.alloc(0x40)
        self.brk, self.calls = e.brk, []

        def alloc(h):
            """FUN_0040b430: a dirty block, so the memset shows."""
            check("alloc", (h.mu.reg_read(UC_X86_REG_EDX), h.arg(0), h.arg(1), h.arg(2)), (0x40, FILE, 0x5FE, 0))
            node = h.alloc(0x40, zero=False)
            h.mu.mem_write(node, b"\xcc" * 0x40)
            self.calls.append("alloc")
            return node

        def free(h):
            """FUN_0040b480."""
            check("free", (h.arg(0), h.arg(1), h.arg(2)), (FILE, 0x5E7, 0))
            self.calls.append(("free", h.mu.reg_read(UC_X86_REG_EDX)))
            return 0

        def hand(name):
            """A hand reset hook that logs its name."""
            def run(h):
                """FUN_00643bc0 / FUN_00643c50."""
                check(name, (h.arg(0), h.arg(1), h.arg(2)), (self.unit, 0, 0xFFFFFFFF))
                self.calls.append(name)
                return 0
            return run

        e.hook(0x40B430, alloc, 3)
        e.hook(0x40B480, free, 3)
        e.hook(0x643BC0, hand("left"), 3)
        e.hook(0x643C50, hand("right"), 3)

    def node(self, skill, item):
        """A skill node of that row and item."""
        e = self.e
        node = e.alloc(0x40)
        entry = e.view("skill_entry", node)
        entry.row, entry.item = self.rows + skill * ROW, item
        return node

    def reset(self, left=(0, -1), right=(0, -1), used=None):
        """An empty list; the hands' skills as (skill, item id)."""
        e = self.e
        e.brk = self.brk
        e.mu.mem_write(self.unit, bytes(0x100))
        e.mu.mem_write(self.list, bytes(0x40))
        e.view("unit", self.unit).skills = self.list
        hands = e.view("skill_list", self.list)
        hands.left, hands.right = self.node(*left), self.node(*right)
        if used is not None:
            hands.used = self.node(used, -1)

    def grant(self, item, skill, level, charges, remove=0, unit=None):
        """One FUN_00647320 call; answers the hooked calls it made."""
        e = self.e
        self.calls = []
        e.call(GRANT, self.unit if unit is None else unit, item, skill, level, charges, remove, limit=100000)
        check("returned", e.mu.reg_read(UC_X86_REG_EIP), emu.RET_MAGIC)
        return self.calls

    def entries(self):
        """The list as (item, skill, level, charges, mode, +0x3c)."""
        e, out, node = self.e, [], self.e.r32(self.list + 4)
        while node:
            row = e.r32(node)
            out.append((e.s32(node + 0x34), e.r32(row), e.s32(node + 0x28), e.s32(node + 0x38), e.r32(node + 8),
                        e.r32(node + 0x3C)))
            node = e.r32(node + 4)
        return out


class Model:
    """The list as this module reads it; `bug` breaks it for --mutation-check."""

    def __init__(self, mode, left=(0, -1), right=(0, -1), used=None, bug=None):
        """Start from the same hands and used skill."""
        self.mode, self.left, self.right, self.used, self.bug = mode, left, right, used, bug
        self.list = []

    def grant(self, item, skill, level, charges, remove=0):
        """The same grant on the model's list."""
        if level <= 0 and self.bug != "level0" or not 0 <= skill < ROWS:
            return []
        same = [n for n in self.list if n[1] == skill and (n[0] == item or self.bug == "any item")]
        if not remove:
            if same:
                if self.bug != "first wins":
                    same[0][2:4] = [level, charges]
                return []
            mode = self.mode[skill] if self.mode[skill] in MODES or self.bug == "mode kept" else 10
            node = [item, skill, level, charges, mode, 1]
            self.list.insert(0 if self.bug == "prepend" else len(self.list), node)
            return ["alloc"]
        calls = []
        if (skill, item) == self.left and self.bug != "hand kept":
            calls.append("left")
        if (skill, item) == self.right and self.bug != "hand kept":
            calls.append("right")
        if skill == self.used:
            self.used = None
        if same:
            self.list.remove(same[0])
            calls.append("freed")
        return calls

    def entries(self):
        """The model's list, in the same shape."""
        return [tuple(n) for n in self.list]


def scripts(count, seed):
    """Random grant and remove sequences."""
    rng = random.Random(seed)
    for _ in range(count):
        hands = [(rng.randrange(6), rng.randrange(-1, 3)) for _ in range(2)]
        used = rng.choice((None, rng.randrange(6)))
        steps = [(rng.randrange(3), rng.choice((rng.randrange(6), rng.randrange(ROWS), -1, ROWS)),
                  rng.choice((-1, 0, 1, 5, 63)), rng.choice((1, 2, 30, 255)), int(rng.random() < 0.3))
                 for _ in range(rng.randrange(1, 12))]
        yield hands[0], hands[1], used, steps


def run(game, bug=None, count=3000):
    """Run every sequence against the model; answers how many."""
    for left, right, used, steps in scripts(count, 647320):
        game.reset(left, right, used)
        model = Model(game.mode, left, right, used, bug)
        for step in steps:
            calls = [("freed" if isinstance(c, tuple) else c) for c in game.grant(*step)]
            check(f"calls of {step}", calls, model.grant(*step))
            check(f"list after {step}", game.entries(), model.entries())
            check("used cleared", game.e.r32(game.list + 0x10) == 0, model.used is None)
    return count


def guards(game):
    """Nothing happens for a null unit, a non-player or a unit with no list."""
    for spoil in ("null", "type", "list"):
        game.reset()
        if spoil == "type":
            game.e.view("unit", game.unit).type = 1
        if spoil == "list":
            game.e.view("unit", game.unit).skills = 0
        check(spoil, game.grant(1, 2, 3, 4, unit=0 if spoil == "null" else None), [])
        check(spoil + " list", game.entries(), [])
    return 3


def frozen(count=200):
    """Sequences with one grant per (item, skill), item by item."""
    rng = random.Random(54)
    for _ in range(count):
        pairs = rng.sample([(item, skill) for item in range(3) for skill in range(1, 5)], rng.randrange(1, 8))
        pairs.sort(key=lambda pair: pair[0])   # d2d walks item by item
        yield [(item, skill, rng.choice((1, 2, 17, 63)), rng.choice((1, 2, 30, 255))) for item, skill in pairs]


def inc(game):
    """Print the frozen cases the C++ test includes."""
    print("// Stock game.exe 1.14d, FUN_00647320; generated by tools/emu/item_skill_grant.py inc.")
    print("// each case: the grants {item, skill, level, charges} in order, then the list game.exe holds after them")
    for steps in frozen():
        game.reset()
        for step in steps:
            game.grant(*step)

        def spell(rows):
            """The first four fields as C++ braces."""
            return ", ".join("{ %d, %d, %d, %d }" % tuple(row[:4]) for row in rows)
        print(f"    {{ {{ {spell(steps)} }}, {{ {spell(game.entries())} }} }},")


if __name__ == "__main__":
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    game = Game(exe)
    if args == ["inc"]:
        inc(game)
    elif args in ([], ["--mutation-check"]):
        print(f"ok: {run(game)} FUN_00647320 sequences, {guards(game)} guards")
        if args:
            for bug in ("first wins", "any item", "prepend", "mode kept", "hand kept", "level0"):
                try:
                    run(game, bug)
                except AssertionError:
                    print(f"caught: {bug}")
                else:
                    raise SystemExit(f"NOT caught: {bug}")
            print("mutation check ok")
    else:
        sys.exit(__doc__)
