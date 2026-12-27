# SPDX-License-Identifier: GPL-3.0-or-later
"""A teleport pad operated, by game.exe's own FUN_00581bf0 and FUN_00581b50.

    export D2_MPQ_DIR=/path/to/d2
    uv run python teleport_pads.py inc > ../../tests/game/teleport_pad_cases.inc   # the test's fixture
    uv run python teleport_pads.py [--mutation-check]

FUN_00581bf0, FUN_00581b50, the near-room list FUN_00619790, the room test
FUN_00463740 and the free-spot search FUN_0064e7b0 / FUN_0064dea0 run for real.
Hooked, their arguments checked: the unit's room FUN_00620bb0, the footprint
test FUN_0064d9b0 (size 3, mask 0x1c09; a subtile is free when none of its 3 x 3
is in the case's blocked set), the move FUN_00554ea0 and what follows it
(FUN_00619730, FUN_0061a1b0, FUN_005531c0, FUN_0053bc50, FUN_0064c040).

The pad chosen is checked on every room layout: another object of the same
class in the pad's room list, else in the near rooms in list order, the pad's
own room skipped there. The landing is checked on random blocked sets.
The move itself, FUN_00554ea0 for a player, runs for real from every cursor of
its footstep ring: the second search (the player's size), the arrival spot
(+0x148 / +0x14c of the player's data), the ring's next slot and the pets'
FUN_005754b0.

`inc` prints blocked sets and game.exe's landings for d2d
(tests/game/test_teleport_pads.cpp).
"""
# gaps-runs: 0x581bf0 0x581b50 0x554ea0
import itertools
import random
import struct
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

PAD_OPERATE = 0x581BF0
PAD_X, PAD_Y = 500, 600
CLASS = 192
MUTANTS = ("lands_on_blocked", "size_one", "near_first", "any_class", "self_taken")
ARRIVAL_MUTANTS = ("no_footstep", "cursor_stays", "pets_left")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"teleport_pads: {what}")


class Game:
    """game.exe with rooms of units and the pad's calls hooked."""

    def __init__(self, exe=None):
        """Plant the game, player and object, and hook the calls out."""
        e = self.e = emu.Emu(exe=exe)
        self.game, self.player, self.ctx = e.alloc(0x200), e.alloc(0x200), e.alloc(0x10)
        e.w32(self.player + 0x80, self.game)
        e.w32(self.ctx, self.game)
        e.w32(self.ctx + 8, self.player)
        self.blocked, self.moves, self.rooms_of = set(), [], {}

        def room_of(e):
            """FUN_00620bb0(unit): the unit's room."""
            return self.rooms_of[e.arg(0)]

        def footprint(e):
            """FUN_0064d9b0(room, x, y, size, mask): 0 when the 3 x 3 is clear."""
            need((e.arg(3), e.arg(4)) == (3, 0x1C09), f"footprint {e.arg(3)} {e.arg(4):x}")
            x, y = e.arg(1), e.arg(2)
            return int(any((x + dx, y + dy) in self.blocked for dx in (-1, 0, 1) for dy in (-1, 0, 1)))

        def move(e):
            """FUN_00554ea0(game, player, room, x, y, 0, 0)."""
            need((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)) == (self.game, self.player), "move args")
            need((e.arg(3), e.arg(4)) == (0, 0), "move flags")
            self.moves.append((e.arg(0), e.arg(1), e.arg(2)))
            return 1

        e.hook(0x620BB0, room_of, 1)
        e.hook(0x64D9B0, footprint, 5)
        e.hook(0x554EA0, move, 5)
        e.hook(0x619730, lambda e: 0, 2)
        e.hook(0x61A1B0, lambda e: 0, 1)
        e.hook(0x5531C0, lambda e: 0, 1)
        e.hook(0x53BC50, lambda e: 0, 2)
        e.hook(0x64C040, lambda e: 0, 1)

    def unit(self, kind, klass):
        """A unit of type `kind` (2: object) and class `klass`, standing on the pad's spot."""
        e = self.e
        unit, path = e.alloc(0x100), e.alloc(0x40)
        e.w32(unit, kind)
        e.w32(unit + 4, klass)
        e.w32(unit + 0x2C, path)
        e.w32(path + 0xC, PAD_X)
        e.w32(path + 0x10, PAD_Y)
        return unit

    def operate(self, own, near, blocked=()):
        """One pad operated. `own` / `near`: the units (kind, class) of its room after it and of each
        near room. Returns (the room index moved to, or None; the landing from the pad's spot)."""
        e = self.e
        brk = e.brk
        self.blocked = {(PAD_X + dx, PAD_Y + dy) for dx, dy in blocked}
        self.moves, self.rooms_of = [], {}
        rooms = [e.alloc(0x100) for _ in range(1 + len(near))]
        pad = self.unit(2, CLASS)
        for at, (room, units) in enumerate(zip(rooms, [own, *near])):
            made = [self.unit(kind, klass) for kind, klass in units]
            if at == 0:
                made.insert(0, pad)
            for unit, after in itertools.zip_longest(made, made[1:]):
                e.w32(unit + 0xE8, after or 0)
                self.rooms_of[unit] = room
            e.w32(room + 0x74, made[0] if made else 0)
            for off, value in ((0x4C, 0), (0x50, 0), (0x54, 2000), (0x58, 2000)):
                e.w32(room + off, value)
        # FUN_00619790: the room's near list, itself first.
        table = e.alloc(4 * len(rooms))
        e.mu.mem_write(table, struct.pack(f"<{len(rooms)}I", *rooms))
        e.w32(rooms[0], table)
        e.w32(rooms[0] + 0x24, len(rooms))
        e.w32(self.ctx + 4, pad)
        e.call(PAD_OPERATE, ecx=self.ctx)
        e.brk = brk
        need(len(self.moves) <= 1, f"moves {self.moves}")
        if not self.moves:
            return None, None
        room, x, y = self.moves[0]
        return rooms.index(room), (x - PAD_X, y - PAD_Y)


def landing(blocked, mutant=None):
    """FUN_0064dea0's search for a 3 x 3 (rings to 49, least |dx| + |dy|, columns then rows), or None."""
    size = 0 if mutant == "size_one" else 1

    def free(x, y):
        """No blocked subtile under the footprint."""
        return mutant == "lands_on_blocked" or not any((x + dx, y + dy) in blocked for dx in range(-size, size + 1) for dy in range(-size, size + 1))

    if free(0, 0):
        return (0, 0)
    for radius in range(1, 50):
        ring = [(x, y) for y in range(-radius, radius + 1) for x in (-radius, radius)]
        ring += [(x, y) for x in range(-radius + 1, radius) for y in (-radius, radius)]
        found = [spot for spot in ring if free(*spot)]
        if found:
            return min(found, key=lambda spot: abs(spot[0]) + abs(spot[1]))
    return None


def chosen(own, near, mutant=None):
    """The room of the pad taken: 0 the pad's, 1.. the near ones, or None."""
    def match(unit):
        """An object of the pad's class."""
        return unit[0] == 2 and (mutant == "any_class" or unit[1] == CLASS)

    order = list(enumerate([own, *near]))
    if mutant == "near_first":
        order = order[1:] + order[:1]
    if mutant == "self_taken":
        return 0
    return next((at for at, units in order if any(map(match, units))), None)


def layouts():
    """Every mix of a matching, an other-class and a non-object unit in the pad's room and two near rooms."""
    contents = ((), ((2, CLASS),), ((2, CLASS + 1),), ((1, CLASS),), ((2, CLASS + 1), (2, CLASS)))
    return itertools.product(contents, repeat=3)


def blocked_sets(count, seed):
    """Random blocked subtiles about the pad, then walls of rising radius and everything in reach."""
    rng = random.Random(seed)
    yield ()
    for _ in range(count):
        reach, share = rng.randrange(1, 9), rng.random() * 0.45
        yield tuple((dx, dy) for dy in range(-reach, reach + 1) for dx in range(-reach, reach + 1) if rng.random() < share)
    for reach in (1, 3, 12, 47, 51):
        yield tuple((dx, dy) for dy in range(-reach, reach + 1) for dx in range(-reach, reach + 1))


def arrivals(exe=None):
    """FUN_00554ea0 for a player from each cursor: (cursor, spot, what game.exe wrote)."""
    e = emu.Emu(exe=exe)
    game, player, room, path, data = e.alloc(0x200), e.alloc(0x200), e.alloc(0x100), e.alloc(0x40), e.alloc(0x200)
    e.w32(player + 0x2C, path)
    calls = []

    def search(e):
        """FUN_0064e7b0(room, &spot, size 2, 0x1c09, 0): the spot moved a subtile on."""
        need((e.arg(0), e.arg(2), e.arg(3), e.arg(4)) == (room, 2, 0x1C09, 0), "second search args")
        x, y = struct.unpack("<ii", e.read(e.arg(1), 8))
        e.mu.mem_write(e.arg(1), struct.pack("<ii", x + 1, y + 1))
        return room

    e.hook(0x620BB0, lambda e: room, 1)
    e.hook(0x620510, lambda e: 2, 1)
    e.hook(0x64E7B0, search, 5)
    e.hook(0x650BE0, lambda e: 1, 5)
    e.hook(0x6221A0, lambda e: data, 1)
    e.hook(0x5754B0, lambda e: calls.append((e.arg(0), e.arg(1))) or 0, 2)
    e.hook(0x5531C0, lambda e: 0, 1)
    e.hook(0x619730, lambda e: 0, 2)
    e.hook(0x61A1B0, lambda e: 0, 1)
    e.hook(0x53BC50, lambda e: 0, 2)
    e.hook(0x64C040, lambda e: 0, 1)
    e.hook(0x554670, lambda e: 0, 1)
    e.hook(0x541800, lambda e: 0, 5)
    for cursor, (x, y) in itertools.product(range(20), ((PAD_X, PAD_Y), (7, 9000))):
        e.mu.mem_write(data, bytes(0x200))
        e.mu.mem_write(data + 0xA0, bytes([cursor]))
        calls.clear()
        need(e.call(0x554EA0, room, x, y, 0, 0, ecx=game, edx=player) == 1, "the move refused")
        ring = [struct.unpack("<ii", e.read(data + 0xA8 + 8 * at, 8)) for at in range(20)]
        yield cursor, (x + 1, y + 1), (struct.unpack("<ii", e.read(data + 0x148, 8)), ring, e.read(data + 0xA0, 1)[0], list(calls))


def arrival_model(cursor, spot, mutant=None):
    """(arrival spot, footstep ring, cursor, pets moved to) by the reading."""
    ring = [(0, 0)] * 20
    if mutant != "no_footstep":
        ring[cursor] = spot
    after = cursor if mutant == "cursor_stays" else (cursor + 1) % 20
    return spot, ring, after, [] if mutant == "pets_left" else [spot]


def check(exe=None, mutate=False):
    """game.exe against the reading, then each mutant caught."""
    game = Game(exe)
    seen = [(own, near, (), game.operate(own, near)) for own, *near in layouts()]
    seen += [(((2, CLASS),), [], blocked, game.operate(((2, CLASS),), [], blocked)) for blocked in blocked_sets(300, 1)]

    def model(own, near, blocked, mutant=None):
        """(room, landing) by the reading."""
        room = chosen(own, near, mutant)
        spot = None if room is None else landing(set(blocked), mutant)
        return (None, None) if spot is None else (room, spot)

    wrong = [(own, near, got) for own, near, blocked, got in seen if got != model(own, near, blocked)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    moved = list(arrivals(exe))
    wrong = [(cursor, got) for cursor, spot, got in moved if got != arrival_model(cursor, spot)]
    need(not wrong, f"game.exe's move differs from the reading: {wrong[:3]}")
    print(f"ok: {len(seen)} teleport pad cases, {len(moved)} arrivals")
    if mutate:
        for mutant in ARRIVAL_MUTANTS:
            caught = sum(got != arrival_model(cursor, spot, mutant) for cursor, spot, got in moved)
            need(caught, f"mutant {mutant} was not caught")
            print(f"caught: {mutant}: {caught} cases")
        for mutant in MUTANTS:
            caught = sum(got != model(own, near, blocked, mutant) for own, near, blocked, got in seen)
            need(caught, f"mutant {mutant} was not caught")
            print(f"caught: {mutant}: {caught} cases")


def inc(exe=None):
    """Print the test's fixture: blocked subtiles ("dx,dy ..." from the other pad) and the landing."""
    game = Game(exe)
    print("// game.exe's teleport pad (tools/emu/teleport_pads.py inc): the blocked subtiles about the other pad,")
    print("// whether the player moves, and the landing from that pad's subtile.")
    for blocked in itertools.islice(blocked_sets(300, 1), 0, 41):
        room, spot = game.operate(((2, CLASS),), [], blocked)
        need(room == 0, "the fixture's pads share a room")
        text = " ".join(f"{dx},{dy}" for dx, dy in blocked)
        print(f'    {{ "{text}", true, {spot[0]}, {spot[1]} }},')
    for reach in (1, 3, 12, 51):
        blocked = tuple((dx, dy) for dy in range(-reach, reach + 1) for dx in range(-reach, reach + 1))
        _room, spot = game.operate(((2, CLASS),), [], blocked)
        moved = spot is not None
        print(f'    {{ "square {reach}", {str(moved).lower()}, {spot[0] if moved else 0}, {spot[1] if moved else 0} }},')


def main():
    """Run the command line's verb (the module docstring lists them)."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args in ([], ["--mutation-check"]):
        check(exe, bool(args))
    elif args == ["inc"]:
        inc(exe)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
