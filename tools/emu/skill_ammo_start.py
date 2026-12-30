# SPDX-License-Identifier: GPL-3.0-or-later
"""The ammo check a skill's start makes (FUN_0056c4e0), the client's (FUN_004c54f0) and Throw's client start
(FUN_004c5f70), as the oracle.

    D2_MPQ_DIR=/path/to/mpqs uv run python skill_ammo_start.py [--mutation-check]

All three: ECX the unit. Exhaustive over: the skill's weapon (right hand, left hand, another item, none), whether it
shoots, the used skill (0 Attack or another), the weapon's stat 157, and per hand: empty, or an item stackable or
not, of a Throwable type or not, with stat 125 or not, with some left or not. Every callee is hooked, its arguments
checked: the skill's weapon (FUN_00535bc0, the client's FUN_00623990), Shoots (FUN_0062e6f0), the used skill's node
and id (FUN_00620250, FUN_00643ce0), the stat read (FUN_00625500), the hand's item (FUN_0063bde0), stackable
(FUN_006289f0), Throwable (FUN_0062ba80) and some left (FUN_0062a310, verified by items_traces2.py).

No d2d function is run against this: Fight::ammo_index is private and reads game data
(docs/research/re/skills-core-verified.md).
"""
import itertools
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP

import emu

SERVER, CLIENT, CLIENT_THROW, FILE = 0x56C4E0, 0x4C54F0, 0x4C5F70, 0x6DAB88


def check(what, got, want):
    """Raise unless got is want."""
    if got != want:
        raise AssertionError(f"{what}: got {got!r}, want {want!r}")


class Game:
    """game.exe's function under Unicorn, its callees hooked."""
    def __init__(self, exe=None):
        """Lay out the memory and hook the callees."""
        e = self.e = emu.Emu(exe)
        self.unit, self.inventory, self.node = e.alloc(0x100), e.alloc(0x10), e.alloc(0x40)
        self.right, self.left, self.other = (e.alloc(0x40) for _ in range(3))
        e.w32(self.unit + 0x60, self.inventory)
        self.case, self.line, self.asked = None, 0, []

        def hand(item):
            """Which hand an item's pointer is."""
            return 0 if item == self.right else 1

        def held(item):
            """The case's facts for a hand's item."""
            check("a hand's item", item in (self.right, self.left), True)
            return self.case["hands"][hand(item)]

        def weapon_pointer():
            """The skill's weapon in this case."""
            return (self.right, self.left, self.other, 0)[self.case["weapon"]]

        def weapon(h):
            """FUN_00535bc0."""
            check("weapon of", h.mu.reg_read(UC_X86_REG_ECX), self.unit)
            return weapon_pointer()

        def client_weapon(h):
            """FUN_00623990."""
            check("weapon of", (h.arg(0), h.arg(1)), (self.unit, 0))
            return weapon_pointer()

        def shoots(h):
            """FUN_0062e6f0."""
            check("shoots", h.arg(0), weapon_pointer())
            return self.case["shoots"]

        def used(h):
            """FUN_00620250."""
            check("used skill of", h.arg(0), self.unit)
            return self.node

        def node_id(h):
            """FUN_00643ce0."""
            check("skill id", (h.arg(0), h.arg(1), h.arg(2)), (self.node, FILE, self.line))
            return self.case["skill"]

        def stat(h):
            """FUN_00625500: stat 157 or 125."""
            item, number = h.arg(0), h.arg(1)
            check("stat layer", h.arg(2), 0)
            if number == 0x9D:
                check("magic arrow of", item, weapon_pointer())
                return self.case["magic"]
            check("stat", number, 0x7D)
            return held(item)[2]

        def inventory_hand(h):
            """FUN_0063bde0."""
            check("inventory", h.arg(0), self.inventory)
            slot = h.arg(1)
            check("slot", slot in (4, 5), True)
            item = (self.right, self.left)[slot - 4]
            return item if self.case["hands"][slot - 4] is not None else 0

        def some(h):
            """FUN_0062a310, noting which hand was asked."""
            self.asked.append(hand(h.arg(0)))
            return held(h.arg(0))[3]

        e.hook(0x535BC0, weapon, 0)
        e.hook(0x623990, client_weapon, 2)
        e.hook(0x62E6F0, shoots, 1)
        e.hook(0x620250, used, 1)
        e.hook(0x643CE0, node_id, 3)
        e.hook(0x625500, stat, 3)
        e.hook(0x63BDE0, inventory_hand, 2)
        e.hook(0x6289F0, lambda h: held(h.arg(0))[0], 1)
        e.hook(0x62BA80, lambda h: held(h.arg(0))[1], 1)
        e.hook(0x62A310, some, 1)

    def run(self, address, case):
        """One call; answers EAX and the hands asked for a quantity."""
        self.case, self.asked = case, []
        self.line = 0x640 if address == SERVER else 0xB6
        self.e.w32(self.unit, case.get("type", 0))
        answer = self.e.call(address, ecx=0 if case.get("null") else self.unit, limit=10000)
        check("returned", self.e.mu.reg_read(UC_X86_REG_EIP), emu.RET_MAGIC)
        return answer, self.asked


def cases():
    """The inputs, the same every run."""
    hands = [None, *itertools.product((0, 1), repeat=4)]
    for weapon, shoots, skill, magic, right, left in itertools.product(range(4), (0, 1), (0, 5), (0, 1), hands, hands):
        yield {"weapon": weapon, "shoots": shoots, "skill": skill, "magic": magic, "hands": (right, left)}


def model(case, client, bug=None):
    """(answer, hands asked for a quantity); `bug` breaks it for --mutation-check."""
    weapon = case["weapon"]
    if weapon == 3:
        return (1 if client or bug == "server without weapon" else 0), []
    shoots = case["shoots"] and bug != "never shoots"
    if shoots and case["skill"] == 0 and case["magic"] and bug != "no magic arrow":
        return 1, []
    for k in ((1, 0) if bug == "left first" else (0, 1)):
        item = case["hands"][k]
        if item is None or (not shoots and k != weapon and bug != "either hand"):
            continue
        stackable, throwable, stat, some = item
        if stackable or (throwable and bug != "no throwable") or (stat and bug != "no stat 125"):
            return some, [k]
    return 0, []


def run(game, bug=None):
    """All three functions on every case against the model; answers how many."""
    done = 0
    for case in cases():
        check(f"server {case}", game.run(SERVER, case), model(case, False, bug))
        client = model(case, True, bug)
        check(f"client {case}", game.run(CLIENT, case), client)
        # FUN_004c5f70: the client's ammo, and a weapon. Without a weapon the check says 1 and the start 0.
        want = int(bool(client[0]) and (case["weapon"] != 3 or bug == "throw without weapon"))
        check(f"throw {case}", game.run(CLIENT_THROW, case)[0] & 0xFF, want)
        done += 1
    return done


def guards(game):
    """A null unit answers 0, a unit that isn't a player 1."""
    case = {"weapon": 0, "shoots": 0, "skill": 0, "magic": 0, "hands": (None, None)}
    for address in (SERVER, CLIENT):
        check("null", game.run(address, {**case, "null": True}), (0, []))
        check("monster", game.run(address, {**case, "type": 1}), (1, []))
    return 4


if __name__ == "__main__":
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args not in ([], ["--mutation-check"]):
        sys.exit(__doc__)
    game = Game(exe)
    print(f"ok: {run(game)} cases on FUN_0056c4e0, FUN_004c54f0 and FUN_004c5f70, {guards(game)} guards")
    if args:
        for bug in ("server without weapon", "never shoots", "no magic arrow", "left first", "either hand",
                    "no throwable", "no stat 125", "throw without weapon"):
            try:
                run(game, bug)
            except AssertionError:
                print(f"caught: {bug}")
            else:
                raise SystemExit(f"NOT caught: {bug}")
        print("mutation check ok")
