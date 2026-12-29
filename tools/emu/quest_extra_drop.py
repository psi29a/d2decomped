# SPDX-License-Identifier: GPL-3.0-or-later
"""A coded extra drop (gold, potions, quest parts' piles), by game.exe's own FUN_00585970.

    export D2_MPQ_DIR=/path/to/d2
    uv run python quest_extra_drop.py [--mutation-check]
    uv run python quest_extra_drop.py inc > ../../tests/game/quest_extra_drop_cases.inc

`inc` prints the C++ test's frozen cases.

FUN_00585970 and the item level FUN_00558200 run for real. Hooked, their
arguments checked: the code lookup FUN_00633680, the object's spot and room,
its level FUN_0061a1b0, the area level FUN_0061dca0 (difficulty, expansion),
the floor search FUN_00555da0 and the item's making FUN_00558d90. Over unknown
codes, floors, area levels and qualities: the request's fields.
"""
# gaps-runs: 0x585970 0x558200
import itertools
import struct
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

DROP = 0x585970
MUTANTS = ("floor_ignored", "level_zero", "quality_dropped")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"quest_extra_drop: {what}")


def observe(exe=None):
    """Each case (class or -1, floor, area level, quality, difficulty) with game.exe's request or None."""
    e = emu.Emu(exe=exe)
    game, body, room = (e.alloc(0x200) for _ in range(3))
    e.w32(body, 2)
    e.w32(body + 0x80, game)
    now, made = {}, []

    def lookup(e):
        """FUN_00633680(code): the class, or -1."""
        need(e.arg(0) == 0x20646C67, "code")
        return now["class"] & 0xFFFFFFFF

    def spot(e):
        """FUN_00620870(object, &spot)."""
        e.mu.mem_write(e.arg(1), struct.pack("<ii", 31, 47))
        return 0

    def floor(e):
        """FUN_00555da0(room, &spot, &landing, 1, 1)."""
        need(e.mu.reg_read(UC_X86_REG_ECX) == room, "floor room")
        need(struct.unpack("<ii", e.read(e.mu.reg_read(UC_X86_REG_EDX), 8)) == (31, 47), "floor spot")
        e.mu.mem_write(e.arg(0), struct.pack("<ii", 33, 50))
        return room if now["floor"] else 0

    def level(e):
        """FUN_0061dca0(level, difficulty, expansion)."""
        need((e.arg(0), e.arg(1), e.arg(2)) == (39, now["difficulty"], 1), "area level args")
        return now["alvl"]

    def make(e):
        """FUN_00558d90(game, request, 0)."""
        need((e.mu.reg_read(UC_X86_REG_ECX), e.arg(0)) == (game, 0), "make args")
        request = e.mu.reg_read(UC_X86_REG_EDX)
        need((e.r32(request), e.r32(request + 8)) == (body, game), "request dropper")
        fields = struct.unpack("<7I", e.read(request + 0xC, 28))
        need(fields[6] == room, "request room")
        made.append(fields[:6] + (e.r32(request + 0x30),))
        return 1

    e.hook(0x633680, lookup, 1)
    e.hook(0x620870, spot, 2)
    e.hook(0x620BB0, lambda e: room, 1)
    e.hook(0x61A1B0, lambda e: 39, 1)
    e.hook(0x61DCA0, level, 3)
    e.hook(0x555DA0, floor, 3)
    e.hook(0x558D90, make, 1)
    for klass, has_floor, alvl, quality, difficulty in itertools.product((-1, 0x123), (0, 1), (0, 1, 2, 28, 99), (0, 2, 4), (0, 2)):
        now.update({"class": klass, "floor": has_floor, "alvl": alvl, "difficulty": difficulty})
        made.clear()
        e.mu.mem_write(game + 0x6D, bytes([difficulty]))
        e.w32(game + 0x70, 1)
        e.call(DROP, 0x20646C67, quality, ecx=game, edx=body)
        need(len(made) <= 1, f"items {made}")
        yield (klass, has_floor, alvl, quality, difficulty), made[0] if made else None


def model(case, mutant=None):
    """The reading: (ilvl +0xc, +0x10, class +0x14, mode +0x18, x, y, quality +0x30), or None."""
    klass, has_floor, alvl, quality, _difficulty = case
    if klass == -1 or (not has_floor and mutant != "floor_ignored"):
        return None
    ilvl = 0 if mutant == "level_zero" else max(alvl, 1)
    return ilvl, 0, klass, 3, 33, 50, 0 if mutant == "quality_dropped" else quality


def inc(exe=None):
    """Print the cases tests/game/test_object_oracles.cpp freezes: whether an item is made, and its level.
    Quality 0 alone, as d2d's extra drops ask it."""
    print("// game.exe's FUN_00585970 (tools/emu/quest_extra_drop.py inc), no quality asked: code known, floor")
    print("// found, area level; then item made, its item level.")
    for (klass, has_floor, alvl, quality, difficulty), made in observe(exe):
        if difficulty == 0 and quality == 0:
            print(f"    {{ {int(klass != -1)}, {has_floor}, {alvl}, {int(made is not None)}, {made[0] if made else 0} }},")

def main():
    """Run the check, with --mutation-check the mutants too."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args == ["inc"]:
        inc(exe)
        return
    if args not in ([], ["--mutation-check"]):
        sys.exit(__doc__)
    seen = list(observe(exe))
    wrong = [(case, got, model(case)) for case, got in seen if got != model(case)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(seen)} extra drop cases")
    if args:
        for mutant in MUTANTS:
            caught = sum(got != model(case, mutant) for case, got in seen)
            need(caught, f"mutant {mutant} was not caught")
            print(f"caught: {mutant}: {caught} cases")


if __name__ == "__main__":
    main()
