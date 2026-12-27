# SPDX-License-Identifier: GPL-3.0-or-later
"""The inventory page an item may go into or come out of: C->S 0x18 and 0x19.

    export D2_MPQ_DIR=/path/to/d2
    uv run python item_page_gates.py
    uv run python item_page_gates.py --mutation-check

game.exe's own code runs for FUN_0054abb0 (0x18, the cursor's item into a grid)
and for FUN_0054acd0 (0x19, a stored item to the cursor) with FUN_00560420 up
to its first change (FUN_0063ad90), both with FUN_005490e0, FUN_00549150,
FUN_00535060, FUN_00554100, FUN_0063c1e0 and FUN_00628250 real.

Hooked, not claimed: the unit lookup FUN_00552f60, the player data
FUN_006221a0 (its +0x4c movie flag), the room FUN_00620bb0, its town test
FUN_0061ab00, the trade check FUN_005678a0, the page set FUN_00628280, the
put FUN_00560200, FUN_00535610 (yes), FUN_0055bf50 and, to stop FUN_00560420
once past its checks, FUN_0063ad90. Pages: 0 inventory, 2 trade, 3 Cube, 4
stash. d2d is not run.
"""
# gaps-runs: 0x54abb0 0x54acd0 0x560420
import itertools
import struct
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

LIMIT = 100000
MUTANTS = ("stash_anywhere", "cube_needs_window", "trade_page_free", "take_needs_no_window", "movie_not_busy")


def need(cond, what):
    """Stop the run on something the reading doesn't expect (python -O keeps it)."""
    if not cond:
        raise SystemExit(f"item_page_gates: {what}")


class Moved(Exception):
    """FUN_00560420 passed its checks: it is taking the item out."""


class Game:
    """game.exe with a player, its cursor and one item (id 101)."""

    def __init__(self, exe=None):
        """Plant the game, player, inventory and item, and hook the rest."""
        e = self.e = emu.Emu(exe=exe)
        self.game, self.player, self.inv = e.alloc(0x2000), e.alloc(0x200), e.alloc(0x40)
        self.item, self.data, self.pdata = e.alloc(0x200), e.alloc(0x100), e.alloc(0x100)
        self.room, self.pkt = e.alloc(0x10), e.alloc(0x40)
        e.w32(self.player + 0x60, self.inv)
        e.w32(self.inv, 0x01020304)                     # FUN_0063c1e0's magic
        e.w32(self.item, 4)
        e.w32(self.item + 0xC, 101)
        e.w32(self.item + 0x14, self.data)
        e.w32(self.data + 0x5C, self.inv)
        self.town, self.trading, self.puts, self.page_set = True, False, [], []
        reg = e.mu.reg_read

        def lookup(_):
            """FUN_00552f60(game, 4, id)."""
            need((reg(UC_X86_REG_ECX), reg(UC_X86_REG_EDX), e.arg(0)) == (self.game, 4, 101), "lookup args")
            return self.item

        def room(_):
            """FUN_00620bb0(player): its room."""
            need(e.arg(0) == self.player, "room args")
            return self.room

        def town(_):
            """FUN_0061ab00(room): a town's."""
            need(e.arg(0) == self.room, "town args")
            return int(self.town)

        def trade(_):
            """FUN_005678a0(game, player, 1)."""
            need((reg(UC_X86_REG_ECX), reg(UC_X86_REG_EDX), e.arg(0)) == (self.game, self.player, 1), "trade args")
            return int(self.trading)

        def set_page(_):
            """FUN_00628280(item, page)."""
            need(e.arg(0) == self.item, "page item")
            self.page_set.append(e.arg(1))
            return 0

        def put(_):
            """FUN_00560200(game, player, id, x, y, 0, 1, 0): in."""
            self.puts.append(tuple(e.arg(i) for i in range(3)))
            return 1

        def moved(_):
            """FUN_0063ad90: the first call once FUN_00560420 takes the item."""
            raise Moved

        e.hook(0x552F60, lookup, 1)
        e.hook(0x6221A0, lambda _: self.pdata, 1)
        e.hook(0x620BB0, room, 1)
        e.hook(0x61AB00, town, 1)
        e.hook(0x5678A0, trade, 1)
        e.hook(0x628280, set_page, 2)
        e.hook(0x560200, put, 8)
        e.hook(0x535610, lambda _: 1, 1)
        e.hook(0x55BF50, lambda _: 0, 0)
        e.hook(0x63AD90, moved, 2)

    def world(self, mode, page, window, movie, cursor):
        """The item's mode and page, the player's interaction and movie flags, the cursor."""
        e = self.e
        e.w32(self.item + 0x10, mode)
        e.mu.mem_write(self.data + 0x45, bytes((page,)))
        e.mu.mem_write(self.player + 0x6C, bytes((int(window),)))
        e.w32(self.pdata + 0x4C, int(movie))
        e.w32(self.inv + 0x20, self.item if cursor else 0)
        self.puts, self.page_set = [], []

    def put_grid(self, page):
        """One 0x18 [id, x, y, page]: its return."""
        e = self.e
        e.mu.mem_write(self.pkt, struct.pack("<BIIII", 0x18, 101, 2, 3, page))
        return e.call(0x54ABB0, self.pkt, 17, ecx=self.game, edx=self.player, limit=LIMIT)

    def take(self):
        """One 0x19 [id]: "moved", or its return."""
        e = self.e
        e.mu.mem_write(self.pkt, struct.pack("<BI", 0x19, 101))
        try:
            return e.call(0x54ACD0, self.pkt, 5, ecx=self.game, edx=self.player, limit=LIMIT)
        except Moved:
            return "moved"


def put_model(page, town, trading, mutant):
    """The reading of FUN_0054abb0 with the item in hand: (return, page set, put)."""
    if page == 4:
        ok = town or mutant == "stash_anywhere"
        refused = 3
    elif page == 2:
        ok, refused = trading or mutant == "trade_page_free", 3
    elif page == 3:
        ok, refused = mutant != "cube_needs_window", 3
    else:
        ok, refused = page == 0, 2
    return (0, [page], 1) if ok else (refused, [], 0)


def take_model(page, window, movie, mutant):
    """The reading of 0x19 on a stored item with an empty cursor: a window or a movie past page 0."""
    busy = window or (movie and mutant != "movie_not_busy")
    if page == 1:                                        # FUN_0054acd0's own test (FUN_00628250 == 1)
        return 3
    return "moved" if page == 0 or busy or mutant == "take_needs_no_window" else 3


def run(game, mutant=""):
    """Both handlers over every page and state: the case count."""
    count = 0
    for page, town, trading, window in itertools.product(range(8), (True, False), (True, False), (True, False)):
        game.world(4, page, window, False, True)
        game.town, game.trading = town, trading
        got = game.put_grid(page)
        want = put_model(page, town, trading, mutant)
        need((got, game.page_set, len(game.puts)) == want, f"put page {page} town {town} trade {trading}: "
             f"{(got, game.page_set, len(game.puts))} vs {want}")
        count += 1
    for page, window, movie in itertools.product((0, 1, 2, 3, 4), (True, False), (True, False)):
        game.world(0, page, window, movie, False)
        got = game.take()
        want = take_model(page, window, movie, mutant)
        need(got == want, f"take page {page} window {window} movie {movie}: {got} vs {want}")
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
            raise SystemExit(f"item_page_gates: mutant {mutant} was not caught")
    elif not args:
        print(f"ok: {run(game)} cases, game.exe as read")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
