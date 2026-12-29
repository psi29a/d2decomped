# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the trade's pickup gates in stock game.exe 1.14d: FUN_005672d0 (trade_items_takeable), as FUN_00567c70
calls it, and write the C++ fixture.

    cd tools/emu && uv run python trade_takeable.py --exe /path/to/game.exe --mutation-check
    cd tools/emu && uv run python trade_takeable.py --exe /path/to/game.exe --out ../../tests/trade_takeable_cases.inc

# gaps-runs: FUN_005672d0

FUN_005672d0 (0x5672d0..0x567321, RET 4) takes the giver in EAX, the taker in EBX and the game on the stack. It
walks the giver's inventory list and asks FUN_0055cc90 (ECX the game, EDX the taker, stack the item) about each
item on page 2, the trade's. The first refusal answers 0, the end of the list 1.

FUN_00567c70 calls it twice (0x567e8f..0x567eb6): the first player's offer against the second player, and, when
that passes, the other way round. A refusal of either goes to 0x56803e, the undo. The cases run that piece and
both calls for real, with the list and page reads real too. Only the gate FUN_0055cc90 is hooked: it logs what it
is asked and answers per item. tests/test_player_trade.cpp gives d2d's rules the same inventories and answers and
wants the same questions in the same order.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn import UC_HOOK_CODE
from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDI, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu
from _inventory_world import Arena

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
GATE = 0x55CC90
GATES_FROM, BOTH_PASS, REFUSED = 0x567E8F, 0x567EB6, 0x56803E
PAGE = 0x45                     # the page byte in item data (FUN_00628250)
OFFERED = 2
MOST = 4                        # items a player has


class World:
    """Two players with inventory lists, and the hooked gate."""

    def __init__(self, exe):
        self.e = emu.Emu(str(exe))
        self.arena = Arena(self.e)
        self.asked, self.refuses = [], set()
        self.e.hook(GATE, self.gate, 1)
        self.ends = []
        for stop in (BOTH_PASS, REFUSED):
            self.e.mu.hook_add(UC_HOOK_CODE, self.end, None, stop, stop)

    def end(self, uc, at, _size, _data):
        self.ends.append(at)
        uc.emu_stop()

    def gate(self, e):
        item = e.arg(0)
        self.asked.append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), item))
        return int(item not in self.refuses)

    def player(self, items):
        """A player whose list holds `items`: (page, the taker may have it)."""
        unit, inventory = self.arena.new(0x80), self.arena.inventory()
        self.e.w32(unit + 0x60, inventory)
        link, made = inventory + 0xC, []
        for page, allowed in items:
            item = self.arena.item(inv=inventory)
            data = self.arena.data(item)
            self.e.mu.mem_write(data + PAGE, bytes([page]))
            self.e.w32(link, item)
            link = data + 0x64
            made.append(item)
            if not allowed:
                self.refuses.add(item)
        return unit, made

    def run(self, case):
        """(1 both may take, 0 refused; the questions as (the giver, the item's place in the list))."""
        self.arena.reset()
        self.asked, self.refuses = [], set()
        game = self.arena.new(0x100)
        units, made = zip(*(self.player(items) for items in case), strict=True)
        mu = self.e.mu
        top = emu.STACK + emu.STACK_SIZE - 0x1000
        self.e.w32(top + 8, game)
        for register, value in ((UC_X86_REG_EBP, top), (UC_X86_REG_ESP, top - 0x40), (UC_X86_REG_EBX, game),
                                (UC_X86_REG_EDI, units[0]), (UC_X86_REG_ESI, units[1])):
            mu.reg_write(register, value)
        self.ends = []
        mu.emu_start(GATES_FROM, emu.RET_MAGIC, count=5000)
        if len(self.ends) != 1 or mu.reg_read(UC_X86_REG_ESP) != top - 0x40:
            raise SystemExit(f"stopped at {mu.reg_read(UC_X86_REG_EIP):#x} for {case}")
        questions = []
        for asked_game, taker, item in self.asked:
            giver = 0 if item in made[0] else 1
            if asked_game != game or taker != units[1 - giver]:
                raise SystemExit(f"the gate was asked for the wrong taker or game in {case}")
            questions.append((giver, made[giver].index(item)))
        return int(self.ends[0] == BOTH_PASS), questions


def model(case, bent=""):
    """What the reading says; `bent` plants one defect."""
    questions, passes = [], 1
    for giver in ((1, 0) if bent == "second_first" else (0, 1)):
        for place, (page, allowed) in enumerate(case[giver]):
            if page != OFFERED and not (bent == "any_page" or (bent == "pack_too" and page == 0)):
                continue
            questions.append((giver, place))
            if allowed == (bent == "gate_inverted"):
                passes = 0
                if bent != "asks_on":
                    break
        if not passes and bent != "both_sides":
            break
    return passes, questions


MUTATIONS = ("second_first", "any_page", "pack_too", "gate_inverted", "asks_on", "both_sides")


def cases(count, seed):
    yield [], []
    yield [(2, 1)], [(2, 1)]
    yield [(2, 0)], [(2, 0)]
    yield [(2, 1)], [(2, 0)]
    yield [(0, 0), (4, 0), (3, 0)], [(0, 0)]
    yield [(2, 0), (2, 1)], [(2, 1)]
    rng = random.Random(seed)
    for _ in range(count):
        yield tuple([(rng.choice((2, 2, 2, 0, 0, 3, 4)), int(rng.random() < 0.8)) for _ in range(rng.randint(0, MOST))]
                    for _ in range(2))


def side(items):
    """A player's items as the fixture has them: the page, then y or n (may be taken), for each."""
    return '"' + "".join(f"{page}{'ny'[allowed]}" for page, allowed in items) + '"'


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--count", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=20261226)
    parser.add_argument("--out", type=Path, help="write the C++ fixture (its first 120 cases)")
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    if hashlib.sha256(options.exe.read_bytes()).hexdigest() != SHA256:
        parser.error("expected stock game.exe 1.14d")
    world = World(options.exe)
    results = []
    for case in cases(options.count, options.seed):
        got = world.run(case)
        if got != model(case):
            raise SystemExit(f"{case}: game.exe {got}, the reading says {model(case)}")
        results.append((case, got))
    print(f"ok: {len(results)} cases for FUN_005672d0 as FUN_00567c70 calls it")
    if options.mutation_check:
        for bent in MUTATIONS:
            caught = sum(model(case, bent) != got for case, got in results)
            if not caught:
                raise SystemExit(f"mutation not caught: {bent}")
            print(f"caught {bent}: {caught} cases")
    if options.out:
        lines = ["// SPDX-License-Identifier: GPL-3.0-or-later",
                 "// Generated by tools/emu/trade_takeable.py from stock game.exe 1.14d:",
                 "// the first and the second player's items (each its page, then y or n: may be taken), the answer,",
                 "// the questions (each the giver, then the item's place in the list)."]
        for (first, second), (passes, questions) in results[:120]:
            asked = "".join(f"{giver}{place}" for giver, place in questions)
            lines.append(f'{{ {{ {side(first)}, {side(second)} }}, {passes}, "{asked}" }},')
        options.out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
