# SPDX-License-Identifier: GPL-3.0-or-later
"""Wirt's body and a leg with no floor, by game.exe's own FUN_00583e70 and FUN_00559a30.

    export D2_MPQ_DIR=/path/to/d2
    uv run python wirt_leg.py [--mutation-check]

The body's operate function and the coded drop it calls run for real. Hooked,
their arguments checked: the code lookup FUN_00633680, the item level
FUN_0061dca0, the object's spot and room (FUN_00620870, FUN_00620bb0,
FUN_0061a1b0), the floor search FUN_00555da0 (none, or a spot), the item's
making FUN_00558d90 (none, or an item), the mode FUN_00624690, the record
FUN_00640e90 and the events FUN_005417d0. Every combination of floor, item,
mode and frame count: the calls in order and EAX. With no item made the body
keeps mode 0 and queues nothing, so it can be operated again
(tests/game/test_wirt_no_floor.cpp).
"""
# gaps-runs: 0x583e70 0x559a30
import itertools
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

WIRT = 0x583E70
MUTANTS = ("drop_ignored", "made_ignored", "gold_early")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"wirt_leg: {what}")


def observe(exe=None):
    """Each case with game.exe's (EAX, calls)."""
    e = emu.Emu(exe=exe)
    game, body, ctx, record, room, item = (e.alloc(0x200) for _ in range(6))
    e.w32(ctx, game)
    e.w32(ctx + 4, body)
    e.w32(ctx + 0x10, 77)
    now, log = {}, []

    def spot(e):
        """FUN_00555da0(room, from, to, ...): the floor search."""
        need(e.mu.reg_read(UC_X86_REG_ECX) == room, "spot room")
        log.append(("floor",))
        return room if now["floor"] else 0

    def make(e):
        """FUN_00558d90(game, request): the request's class (+0x14) and mode (+0x18)."""
        request = e.mu.reg_read(UC_X86_REG_EDX)
        need(e.mu.reg_read(UC_X86_REG_ECX) == game, "make game")
        log.append(("make", e.r32(request + 0x14), e.r32(request + 0x18)))
        return item if now["made"] else 0

    def lookup(e):
        """FUN_00633680('leg '): the class."""
        need(e.arg(0) == 0x2067656C, f"code {e.arg(0):x}")
        return 0x123

    def mode(e):
        """FUN_00624690(object, mode)."""
        need(e.arg(0) == body, "mode unit")
        log.append(("mode", e.arg(1)))
        return 0

    def event(e):
        """FUN_005417d0(game, object, type, frame, 0, 0)."""
        need((e.mu.reg_read(UC_X86_REG_ECX), e.arg(2), e.arg(3)) == (game, 0, 0), "event args")
        log.append(("event", e.arg(0), e.arg(1)))
        return 0

    e.hook(0x620BB0, lambda e: room, 1)
    e.hook(0x61A1B0, lambda e: 39, 1)
    e.hook(0x61DCA0, lambda e: 28, 3)
    e.hook(0x620870, lambda e: 0, 2)
    e.hook(0x633680, lookup, 1)
    e.hook(0x555DA0, spot, 3)
    e.hook(0x558D90, make, 1)
    e.hook(0x624690, mode, 2)
    e.hook(0x640E90, lambda e: record, 1)
    e.hook(0x5417D0, event, 4)

    for floor, made, was, frames, frame in itertools.product((0, 1), (0, 1), (0, 1, 2), (0, 12, 255), (0, 100)):
        now.update(floor=floor, made=made)
        log.clear()
        e.mu.mem_write(body, bytes(0x200))
        e.w32(body, 2)
        e.w32(body + 0x10, was)
        e.w32(body + 0x80, game)
        e.w32(record + 0xDC, frames << 8)
        e.w32(game + 0xA8, frame)
        eax = e.call(WIRT, ecx=ctx) & 0xFFFFFFFF
        yield (floor, made, was, frames, frame), (eax, list(log))


def model(case, mutant=None):
    """The reading, line for line."""
    floor, made, was, frames, frame = case
    calls = []
    if was == 0:
        calls.append(("floor",))
        if floor:
            calls.append(("make", 0x123, 3))
        opens = (floor or mutant == "drop_ignored") and (made or mutant in ("drop_ignored", "made_ignored"))
        if opens:
            calls += [("mode", 1), ("event", 1, frame + frames + 1), ("event", 7, frame + (9 if mutant == "gold_early" else 10))]
    return 1, calls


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
    print(f"ok: {len(seen)} Wirt's body cases")
    if args:
        for mutant in MUTANTS:
            caught = sum(got != model(case, mutant) for case, got in seen)
            need(caught, f"mutant {mutant} was not caught")
            print(f"caught: {mutant}: {caught} cases")


if __name__ == "__main__":
    main()
