# SPDX-License-Identifier: GPL-3.0-or-later
"""The portal shrine's effect, by game.exe's own FUN_00582a30.

    export D2_MPQ_DIR=/path/to/d2
    uv run python shrine_portal.py [--mutation-check]

Every call is hooked, its arguments checked: the player's room FUN_00620bb0 and
spot FUN_00620870, the room's level FUN_0061a1b0, its act FUN_006427f0 and
town FUN_0061ab70, the free-spot search FUN_0064e7b0 (size 3, mask 0x1c09) and
the portal FUN_0056d130. The search moves the spot or finds none: the portal is
asked 5 subtiles on each axis of the spot found, to the act's town, object
0x3b, or not at all.
"""
# gaps-runs: 0x582a30
import itertools
import struct
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX

PORTAL = 0x582A30
MUTANTS = ("from_player", "no_offset", "found_ignored")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"shrine_portal: {what}")


def observe(exe=None):
    """Each case (spot, move or None, level) with game.exe's portal request or None."""
    e = emu.Emu(exe=exe)
    game, player, ctx, room = (e.alloc(0x100) for _ in range(4))
    e.w32(ctx, game)
    e.w32(ctx + 8, player)
    now, asked = {}, []

    def position(e):
        """FUN_00620870(player, &spot)."""
        need(e.arg(0) == player, "position of another unit")
        e.mu.mem_write(e.arg(1), struct.pack("<ii", *now["at"]))
        return 0

    def search(e):
        """FUN_0064e7b0(room, &spot, 3, 0x1c09, 0)."""
        need((e.arg(0), e.arg(2), e.arg(3), e.arg(4)) == (room, 3, 0x1C09, 0), "search args")
        x, y = struct.unpack("<ii", e.read(e.arg(1), 8))
        need((x, y) == now["at"], "search from another spot")
        if now["move"] is None:
            return 0
        e.mu.mem_write(e.arg(1), struct.pack("<ii", x + now["move"][0], y + now["move"][1]))
        return room

    def portal(e):
        """FUN_0056d130(game, room, x, y, town, 0, 0x3b, 0)."""
        need(e.mu.reg_read(UC_X86_REG_ECX) == game, "portal game")
        need((e.arg(0), e.arg(4), e.arg(5), e.arg(6)) == (room, 0, 0x3B, 0), "portal args")
        asked.append((e.arg(1), e.arg(2), e.arg(3)))
        return 1

    e.hook(0x620BB0, lambda e: room, 1)
    e.hook(0x620870, position, 2)
    e.hook(0x61A1B0, lambda e: now["level"], 1)
    e.hook(0x6427F0, lambda e: {1: 0, 40: 1, 75: 2, 103: 3, 109: 4}[e.arg(0)], 1)
    e.hook(0x61AB70, lambda e: (1, 40, 75, 103, 109)[e.arg(0) & 0xFF], 1)
    e.hook(0x64E7B0, search, 5)
    e.hook(0x56D130, portal, 7)
    for at, move, level in itertools.product(((5, 5), (1000, 4321)), (None, (0, 0), (-3, 2), (7, -9)), (1, 40, 75, 103, 109)):
        now.update(at=at, move=move, level=level)
        asked.clear()
        e.call(PORTAL, ecx=ctx)
        need(len(asked) <= 1, f"portals {asked}")
        yield (at, move, level), asked[0] if asked else None


def model(case, mutant=None):
    """The reading, line for line."""
    at, move, level = case
    if move is None and mutant != "found_ignored":
        return None
    move = move or (0, 0)
    spot = at if mutant == "from_player" else (at[0] + move[0], at[1] + move[1])
    off = 0 if mutant == "no_offset" else 5
    return spot[0] + off, spot[1] + off, level


def main():
    """Run the check, with --mutation-check the mutants too."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args not in ([], ["--mutation-check"]):
        sys.exit(__doc__)
    seen = list(observe(exe))
    wrong = [(case, got, model(case)) for case, got in seen if got != model(case)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(seen)} portal shrine cases")
    if args:
        for mutant in MUTANTS:
            caught = sum(got != model(case, mutant) for case, got in seen)
            need(caught, f"mutant {mutant} was not caught")
            print(f"caught: {mutant}: {caught} cases")


if __name__ == "__main__":
    main()
