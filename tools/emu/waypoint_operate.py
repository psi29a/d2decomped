# SPDX-License-Identifier: GPL-3.0-or-later
"""A waypoint touched, by game.exe's own FUN_00584e30.

    export D2_MPQ_DIR=/path/to/d2
    uv run python waypoint_operate.py [--mutation-check]
    uv run python waypoint_operate.py inc > ../../tests/game/waypoint_operate_cases.inc

`inc` prints the C++ test's frozen cases.

Every call is hooked, its arguments checked: the level FUN_0061a1b0, the
player's data FUN_006221a0, the level's waypoint index FUN_00660e00, the bit set
FUN_00660ec0, the mode FUN_00624690, the event FUN_005417d0, the busy test
FUN_00535060, the record copy FUN_006610b0, the menu packet FUN_0053d960 (0x63)
and the interaction FUN_00554120. Over difficulties, a level with and without an
index, modes 0..2 and a busy player: the calls in order and EAX.
"""
# gaps-runs: 0x584e30
import itertools
import struct
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

WAYPOINT = 0x584E30
MUTANTS = ("lit_only_unlit", "busy_ignored", "opening_waits", "no_bit")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"waypoint_operate: {what}")


def observe(exe=None):
    """Each case (difficulty, index, mode, busy) with game.exe's (EAX, calls)."""
    e = emu.Emu(exe=exe)
    game, body, player, ctx, record, room, data, client = (e.alloc(0x200) for _ in range(8))
    for off, value in ((0, game), (4, body), (8, player), (0x10, 119)):
        e.w32(ctx + off, value)
    e.w32(body + 0xC, 0x55)
    for diff in range(3):
        e.w32(data + 0x1C + 4 * diff, 0x1000 + diff)
    now, log = {}, []

    def index(e):
        """FUN_00660e00(level 39, &index)."""
        need(e.arg(0) == 39, "index level")
        if now["index"] is None:
            return 0
        e.w32(e.arg(1), now["index"])
        return 1

    def logged(name, *values):
        """A hook that records `name` with the values read by each of `values`."""
        def hook(e):
            log.append((name, *(value(e) for value in values)))
            return 0
        return hook

    def packet(e):
        """FUN_0053d960(client, buffer): the menu, 0x63 and the object's id."""
        need(e.mu.reg_read(UC_X86_REG_ECX) == client, "packet client")
        op, unit = struct.unpack("<BI", e.read(e.mu.reg_read(UC_X86_REG_EDX), 5))
        log.append(("menu", op, unit))
        return 0

    def arg(i):
        """The i-th stack argument."""
        return lambda e: e.arg(i)

    def reg(which):
        """A register argument."""
        return lambda e: e.mu.reg_read(which)

    e.hook(0x620BB0, lambda e: room, 1)
    e.hook(0x61A1B0, lambda e: 39, 1)
    e.hook(0x6221A0, lambda e: data, 1)
    e.hook(0x660E00, index, 2)
    e.hook(0x660EC0, logged("bit", arg(0), arg(1)), 2)
    e.hook(0x624690, logged("mode", arg(1)), 2)
    e.hook(0x640E90, lambda e: record, 1)
    e.hook(0x5417D0, logged("event", arg(0), arg(1)), 4)
    e.hook(0x535060, lambda e: now["busy"], 0)
    e.hook(0x6610B0, logged("copy", arg(0)), 2)
    e.hook(0x5531C0, lambda e: client, 1)
    e.hook(0x53D960, packet, 0)
    e.hook(0x554120, logged("busy_with", arg(1), arg(2)), 3)

    for diff, has, mode, busy in itertools.product(range(3), (None, 0, 8), (0, 1, 2), (0, 1)):
        now.update(index=has, busy=busy)
        log.clear()
        e.mu.mem_write(game + 0x6D, bytes([diff]))
        e.w32(game + 0xA8, 100)
        e.w32(body + 0x10, mode)
        e.w32(record + 0xDC, 15 << 8)
        eax = e.call(WAYPOINT, ecx=ctx) & 0xFFFFFFFF
        yield (diff, has, mode, busy), (eax, list(log))


def model(case, mutant=None):
    """The reading, line for line."""
    diff, has, mode, busy = case
    calls = []
    if has is not None and mutant != "no_bit" and not (mutant == "lit_only_unlit" and mode):
        calls.append(("bit", 0x1000 + diff, has))
    if mode == 0:
        calls += [("mode", 1), ("event", 1, 116)]
    elif (mode == 2 or (mode == 1 and mutant != "opening_waits")) and (not busy or mutant == "busy_ignored"):
        calls += [("copy", 0x1000 + diff), ("menu", 0x63, 0x55), ("busy_with", 2, 0x55)]
    return 1, calls


def inc(exe=None):
    """Print the cases tests/game/test_object_oracles.cpp freezes (player not busy)."""
    print("// game.exe's FUN_00584e30 (tools/emu/waypoint_operate.py inc), the player not busy: difficulty, the")
    print("// level's waypoint index (-1 none), the object's mode; then bit set, starts to light, menu.")
    for (diff, has, mode, busy), (_eax, calls) in observe(exe):
        if not busy:
            names = [call[0] for call in calls]
            index = -1 if has is None else has
            print(f"    {{ {diff}, {index}, {mode}, {int('bit' in names)}, {int('mode' in names)}, {int('menu' in names)} }},")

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
    print(f"ok: {len(seen)} waypoint cases")
    if args:
        for mutant in MUTANTS:
            caught = sum(got != model(case, mutant) for case, got in seen)
            need(caught, f"mutant {mutant} was not caught")
            print(f"caught: {mutant}: {caught} cases")


if __name__ == "__main__":
    main()
