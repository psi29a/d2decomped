# SPDX-License-Identifier: GPL-3.0-or-later
"""Which hand's ammunition an attack has and spends, and whether Attack starts, by game.exe 1.14d's own code.

    D2_MPQ_DIR=/path/to/data uv run python ammo_pick.py [--mutation-check] [--inc > ../../tests/ammo_pick_cases.inc]

Per loadout (a kind in the right and left hand, a count for each stack) it runs FUN_004c5f30 (ECX the unit,
`ret 4`: Attack's start on the client), FUN_004c54f0 and FUN_0056c4e0 (ECX the unit: ammunition left, the
client's and the server's) and FUN_0056c3f0 (ECX game, EDX the unit: the hand it spends from). Only loadouts
with one weapon at most: with two, which one is current is FUN_00535bc0's choice by the skill, not run here.
The current skill is Attack and no item has a stat.
Hooked (the items' and unit's traits, not the claim): FUN_00535bc0 and FUN_00623990 (the current weapon),
FUN_0064f460 (a bow's or crossbow's weapon class), FUN_0063bde0 (the hand's item), FUN_00629bb0 (ItemTypes),
FUN_0062e6f0 (shoots), FUN_006289f0 (stackable), FUN_0062ba80 (throwable), FUN_00625500 (a stat: 0),
FUN_00620250 and FUN_00643ce0 (the skill), FUN_0062a310 (the stack has some left), FUN_0056c310 (the spend,
recorded). d2d's side is d2d::game::Fight::ammo_index and potion_wielded (tests/game/test_ammo_pick.cpp).
--mutation-check patches the bodies' bytes four ways; each must change an answer.
"""
# gaps-runs: 004c54f0, 004c5f30, 0056c3f0, 0056c4e0
import sys

from emu import Emu

START, CLIENT_HAS, SERVER_HAS, SPEND = 0x4c5f30, 0x4c54f0, 0x56c4e0, 0x56c3f0
NONE, BOW, XBOW, ARROWS, BOLTS, KNIFE, POTION, SWORD, SHIELD = range(9)
ITEM_TYPES = {BOW: {0x1b}, XBOW: {0x23}, POTION: {0x26}}
BOWS, STACKS, WEAPONS = (BOW, XBOW), (ARROWS, BOLTS, KNIFE, POTION), (BOW, XBOW, KNIFE, POTION, SWORD)
RIGHT, LEFT = 4, 5                                   # body slots
UNIT, INVENTORY, NODE = 0x100000, 0x200000, 0x300000
HANDS = {RIGHT: 0x400000, LEFT: 0x500000}
# {what: (address, the bytes there, the mutant's)}
MUTANTS = {
    "a throwing potion starts": (0x4c5f64, "75e2", "9090"),
    "any hand's item spent": (0x56c45b, "7533", "9090"),
    "the quiver not looked for in the left hand": (0x56c491, "05", "04"),
    "the client takes any hand's item": (0x4c551e, "c745fc01000000", "c745fc00000000"),
}


def loadouts():
    """(right kind, left kind, right count, left count): every hand pair with one weapon at most."""
    pairs = [(a, b) for a in range(9) for b in range(9)
             if not (a in WEAPONS and b in WEAPONS) and not (a == b == SHIELD)
             and not (a in BOWS and b not in (NONE, ARROWS, BOLTS)) and not (b in BOWS and a not in (NONE, ARROWS, BOLTS))]
    return [(a, b, p, q) for a, b in pairs for p in ((0, 5) if a in STACKS else (0,)) for q in ((0, 5) if b in STACKS else (0,))]


class Rig:
    """game.exe with the item and unit traits answered from the case."""

    def __init__(self):
        """Plant the unit and hook the traits."""
        e = self.e = Emu()
        self.case, self.spent = None, 0
        unit = self.unit = e.alloc(0x100)
        e.w32(unit + 0x60, INVENTORY)
        e.hook(0x535bc0, lambda _e: self.weapon(), 0)
        e.hook(0x623990, lambda _e: self.weapon(), 2)
        e.hook(0x64f460, lambda _e: int(any(k in BOWS for k in self.case[:2])), 1)
        e.hook(0x63bde0, lambda e: HANDS[e.arg(1)] if self.kind(HANDS[e.arg(1)]) else 0, 2)
        e.hook(0x629bb0, lambda e: int(e.arg(1) in ITEM_TYPES.get(self.kind(e.arg(0)), ())), 2)
        e.hook(0x62e6f0, lambda e: int(self.kind(e.arg(0)) in BOWS), 1)
        e.hook(0x6289f0, lambda e: int(self.kind(e.arg(0)) in STACKS), 1)
        e.hook(0x62ba80, lambda e: int(self.kind(e.arg(0)) in (KNIFE, POTION)), 1)
        e.hook(0x625500, lambda _e: 0, 3)
        e.hook(0x620250, lambda _e: NODE, 1)
        e.hook(0x643ce0, lambda _e: 0, 3)
        e.hook(0x62a310, lambda e: int(self.case[2 if e.arg(0) == HANDS[RIGHT] else 3] > 0), 1)
        e.hook(0x56c310, self.spend, 1)

    def kind(self, item):
        """The case's kind of the item in that hand."""
        if item == 0:                                  # the body asks a null weapon's type too
            return NONE
        if item not in HANDS.values():
            raise SystemExit(f"ammo_pick: asked about {item:x} for {self.case}")
        return self.case[0 if item == HANDS[RIGHT] else 1]

    def weapon(self):
        """The one weapon worn, else 0."""
        return next((HANDS[slot] for slot in (RIGHT, LEFT) if self.case[slot - RIGHT] in WEAPONS), 0)

    def spend(self, e):
        """FUN_0056c310's hook: note which hand's item is spent."""
        self.spent = next(slot for slot, item in HANDS.items() if item == e.arg(0))
        return 1

    def run(self, case):
        """(Attack starts, the client's answer, the server's, the slot spent or 0)."""
        self.case, self.spent = case, 0
        start = self.e.call(START, 0, ecx=self.unit, require_return=True)
        client = self.e.call(CLIENT_HAS, ecx=self.unit, require_return=True)
        server = self.e.call(SERVER_HAS, ecx=self.unit, require_return=True)
        self.e.call(SPEND, ecx=0x1000, edx=self.unit, require_return=True)
        return (start, client, server, self.spent)


def main():
    """Run the sweep, print the frozen rows or run the mutants."""
    if set(sys.argv[1:]) - {"--mutation-check", "--inc"}:
        sys.exit(__doc__)
    rig = Rig()
    every = loadouts()
    got = [rig.run(case) for case in every]
    if any(len({answers[i] for answers in got}) < 2 for i in range(4)):
        sys.exit("ammo_pick: an answer never changes: the sweep checks nothing")
    if "--inc" in sys.argv:
        print("// Stock game.exe 1.14d; generated by tools/emu/ammo_pick.py.")
        print("// { right kind, left kind, right count, left count, Attack starts, client has, server has, slot spent }")
        print("inline constexpr Case kCases[] = {")
        for case, answers in zip(every, got, strict=True):
            print("    { " + ", ".join(str(v) for v in (*case, *answers)) + " },")
        print("};")
        return
    print(f"ok: {len(every)} loadouts")
    if "--mutation-check" not in sys.argv:
        return
    for what, (address, was, mutant) in MUTANTS.items():
        old, new = bytes.fromhex(was), bytes.fromhex(mutant)
        if rig.e.read(address, len(old)) != old:
            sys.exit(f"ammo_pick: {address:#x} is not {was}")
        rig.e.mu.mem_write(address, new)
        rig.e.mu.ctl_remove_cache(address, address + len(new))
        differ = sum(rig.run(case) != want for case, want in zip(every, got, strict=True))
        rig.e.mu.mem_write(address, old)
        rig.e.mu.ctl_remove_cache(address, address + len(old))
        if not differ:
            sys.exit(f"ammo_pick: mutant not caught: {what}")
        print(f"caught: {what} ({differ} loadouts)")


if __name__ == "__main__":
    main()
