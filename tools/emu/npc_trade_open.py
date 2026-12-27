# SPDX-License-Identifier: GPL-3.0-or-later
"""A vendor's trade or gamble opening, by game.exe's own FUN_00578b30 and FUN_00578ae0.

    export D2_MPQ_DIR=/path/to/d2
    uv run python npc_trade_open.py [--mutation-check]

Hooked, their arguments checked: the NPC record FUN_00535f10, the player's
proxy at the vendor FUN_00536cb0, the stock fill FUN_00576980, the hire-list
roll FUN_00576070 and the gamble list roll FUN_00578790. FUN_00578ae0 runs for
real on a planted list of players who hold a gamble list. Every case's calls in
order and the record's bytes and proxy flag after. d2d's side is World::deal
(stocks, kept_gambles); this checks game.exe alone.
"""
# gaps-runs: 0x578b30 0x578ae0
import random
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

OPEN = 0x578B30
HIRERS = (0x96, 0xC6, 0xFC, 0x203)
CLASSES = HIRERS + (0x93, 0x16F, 0x97)
GUID = 77
MUTANTS = ("always_reroll_gamble", "restock_each_open", "tyrael_hires", "rolled_only_for_hirers", "gamble_without_stock")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"npc_trade_open: {what}")


def cases(count=6000):
    """Random record bytes, mode, class and the guids already holding a gamble list."""
    rng = random.Random(3)
    for _ in range(count):
        yield {"npc": rng.random() < 0.95, "record": rng.random() < 0.93, "gamble": rng.randrange(2),
               "class": rng.choice(CLASSES), "has_c": rng.randrange(2), "stocked": rng.randrange(2),
               "rolled": rng.randrange(2), "trader": rng.randrange(2),
               "holders": tuple(rng.sample((GUID, 1, 2, 3), rng.randrange(0, 4)))}


def observe(exe=None):
    """Each case with game.exe's (calls, record bytes +0x20 / +0x21, proxy flag)."""
    e = emu.Emu(exe=exe)
    game, player, npc, record, proxy = (e.alloc(0x200) for _ in range(5))
    nodes = [e.alloc(0x10) for _ in range(4)]
    e.w32(player + 0xC, GUID)
    now, calls = {}, []

    def regs(e):
        """The call's ECX and EDX."""
        return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

    def rec(e):
        """FUN_00535f10: the NPC record, or none."""
        need(regs(e) == (game, npc), "record args")
        return record if now["record"] else 0

    def proxy_of(e):
        """FUN_00536cb0: the player's proxy at the vendor."""
        need(regs(e) == (game, record) and e.arg(0) == player, "proxy args")
        calls.append("proxy")
        return proxy

    def fill(e):
        """FUN_00576980: the stock filled (recorded)."""
        need(regs(e) == (game, player) and (e.arg(0), e.arg(1)) == (npc, record + 0x20), "fill args")
        calls.append("fill")
        return 0

    def roll(e):
        """FUN_00576070: the hire list rolled (recorded)."""
        need(regs(e)[0] == game and e.arg(0) == record, "hire roll args")
        calls.append("hire_roll")
        return 0

    def gamble(e):
        """FUN_00578790: the gamble list rolled (recorded)."""
        need(regs(e)[0] == game and (e.arg(0), e.arg(1)) == (player, record), "gamble roll args")
        calls.append("gamble_roll")
        return 0

    e.hook(0x535F10, rec, 1)
    e.hook(0x536CB0, proxy_of, 1)
    e.hook(0x576980, fill, 2)
    e.hook(0x576070, roll, 1)
    e.hook(0x578790, gamble, 2)

    for case in cases():
        now.clear()
        now.update(case)
        calls.clear()
        e.w32(npc + 4, case["class"])
        e.mu.mem_write(record, bytes(0x40))
        e.w32(record + 0xC, case["has_c"])
        for at, holder in enumerate(case["holders"]):
            e.w32(nodes[at] + 4, holder)
            e.w32(nodes[at] + 8, nodes[at + 1] if at + 1 < len(case["holders"]) else 0)
        e.w32(record + 8, nodes[0] if case["holders"] else 0)
        e.mu.mem_write(record + 0x20, bytes([case["stocked"], case["rolled"], 0, case["trader"]]))
        e.mu.mem_write(proxy + 4, b"\x07")
        e.call(OPEN, npc if case["npc"] else 0, case["gamble"], ecx=game, edx=player)
        yield case, (tuple(calls), e.read(record + 0x20, 2), e.read(proxy + 4, 1)[0])


def model(case, mutant=None):
    """The reading, line for line."""
    calls, flag = [], 7
    stocked, rolled = case["stocked"], case["rolled"]
    if case["npc"] and case["record"]:
        if case["gamble"]:
            if case["has_c"] or mutant == "gamble_without_stock":
                calls.append("proxy")
                flag = 1
                if GUID not in case["holders"] or mutant == "always_reroll_gamble":
                    calls.append("gamble_roll")
        elif case["trader"]:
            calls.append("proxy")
            flag = 0
            if not stocked or mutant == "restock_each_open":
                calls.append("fill")
                stocked = 1
            hirers = HIRERS + ((0x16F,) if mutant == "tyrael_hires" else ())
            if not rolled:
                if case["class"] in hirers:
                    calls.append("hire_roll")
                if mutant != "rolled_only_for_hirers" or case["class"] in hirers:
                    rolled = 1
    return tuple(calls), bytes([stocked, rolled]), flag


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
    wrong = [(case, seen, model(case)) for case, seen in got if seen != model(case)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(got)} trade-open cases")
    if args:
        for mutant in MUTANTS:
            caught = sum(seen != model(case, mutant) for case, seen in got)
            need(caught, f"mutant {mutant} was not caught")
            print(f"caught: {mutant}: {caught} cases")


if __name__ == "__main__":
    main()
