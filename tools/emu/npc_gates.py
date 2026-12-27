# SPDX-License-Identifier: GPL-3.0-or-later
"""Three small town gates, by game.exe's own code: the gamble identify
FUN_00578640, the end of a talk FUN_00579130 and the hireling's re-seat
FUN_005773d0.

    export D2_MPQ_DIR=/path/to/d2
    uv run python npc_gates.py [--mutation-check]

Hooked, their arguments checked: the player data FUN_006221a0, the item lookup
FUN_00552f60, the identify FUN_00562590, the talker unlink FUN_00572e00, the
merc FUN_00574ec0, the path getters FUN_006488c0 / FUN_00648900 and the pet
move FUN_005754b0. FUN_006280a0 and FUN_00554190 run for real. d2d
identifies a gambled item as it is bought, so only game.exe is checked here.
"""
# gaps-runs: 0x578640 0x579130 0x5773d0
import itertools
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

MUTANTS = ("any_item", "identified_again", "no_reset", "list_for_any_unit", "dead_merc_moves", "static_by_path")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"npc_gates: {what}")


def observe(exe=None):
    """(name, case, game.exe's answer) over every branch of the three functions."""
    e = emu.Emu(exe=exe)
    game, player, pdata, item, data, npc, mdata, path = (e.alloc(0x200) for _ in range(8))
    e.w32(item, 4)
    e.w32(item + 0x14, data)
    now, calls = {}, []

    def regs(e):
        """The call's ECX and EDX."""
        return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

    def lookup(e):
        """FUN_00552f60: the item for the guid, or none."""
        need(regs(e) == (game, 4) and e.arg(0) == now["asked"], "lookup args")
        return item if now["exists"] else 0

    def identify(e):
        """FUN_00562590: the item identified, recorded."""
        need(regs(e) == (game, player) and e.arg(0) == item, "identify args")
        calls.append("identify")
        return 0

    def unlink(e):
        """FUN_00572e00: the talker unlinked, its list kept."""
        need(regs(e) == (game, player), "unlink args")
        calls.append(("unlink", e.arg(0)))
        return 0

    def merc(e):
        """FUN_00574ec0: the merc, dead ones only when asked for."""
        need(regs(e) == (game, player) and (e.arg(0), e.arg(1)) == (7, 0), "merc args")
        return 1 if now["merc"] == 1 else 0

    def get(which, value):
        """A hook answering one path coordinate."""
        def hook(e):
            """FUN_006488c0 / FUN_00648900: the coordinate."""
            need(e.arg(0) == path, "path arg")
            return value
        return hook

    def move(e):
        """FUN_005754b0: the pets moved to the spot."""
        need(regs(e) == (game, player), "move args")
        calls.append(("move", e.arg(0), e.arg(1)))
        return 0

    e.hook(0x6221A0, lambda e: pdata, 1)
    e.hook(0x552F60, lookup, 1)
    e.hook(0x562590, identify, 1)
    e.hook(0x572E00, unlink, 1)
    e.hook(0x574EC0, merc, 2)
    e.hook(0x6488C0, get("x", 111), 1)
    e.hook(0x648900, get("y", 222), 1)
    e.hook(0x5754B0, move, 2)

    for match, exists, identified in itertools.product((0, 1), (0, 1), (0, 1)):
        calls.clear()
        now.update(asked=900, exists=exists)
        e.w32(pdata + 0x6C, 900 if match else 901)
        e.w32(data + 0x18, 0x10 if identified else 0)
        e.call(0x578640, 900, ecx=game, edx=player)
        yield "gamble", (match, exists, identified), tuple(calls)

    for given, kind, has_data in itertools.product((0, 1), (0, 1, 2), (0, 1)):
        calls.clear()
        e.w32(player + 0x64, 5)
        e.w32(player + 0x68, 1)
        e.mu.mem_write(player + 0x6C, b"\x01")
        e.w32(npc, kind)
        e.w32(npc + 0x14, mdata if has_data else 0)
        e.w32(mdata + 0x30, 0xABC)
        e.call(0x579130, npc if given else 0, ecx=game, edx=player)
        reset = (e.s32(player + 0x64), e.r32(player + 0x68), e.read(player + 0x6C, 1)[0])
        yield "talk_end", (given, kind, has_data), (reset,) + tuple(calls)

    for merc_state, kind, has_path in itertools.product((0, 1, 2), (0, 1, 2, 3, 4, 5, 6), (0, 1)):
        static = kind in (2, 4, 5)
        if static and not has_path:
            continue                                  # game.exe reads through the null path
        calls.clear()
        now["merc"] = merc_state
        e.w32(player, kind)
        e.w32(player + 0x2C, path if has_path else 0)
        e.w32(path + 0xC, 333)
        e.w32(path + 0x10, 444)
        e.call(0x5773D0, ecx=game, edx=player)
        e.w32(player, 0)
        yield "reseat", (merc_state, kind, has_path), tuple(calls)


def model(name, case, mutant=None):
    """The reading, line for line."""
    if name == "gamble":
        match, exists, identified = case
        hit = (match or mutant == "any_item") and exists and (not identified or mutant == "identified_again")
        return ("identify",) if hit else ()
    if name == "talk_end":
        given, kind, has_data = case
        reset = (5, 1, 1) if mutant == "no_reset" else (-1, 6, 0)
        listed = given and has_data and (kind == 1 or mutant == "list_for_any_unit")
        return (reset, ("unlink", 0xABC if listed else 0))
    merc_state, kind, has_path = case
    if merc_state != 1 and not (merc_state == 2 and mutant == "dead_merc_moves"):
        return ()
    if kind in (2, 4, 5) and mutant != "static_by_path":
        return (("move", 333, 444),)
    return (("move", 111, 222) if has_path else ("move", 0, 0),)


def main():
    """Run game.exe against the reading; with --mutation-check, each mutant must be caught."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args not in ([], ["--mutation-check"]):
        sys.exit(__doc__)
    got = list(observe(exe))
    wrong = [(name, case, seen, model(name, case)) for name, case, seen in got if seen != model(name, case)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(got)} gate cases")
    if args:
        for mutant in MUTANTS:
            caught = sum(seen != model(name, case, mutant) for name, case, seen in got)
            need(caught, f"mutant {mutant} was not caught")
            print(f"caught: {mutant}: {caught} cases")


if __name__ == "__main__":
    main()
