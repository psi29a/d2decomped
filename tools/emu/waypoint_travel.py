# SPDX-License-Identifier: GPL-3.0-or-later
"""Waypoint travel's gates, by game.exe's own FUN_00584f60.

    export D2_MPQ_DIR=/path/to/d2
    uv run python waypoint_travel.py [--mutation-check]
    uv run python waypoint_travel.py inc > ../../tests/game/waypoint_travel_cases.inc

`inc` prints the C++ test's frozen cases.

The operate table at 0x732d18 is game.exe's own. Every call is hooked, its
arguments checked: the object FUN_00552f60 and its record FUN_00621b30, the
levels FUN_0061a1b0, the interaction's end FUN_00554190, the player's waypoint
record FUN_00547f50, FUN_00660e00 / FUN_00660e50 (the level's index and bit),
the town test FUN_0061aaf0, the move FUN_0053aec0 and, after it, the arrival's
room test FUN_00619e50 and FUN_00547170. Over objects, operate functions, every
destination level and the bit.
"""
# gaps-runs: 0x584f60
import itertools
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

TRAVEL = 0x584F60
FROM = 40
TOWNS = (1, 40, 75, 103, 109)
SPECIAL = (0x2E, 0x4A, 0x85, 0x86, 0x87, 0x88)
MUTANTS = ("same_level", "bit_ignored", "any_object", "town_spot_only", "kept_open")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"waypoint_travel: {what}")


def observe(exe=None):
    """Each case (object, OperateFn, destination, has index, bit) with game.exe's calls."""
    e = emu.Emu(exe=exe)
    game, body, player, record, old_room, new_room, flags = (e.alloc(0x200) for _ in range(7))
    now, log = {}, []

    def find(e):
        """FUN_00552f60(game, 2, id)."""
        need((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)) == (game, 2, 0x55), "object args")
        return body if now["object"] else 0

    def room_of(e):
        """FUN_00620bb0: the waypoint's room, or the player's after the move."""
        need(e.arg(0) in (body, player), "room of another unit")
        return old_room if e.arg(0) == body else new_room

    def index(e):
        """FUN_00660e00(destination, &index)."""
        need(e.arg(0) == now["to"], "index level")
        if not now["index"]:
            return 0
        e.w32(e.arg(1), 7)
        return 1

    def bit(e):
        """FUN_00660e50(record, index)."""
        need((e.arg(0), e.arg(1)) == (flags, 7), "bit args")
        return now["bit"]

    def move(e):
        """FUN_0053aec0(game, player, level, spot)."""
        need((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)) == (game, player), "move args")
        log.append(("move", e.arg(0), e.arg(1)))
        return 0

    e.hook(0x552F60, find, 1)
    e.hook(0x621B30, lambda e: record, 1)
    e.hook(0x620BB0, room_of, 1)
    e.hook(0x61A1B0, lambda e: FROM, 1)
    e.hook(0x554190, lambda e: log.append(("closed",)) or 0, 1)
    e.hook(0x547F50, lambda e: flags, 0)
    e.hook(0x660E00, index, 2)
    e.hook(0x660E50, bit, 2)
    e.hook(0x61AAF0, lambda e: int(e.arg(0) in TOWNS), 1)
    e.hook(0x53AEC0, move, 2)
    e.hook(0x6427F0, lambda e: 0, 1)
    e.hook(0x619E50, lambda e: 0, 5)
    e.hook(0x547170, lambda e: 0, 1)

    levels = (0, FROM, 3, *TOWNS, *SPECIAL, 0x84, 0x89)
    for has_object, operate, to, has_index, lit in itertools.product((0, 1), (22, 23, 0x65), levels, (0, 1), (0, 1)):
        now.update(object=has_object, to=to, index=has_index, bit=lit)
        log.clear()
        e.mu.mem_write(record + 0x1B3, bytes([operate]))
        e.call(TRAVEL, 0x55, to, ecx=game, edx=player)
        yield (has_object, operate, to, has_index, lit), list(log)


def model(case, mutant=None):
    """The reading, line for line."""
    has_object, operate, to, has_index, lit = case
    if not has_object or (operate != 23 and not (mutant == "any_object" and operate < 0x65)):
        return []
    calls = [] if mutant == "kept_open" else [("closed",)]
    if (to == FROM and mutant != "same_level") or to == 0 or not has_index or not (lit or mutant == "bit_ignored"):
        return calls
    special = to in TOWNS or (to in SPECIAL and mutant != "town_spot_only")
    return calls + [("move", to, 0xD if special else 0)]


def inc(exe=None):
    """Print the cases tests/game/test_object_oracles.cpp freezes: whether the player moves."""
    print("// game.exe's FUN_00584f60 (tools/emu/waypoint_travel.py inc), from level 40: object there, its")
    print("// OperateFn, destination, the destination has a waypoint, its bit; then whether the player moves.")
    for (has_object, operate, to, has_index, lit), log in observe(exe):
        print(f"    {{ {has_object}, {operate}, {to}, {has_index}, {lit}, {int(any(c[0] == 'move' for c in log))} }},")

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
    print(f"ok: {len(seen)} waypoint travel cases, {sum(any(c[0] == 'move' for c in got) for _case, got in seen)} move")
    if args:
        for mutant in MUTANTS:
            caught = sum(got != model(case, mutant) for case, got in seen)
            need(caught, f"mutant {mutant} was not caught")
            print(f"caught: {mutant}: {caught} cases")


if __name__ == "__main__":
    main()
