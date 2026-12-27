# SPDX-License-Identifier: GPL-3.0-or-later
"""The merc's item packet, C->S 0x61: what FUN_0054d430 and FUN_0054d130 check.

    export D2_MPQ_DIR=/path/to/d2
    uv run python merc_item_packet.py
    uv run python merc_item_packet.py --mutation-check

game.exe's own FUN_0054d430 and FUN_0054d130 run, with FUN_00535060 and
FUN_0063c1e0 real. Hooked, not claimed: the trade check FUN_005678a0, the
player's current skill FUN_00620250, the dead test FUN_005541b0, the merc
lookup FUN_00574ec0, the near-room test FUN_0065a590, the cursor item's quest
byte FUN_00628cd0, the equip FUN_0054d230 (merc_wear.py runs it), the merc's
slot item FUN_0063bde0, FUN_0063ad90, FUN_006221a0 and, to stop FUN_0054d130
once past its checks, FUN_0063be30. d2d is not run.
"""
# gaps-runs: 0x54d430 0x54d130
import itertools
import struct
import sys

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX

LIMIT = 100000
MUTANTS = ("no_skill_gate", "no_dead_gate", "far_merc", "quest_item", "switch_slot", "any_mode", "classic")


def need(cond, what):
    """Stop the run on something the reading doesn't expect (python -O keeps it)."""
    if not cond:
        raise SystemExit(f"merc_item_packet: {what}")


class Moved(Exception):
    """FUN_0054d130 passed its checks: it is taking the item off."""


class Game:
    """game.exe with a player, its merc, a cursor item and the merc's item."""

    def __init__(self, exe=None):
        """Plant the units and hook the rest."""
        e = self.e = emu.Emu(exe=exe)
        self.game, self.player, self.merc = e.alloc(0x2000), e.alloc(0x200), e.alloc(0x200)
        self.inv, self.merc_inv, self.pdata = e.alloc(0x40), e.alloc(0x40), e.alloc(0x100)
        self.held, self.worn, self.pkt = e.alloc(0x100), e.alloc(0x100), e.alloc(0x40)
        e.w32(self.player + 0x60, self.inv)
        e.w32(self.merc + 0x60, self.merc_inv)
        e.w32(self.inv, 0x01020304)                     # FUN_0063c1e0's magic
        e.w32(self.merc, 1)
        e.w32(self.held, 4)
        e.w32(self.worn, 4)
        self.case, self.events = None, []
        reg = e.mu.reg_read

        def dead(_):
            """FUN_005541b0(unit in ECX)."""
            unit = reg(UC_X86_REG_ECX)
            need(unit in (self.player, self.merc), "dead unit")
            return int(self.case["player_dead" if unit == self.player else "merc_dead"])

        def find(_):
            """FUN_00574ec0(game, player, 7, 0): the hired merc."""
            need((reg(UC_X86_REG_ECX), reg(UC_X86_REG_EDX), e.arg(0), e.arg(1)) == (self.game, self.player, 7, 0), "merc args")
            return self.merc if self.case["merc"] else 0

        def near(_):
            """FUN_0065a590(merc, player): the merc's room near the player's."""
            need((e.arg(0), e.arg(1)) == (self.merc, self.player), "near args")
            return int(self.case["near"])

        def equip(_):
            """FUN_0054d230(game, player), the item in EAX, the merc in ECX."""
            need((reg(UC_X86_REG_ECX), reg(UC_X86_REG_EAX)) == (self.merc, self.held), "equip registers")
            need((e.arg(0), e.arg(1)) == (self.game, self.player), "equip args")
            self.events.append("equip")
            return 1

        def slot_item(_):
            """FUN_0063bde0(merc inventory, slot)."""
            need(e.arg(0) == self.merc_inv and e.arg(1) == self.case["slot"], "slot args")
            return self.worn if self.case["mode"] is not None else 0

        def moved(_):
            """FUN_0063be30: the first change once FUN_0054d130 takes the item."""
            raise Moved

        e.hook(0x5678A0, lambda _: int(self.case["trading"]), 1)
        e.hook(0x620250, lambda _: int(self.case["skill"]), 1)
        e.hook(0x5541B0, dead, 0)
        e.hook(0x574EC0, find, 2)
        e.hook(0x65A590, near, 2)
        e.hook(0x628CD0, lambda _: int(self.case["quest"]), 1)
        e.hook(0x54D230, equip, 2)
        e.hook(0x63BDE0, slot_item, 2)
        e.hook(0x63AD90, lambda _: self.worn, 2)
        e.hook(0x6221A0, lambda _: self.pdata, 1)
        e.hook(0x63BE30, moved, 2)

    def run(self, case, size=3):
        """One 0x61 [u16 slot]: ("taken" or the return, the events)."""
        e = self.e
        self.case, self.events = case, []
        e.w32(self.game + 0x70, int(case["expansion"]))
        e.w32(self.inv + 0x20, self.held if case["held"] else 0)
        e.w32(self.worn + 0x10, case["mode"] or 0)
        e.mu.mem_write(self.pkt, struct.pack("<BH", 0x61, case["slot"]))
        try:
            got = e.call(0x54D430, self.pkt, size, ecx=self.game, edx=self.player, limit=LIMIT)
        except Moved:
            got = "taken"
        return got, self.events


def cases():
    """Each gate off one at a time against every hand and slot, then the slot's item."""
    plain = dict(expansion=True, trading=False, skill=False, player_dead=False, merc=True, merc_dead=False, near=True,
                 held=False, quest=False, slot=1, mode=1)
    off = ({}, {"expansion": False}, {"trading": True}, {"skill": True}, {"player_dead": True}, {"merc": False},
           {"merc_dead": True}, {"near": False}, {"quest": True})
    for change, held, slot, mode in itertools.product(off, (False, True), (0, 1, 4, 10, 11, 12, 300), (None, 0, 1, 2)):
        yield dict(plain, held=held, slot=slot, mode=mode, **change)


def model(case, mutant=""):
    """The reading of the two functions."""
    if not case["expansion"] and mutant != "classic":
        return 3, []
    # FUN_00535060: an item in hand is busy; then a trade stops it.
    if case["held"] and case["trading"]:
        return 3, []
    if (case["skill"] and mutant != "no_skill_gate") or (case["player_dead"] and mutant != "no_dead_gate"):
        return 0, []
    if not case["merc"] or case["merc_dead"] or (not case["near"] and mutant != "far_merc"):
        return 0, []
    if case["held"]:
        if case["quest"] and mutant != "quest_item":
            return 0, []
        return 0, ["equip"]                              # the slot sent is not read
    if not case["slot"]:
        return 0, []
    if not 1 <= case["slot"] <= (12 if mutant == "switch_slot" else 10):
        return 3, []
    if case["mode"] is None or (case["mode"] != 1 and mutant != "any_mode"):
        return 2, []
    return "taken", []


def run(game, mutant=""):
    """Every case and the wrong lengths: the case count."""
    count = 0
    for case in cases():
        got, want = game.run(case), model(case, mutant)
        need(got == want, f"{case}: game {got}, reading {want}")
        count += 1
    for size in (2, 4):
        need(game.run(next(cases()), size) == (3, []), f"length {size}")
        count += 1
    return count


def main():
    """Run the reading against game.exe, or the mutants against it."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    game = Game(exe)
    if args == ["--mutation-check"]:
        print(f"ok: {run(game)} cases")
        for mutant in MUTANTS:
            try:
                run(game, mutant)
            except SystemExit:
                print(f"caught: {mutant}")
                continue
            raise SystemExit(f"merc_item_packet: mutant {mutant} was not caught")
    elif not args:
        print(f"ok: {run(game)} cases, game.exe as read")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
