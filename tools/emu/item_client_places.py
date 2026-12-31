# SPDX-License-Identifier: GPL-3.0-or-later
"""Where game.exe 1.14d's client has our own items after each 0x9c / 0x9d item message, against d2d's own_item_heard.

    export D2_MPQ_DIR=/path/to/d2
    cd tools/emu && uv run python item_client_places.py --mutation-check
    uv run python item_client_places.py --write      # tests/item_client_places_cases.inc

# gaps-runs: 004c20b0 004c2340 004c2650 004c2ad0 004c2c80 004c2e90 004c3070 004c3380 004c35f0 004c3760 004c3920 004c3980 004c3b00 004c3b30 004c3f60 004c40d0 004c4130 004c42a0 004c44d0 004c45c0 004c4990 004c4aa0

The other item_client_*.py hook every callee of a handler and compare the calls. This one keeps the state:
the two dispatchers (FUN_0045eb10 for 0x9c, FUN_0045ec70 for 0x9d), the handlers, and Inventory.cpp's grids,
body, belt and cursor run for real, on the game's own tables, over a run of messages. After each one every
item's place is read off the inventory (its cursor +0x20, its grids +0x14) or it is gone.

Each run plays a player moving items; the messages are those the server sends for a move (FUN_005973f0
picks the action from what changed): the grids, the body, the belt, the hand, two-handers put on over the
other hand (action 7: only the new item is sent), exchanges (9 twice, 0x10 twice, 0xd twice), items used up
(header flag 0x20) and the weapon switch (0x17, all four hands sent). After an item with filled sockets the
server sends what is in them, one by one (FUN_0053ea50: 0x9d action 0x13, the item their owner); each item's own list
of them is read off its inventory too.

Hooked: the header's bits (FUN_0062e410) and the item's (FUN_0062e430), which give the case's own fields; the
unit table (FUN_00463990, 00465ee0, 004661c0, 00463dd0); the item's stats and requirement check; graphics,
sounds and panels. Not covered: other players' items, stores (0xb, 0xc), trades, the ground (0, 2, 3)
and 0x15 (item_client_body.py).
"""
import argparse
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import drlg
import drops

ON_9C, ON_9D = 0x45EB10, 0x45EC70
INV_NEW, INV_CURSOR, INV_GRIDS = 0x63ABD0, 0x20, 0x14
STORED, WORN, BELT, HAND, SOCKETED = 0, 1, 2, 4, 6
INV_MAGIC, INV_OWNER, INV_FIRST, DATA_NEXT = 0x1020304, 8, 0xC, 0x64
OUT = Path(__file__).resolve().parents[2] / "tests" / "item_client_places_cases.inc"
RIGHT, LEFT, RIGHT_SWITCH, LEFT_SWITCH = 4, 5, 11, 12
HANDS = (RIGHT, LEFT, RIGHT_SWITCH, LEFT_SWITCH)
# FUN_004c3070's table 0x4c3358: the slot the message names -> the hand it empties.
OTHER_HAND = {RIGHT: LEFT, LEFT: RIGHT, RIGHT_SWITCH: LEFT, LEFT_SWITCH: RIGHT}
FREED, NEW = 0x20, 1
SOCKETS = ("hax", "lax", "cap", "qui")   # they get up to three filled
PAGES = (0, 3, 4)                     # the bags, the cube, the stash
KINDS = ("hax", "lax", "buc", "sbw", "cap", "qui", "rin", "hp1", "mp1", "tsc", "hp1", "mp1", "tsc")
QUIET = {                             # address: stack words popped; none of them moves an item
    0x46F950: 0, 0x46F280: 0, 0x46F020: 0, 0x470610: 0, 0x498D50: 0, 0x498D60: 0, 0x453B00: 0, 0x468070: 0,
    0x487990: 0, 0x4B2A20: 0, 0x4B2A40: 0, 0x4B2A60: 0, 0x4B29E0: 0, 0x4B3C00: 0, 0x4B9A00: 3, 0x478680: 0,
    0x4C1350: 0, 0x4C0D20: 1, 0x4C2180: 0, 0x6277F0: 2, 0x663CC0: 4, 0x64C450: 1, 0x48A540: 0,
}


class CaseFailure(Exception):
    """A place differs."""


class Client:
    """game.exe's client with one player, its inventory and a table of item units."""

    def __init__(self):
        """Load the tables and plant the hooks."""
        machine = self.machine = drlg.boot()
        self.codes = drops.item_codes(machine)
        self.header, self.units, self.freed = b"", {}, set()
        machine.w32(0x7A04F4, 1)                       # an expansion game
        for address, pops in QUIET.items():
            machine.hook(address, lambda _: 0, pops)
        machine.hook(0x463DD0, lambda _: self.player, 0)
        machine.hook(0x463990, lambda m: self.find(m), 0)
        machine.hook(0x465EE0, lambda m: self.free(m), 0)
        machine.hook(0x4661C0, lambda m: self.create(m), 4)
        machine.hook(0x62E410, lambda m: m.mu.mem_write(m.arg(3), self.header) or 0, 4)
        machine.hook(0x62E430, lambda m: self.read_bits(m), 7)
        machine.hook(0x681E09, lambda m: self.fatal(), 0)
        self.reset()

    def fatal(self):
        """The assert exit: a run of legal messages never gets here."""
        raise CaseFailure(f"game.exe stopped at Item.cpp line {self.line}")

    def reset(self):
        """A player with nothing."""
        machine = self.machine
        self.line, self.units, self.freed = 0, {}, set()
        machine.hook(0x408090, lambda m: setattr(self, "line", m.arg(0)) or 0, 0)
        machine.hook(0x408A60, lambda _: 0, 0)
        self.player = machine.alloc(0x100)
        machine.w32(self.player + 0xC, 1)
        machine.call(INV_NEW, 0, self.player)
        self.inventory = machine.r32(self.player + 0x60)

    def find(self, machine):
        """FUN_00463990(ecx the id, edx the type)."""
        ident, kind = machine.mu.reg_read(UC_X86_REG_ECX), machine.mu.reg_read(UC_X86_REG_EDX)
        return (self.player if ident == 1 else 0) if kind == 0 else self.units.get(ident, 0)

    def free(self, machine):
        """FUN_00465ee0: the unit goes, out of wherever it was (the freed item's own inventory work)."""
        ident = machine.mu.reg_read(UC_X86_REG_ECX)
        unit = self.units.pop(ident, 0)
        if unit:
            self.freed.add(unit)
        return 1

    def create(self, machine):
        """FUN_004661c0(ecx the id, edx the class; x, y, type 4, mode)."""
        unit, data, path = machine.alloc(0x100), machine.alloc(0x100), machine.alloc(0x40)
        ident = machine.mu.reg_read(UC_X86_REG_ECX)
        for at, value in ((0, 4), (4, machine.mu.reg_read(UC_X86_REG_EDX)), (0xC, ident), (0x10, machine.arg(3)),
                          (0x14, data), (0x2C, path)):
            machine.w32(unit + at, value)
        inventory = machine.alloc(0x40)                # what holds its sockets' items (FUN_0063abd0's)
        machine.w32(inventory, INV_MAGIC)
        machine.w32(inventory + INV_OWNER, unit)
        machine.w32(unit + 0x60, inventory)
        self.units[ident] = unit
        return unit

    def read_bits(self, machine):
        """FUN_0062e430(unit, bits, length, 0, 0, version, &error): the item's flags, slot and page."""
        data = machine.r32(machine.arg(0) + 0x14)
        machine.w32(data + 0x18, struct.unpack_from("<I", self.header, 0xC)[0])
        machine.mu.mem_write(data + 0x45, self.header[0x10:0x11])
        machine.w32(machine.arg(6), 0)
        return 1

    def sockets(self):
        """{id: [its sockets' items]} for each item with some."""
        machine, found = self.machine, {}
        for ident, unit in self.units.items():
            item, inside = machine.r32(machine.r32(unit + 0x60) + INV_FIRST), []
            while item:
                inside.append(machine.r32(item + 0xC))
                item = machine.r32(machine.r32(item + 0x14) + DATA_NEXT)
            if inside:
                found[ident] = inside
        return found

    def tell(self, message, owner=0):
        """One message through its dispatcher; `owner` the item it's in a socket of, 0 ours."""
        machine = self.machine
        packet, action, ident, code, flags, location, page, slot, column, row = message
        self.header = struct.pack("<IHHBxxxIBBxx", self.codes.index(code), column, row, location, flags, page, slot)
        head = bytes([packet, action, 0x20, 0]) + struct.pack("<I", ident)
        if packet == 0x9D:
            head += struct.pack("<BI", 4 if owner else 0, owner or 1)
        machine.call(ON_9C if packet == 0x9C else ON_9D, ecx=machine.put(head + bytes(0x20)), limit=3_000_000)

    def places(self):
        """{id: place} off the inventory: ("hand",), ("worn", slot), ("belt", box) or ("grid", page, x, y)."""
        machine, found = self.machine, {}
        def add(unit, place):
            """One item's place; a freed unit still in a grid is a mistake of the oracle."""
            if unit in self.freed:
                raise CaseFailure(f"a freed unit at {place}")
            found.setdefault(machine.r32(unit + 0xC), place)
        cursor = machine.r32(self.inventory + INV_CURSOR)
        if cursor:
            add(cursor, ("hand",))
        for index in range(machine.r32(self.inventory + INV_GRIDS + 4)):
            grid = machine.r32(self.inventory + INV_GRIDS) + 0x10 * index
            width, height = machine.read(grid + 8, 2)
            cells = machine.r32(grid + 0xC)
            for cell in range(width * height if cells else 0):
                unit = machine.r32(cells + 4 * cell)
                if unit:
                    add(unit, ("worn", cell) if index == 0 else ("belt", cell) if index == 1
                        else ("grid", index - 2, cell % width, cell // width))
        return found


class Server:
    """The host's side: what it holds, and the messages it sends for a move."""

    def __init__(self, rng):
        """Nothing yet."""
        self.rng, self.at, self.codes, self.next, self.sockets = rng, {}, {}, 100, {}

    def message(self, packet, action, ident, flags=0, old=None, lifted=False):
        """The item at its place now, as FUN_0053cef0 packs it. One off its `old` place keeps that place's slot and
        cell (0x9d actions 8 and 9 read the slot); `lifted`, its
        location byte is the hand's (the unit's mode, which 0xd and 0x10 test later)."""
        place = old or self.at[ident]
        location = {"grid": STORED, "worn": WORN, "belt": BELT, "hand": HAND}[place[0]]
        page = place[1] if place[0] == "grid" else 0
        slot = place[1] if place[0] == "worn" else 0
        column = place[2] if place[0] == "grid" else place[1] if place[0] == "belt" else 0
        row = place[3] if place[0] == "grid" else 0
        location = HAND if lifted else location
        return (packet, action, ident, self.codes[ident], flags, location, page, slot, column, row)

    def fresh(self, code):
        """A new item of `code`, not placed."""
        self.next += 1
        made = self.next
        self.codes[made] = code
        if code in SOCKETS and self.rng.random() < 0.6:
            self.sockets[made] = [self.fresh(self.rng.choice(("gcv", "gcr", "r01"))) for _ in range(self.rng.randrange(1, 4))]
        return made

    def inside(self, ident):
        """What the item's sockets hold, as FUN_0053ea50 sends them after it (flag 8 set)."""
        return [(0x9D, 0x13, one, self.codes[one], 8, SOCKETED, 0, 0, at, 0) for at, one in enumerate(self.sockets.get(ident, ()))]

    def held(self):
        """The hand's item, 0 none."""
        return next((ident for ident, place in self.at.items() if place[0] == "hand"), 0)

    def of(self, *kinds):
        """The items at one of the kinds of place."""
        return [ident for ident, place in self.at.items() if place[0] in kinds]

    def worn(self, slot):
        """The slot's item, 0 none."""
        return next((ident for ident, place in self.at.items() if place == ("worn", slot)), 0)

    def cell(self):
        """A free grid place, spaced so that no two items meet."""
        free = [("grid", page, x, y) for page in PAGES for x in ((0, 2, 4, 6, 8) if page == 0 else (0, 2, 4) if page == 4 else (0,))
                for y in (0,) if ("grid", page, x, y) not in self.at.values()]
        return self.rng.choice(free) if free else None

    def lift(self, packet, action, ident, flags=0):
        """An item onto the cursor."""
        old, self.at[ident] = self.at[ident], ("hand",)
        return self.message(packet, action, ident, flags, old, True)

    def use_up(self, packet, action, ident):
        """An item out of its place and gone (header flag 0x20)."""
        told = self.message(packet, action, ident, FREED)
        del self.at[ident]
        self.sockets.pop(ident, None)
        return [told]

    def moves(self):
        """Every kind of move the state allows: (name, function returning the messages)."""
        rng, held = self.rng, self.held()
        pick = lambda items: rng.choice(items)
        again = rng.choice((0, NEW))
        out = []
        def put(ident, place, packet, action, flags=again):
            """`ident` moved to `place` and told."""
            self.at[ident] = place
            return self.message(packet, action, ident, flags)
        grid, worn, belt = self.of("grid"), self.of("worn"), self.of("belt")
        boxes = [box for box in range(16) if ("belt", box) not in self.at.values()]
        slots = [slot for slot in range(1, 13) if not self.worn(slot)]
        cell = self.cell()
        if cell and not held:                          # FUN_004c2970 empties the hand
            out.append(("into the bags", lambda: [put(self.fresh(pick(KINDS)), cell, 0x9C, 4, NEW)]))
        if slots:
            out.append(("onto the body, the hand kept", lambda: [put(self.fresh(pick(KINDS)), ("worn", pick(slots)), 0x9D, 6, NEW | 8)]))
        if grid:
            out.append(("a grid item told again", lambda: [self.message(0x9C, 0xA, pick(grid), 8)]))
            out.append(("a grid item used up", lambda: self.use_up(0x9D, 5, pick(grid))))
        if worn:
            out.append(("a worn item used up", lambda: self.use_up(0x9D, 8, pick(worn))))
        if belt:
            out.append(("a belt item used up", lambda: self.use_up(0x9C, 0xF, pick(belt))))
        if any(self.worn(slot) for slot in HANDS):
            out.append(("the weapon switch", self.switch))
        if held:
            if cell:
                out.append(("hand to grid", lambda: [put(held, cell, 0x9C, 4)]))
            if slots:
                out.append(("hand to body", lambda: [put(held, ("worn", pick(slots)), 0x9D, 6)]))
            for slot in HANDS:
                other = self.worn(OTHER_HAND[slot])
                if not self.worn(slot) and other:
                    for _ in range(3):
                        out.append(("over the other hand", lambda slot=slot, other=other: self.over(held, slot, other, again)))
            if worn:
                out.append(("hand and body exchanged", lambda: self.exchange(held, pick(worn), 0x9D, 9, 0x80, 0x40 | again)))
            if boxes and self.codes[held] in ("hp1", "mp1", "tsc"):
                out.append(("hand to belt", lambda: [put(held, ("belt", pick(boxes)), 0x9C, 0xE)]))
            if belt and self.codes[held] in ("hp1", "mp1", "tsc"):
                out.append(("hand and belt exchanged", lambda: self.exchange(held, pick(belt), 0x9C, 0x10, 0, 0)))
            if grid:
                out.append(("hand and grid exchanged", lambda: self.exchange(held, pick(grid), 0x9C, 0xD, 0, again)))
        else:
            out.append(("new in the hand", lambda: [put(self.fresh(pick(KINDS)), ("hand",), 0x9C, 0x12, NEW)]))
            out.append(("a stack split into the hand", lambda: [put(self.fresh(pick(KINDS)), ("hand",), 0x9D, 0x16, NEW)]))
            out.append(("off the ground", lambda: [put(self.fresh(pick(KINDS)), ("hand",), 0x9C, 1, NEW)]))
            if grid:
                out.append(("grid to hand", lambda: [self.lift(0x9D, 5, pick(grid))]))
            if worn:
                out.append(("body to hand", lambda: [self.lift(0x9D, 8, pick(worn), again)]))
            if belt:
                out.append(("belt to hand", lambda: [self.lift(0x9C, 0xF, pick(belt))]))
        if grid and slots:
            out.append(("grid to body", lambda: [put(pick(grid), ("worn", pick(slots)), 0x9D, 0x14)]))
        return out

    def over(self, held, slot, other, flags):
        """The hand's item onto `slot`, the other hand's item to the hand: only the first is sent."""
        self.at[other], self.at[held] = ("hand",), ("worn", slot)
        return [self.message(0x9D, 7, held, flags)]

    def exchange(self, held, other, packet, action, out_flags, in_flags):
        """The hand's item and a placed one change places, both sent, the placed one first."""
        place = self.at[other]
        first = self.lift(packet, action, other, out_flags)
        self.at[held] = place
        return [first, self.message(packet, action, held, in_flags)]

    def switch(self):
        """The weapon switch: every hand's item re-sent at its new slot."""
        turned = {RIGHT: RIGHT_SWITCH, LEFT: LEFT_SWITCH, RIGHT_SWITCH: RIGHT, LEFT_SWITCH: LEFT}
        hands = [ident for ident in self.of("worn") if self.at[ident][1] in HANDS]
        for ident in hands:
            self.at[ident] = ("worn", turned[self.at[ident][1]])
        return [self.message(0x9D, 0x17, ident, NEW) for ident in hands]


def play(client, rng, steps, mutation):
    """One run: [(name, messages, places)], game.exe's places being the server's too."""
    client.reset()
    server, out = Server(rng), []
    for _ in range(steps):
        moves = server.moves()
        name = rng.choice(sorted({name for name, _ in moves}))
        told = rng.choice([move for title, move in moves if title == name])()
        sent = []
        for message in told:
            sent += [(message, 0), *((one, message[2]) for one in server.inside(message[2]))]
        for message, owner in sent:
            try:
                client.tell(message, owner)
            except CaseFailure as failure:
                raise CaseFailure(f"{name} {told}: {failure}; before it {out[-1:]}") from failure
        places, want = client.places(), dict(server.at)
        if mutation == "other_hand_stays" and name == "over the other hand":
            del want[server.held()]
        if mutation == "used_up_stays" and "used up" in name:
            want[told[0][2]] = ("hand",)
        if mutation == "exchange_one_way" and "exchanged" in name:
            want[told[0][2]] = want[told[1][2]]
        if places != want:
            raise CaseFailure(f"{name} {told}: game.exe {places}, the server {want}")
        sockets, inside = client.sockets(), dict(server.sockets)
        if mutation == "sockets_reversed":
            inside = {ident: ones[::-1] for ident, ones in inside.items()}
        if sockets != inside:
            raise CaseFailure(f"{name} {sent}: game.exe has {sockets} in sockets, the server {inside}")
        for ident, ones in sockets.items():
            places.update({one: ("socket", ident, at) for at, one in enumerate(ones)})
        out.append((name, sent, places))
    return out


def number(place):
    """A place as four numbers: location, page or slot or box or the item it's in, column (a socket's: which), row."""
    kind = {"grid": STORED, "worn": WORN, "belt": BELT, "hand": HAND, "socket": SOCKETED}[place[0]]
    return (kind, *(place[1:] + (0, 0, 0))[:3])


def write(runs):
    """tests/item_client_places_cases.inc: the messages, and after each step every item's place."""
    lines = ["// Generated by tools/emu/item_client_places.py from game.exe 1.14d; do not edit.",
             "// kTold: a message of step `step` (a run starts at step 0). kPlaces: where every item is after that step.",
             "static constexpr Told kTold[] = {"]
    places, count = [], 0
    for run in runs:
        for at, (_, told, after) in enumerate(run):
            for (packet, action, ident, _, flags, location, page, slot, column, row), owner in told:
                lines.append(f"    {{ {count}, {int(at == 0)}, 0x{packet:x}, 0x{action:x}, {ident}, {owner}, 0x{flags:x}, {location}, {page}, {slot}, {column}, {row} }},")
            here = [f"{{ {count}, {ident}, {', '.join(map(str, number(place)))} }}" for ident, place in sorted(after.items())]
            places += ["    " + ", ".join(here[n:n + 6]) + "," for n in range(0, len(here), 6)]
            count += 1
    lines += ["};", "static constexpr Placed kPlaces[] = {", *places, "};", ""]
    OUT.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"{OUT.name}: {len(runs)} runs, {count} steps, {len(places)} lines of places")


def main():
    """Command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=300)
    parser.add_argument("--steps", type=int, default=14)
    parser.add_argument("--write", action="store_true", help="freeze 25 runs for the C++ test")
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    client = Client()
    def run_all(count, mutation=None):
        """The runs, seeded alike."""
        return [play(client, random.Random(seed), options.steps, mutation) for seed in range(count)]
    runs = run_all(options.runs)
    seen = {}
    for run in runs:
        for name, _, _ in run:
            seen[name] = seen.get(name, 0) + 1
    print(f"ok: {len(runs)} runs, {sum(seen.values())} steps")
    print("; ".join(f"{name} {count}" for name, count in sorted(seen.items())))
    if options.write:
        write(runs[:25])
    if options.mutation_check:
        for mutation in ("other_hand_stays", "used_up_stays", "exchange_one_way", "sockets_reversed"):
            try:
                run_all(60, mutation)
            except CaseFailure as failure:
                print(f"caught {mutation}: {str(failure)[:100]}")
            else:
                raise SystemExit(f"mutation {mutation} was not caught")


if __name__ == "__main__":
    main()
