# SPDX-License-Identifier: GPL-3.0-or-later
"""Capture player trade fit and acceptance cases from stock game.exe 1.14d."""
import argparse
import hashlib
import random
from pathlib import Path

from _inventory_world import signed
from inventory_queries import World
from trade_accept_check import Rig, SHA256, case

# gaps-runs: FUN_0063e370 FUN_0063e100 FUN_0063e1c0 FUN_0063e2e0 FUN_0063b850

DIMS = (4, 4)
EMPTY = "." * 16
FULL = "#" * 16
SHAPES = {"s": (1, 1), "w": (2, 1), "t": (1, 2), "b": (2, 2)}


def player(world, occupied, offers):
    e, arena = world.e, world.arena
    unit = arena.new(0x80)
    inv = arena.inventory()
    grid = arena.new(3 * 16)
    cells = arena.new(len(EMPTY) * 4)
    e.w32(unit + 0x60, inv)
    e.w32(inv + 8, unit)
    e.w32(inv + 0x14, grid)
    e.w32(inv + 0x18, 3)
    e.mu.mem_write(grid + 32 + 8, bytes(DIMS))
    e.w32(grid + 32 + 12, cells)
    for i, cell in enumerate(occupied):
        if cell == "#":
            e.w32(cells + 4 * i, 1)
    link = inv + 0x0C
    for shape in offers:
        item = arena.item(inv=inv)
        world.footprint[item] = SHAPES[shape]
        e.w32(link, item)
        link = arena.data(item) + 0x64
        e.w32(inv + 0x10, item)
    return unit, inv, cells


def reset(world):
    world.arena.reset()
    world.footprint.clear()
    world.log.clear()
    world.alloc_addrs = []


def trade_fit(world, packs, offers):
    reset(world)
    units = [player(world, pack, offer)[0] for pack, offer in zip(packs, offers, strict=True)]
    e = world.e
    failed = world.arena.new(4)
    e.w32(failed, 2)
    result = e.call(0x63E370, 0, *units, failed)
    return -1 if result else e.r32(failed)


def pack_moves(world, pack, offers):
    """Run the real player-owned grid search, also used to place each original offer."""
    reset(world)
    _, inv, cells = player(world, pack, "")
    e, arena = world.e, world.arena
    col, row = arena.new(4), arena.new(4)
    positions = ""
    for shape in offers:
        item = arena.item()
        width, height = world.footprint[item] = SHAPES[shape]
        if not e.call(0x63B850, inv, item, 1, col, row, 0):
            return None
        x, y = e.r32(col), e.r32(row)
        positions += format(y * DIMS[0] + x, "x")
        for r in range(y, y + height):
            for c in range(x, x + width):
                e.w32(cells + 4 * (r * DIMS[0] + c), item)
    return positions


def accept(rig, gold, level, amounts, refuse, fit, moves):
    data = case(goldA=gold[0], goldB=gold[1], capA=level[0] * 10000, capB=level[1] * 10000,
                field3=amounts[0], field4=amounts[1], fits=int(fit == -1), out=max(0, fit),
                takeA=int(refuse != 1), takeB=int(refuse != 0),
                moveAB=int(moves[1] is not None), moveBA=int(moves[0] is not None))
    log = rig.run(data)["log"]
    kinds = [entry[0] for entry in log]
    units = [data["A"], data["B"]]
    if "undo" not in kinds:
        balance = list(gold)
        for entry in log:
            if entry[0] == "stat_set":
                balance[units.index(entry[1])] += signed(entry[3])
            if entry[0] == "gold_fwd":
                balance[units.index(entry[2])] += entry[3]
        return "none", -1, balance
    if "fits" not in kinds:
        cap_lines = {0xA2D: 1, 0xA41: 0}
        for entry in log:
            if entry[0] == "client" and entry[3] in cap_lines:
                return "gold_cap", cap_lines[entry[3]], gold
        return "insufficient_gold", units.index([entry[1] for entry in log if entry[0] == "stat"][-1]), gold
    if "takeable" not in kinds:
        return "no_room", 1 - fit, gold
    if "move" not in kinds:
        return "item_refused", 1 - units.index([entry[1] for entry in log if entry[0] == "takeable"][-1]), gold
    return "move_failed", 1 - units.index([entry[1] for entry in log if entry[0] == "move"][-1]), gold


def move_failure_case(world):
    rng = random.Random(396)
    for _ in range(500):
        pack = "".join(rng.choices(".#", weights=(7, 3), k=16))
        offers = "".join(rng.choices(tuple(SHAPES), k=3))
        if trade_fit(world, (pack, EMPTY), ("", offers)) == -1 and pack_moves(world, pack, offers) is None:
            return pack, offers
    raise AssertionError("no case reached a failed player-grid placement after passing scratch fit")


def scenarios(world):
    yield "empty", (EMPTY, EMPTY), ("", ""), (0, 0), (1, 1), (0, 0), -1
    yield "both directions", (EMPTY, EMPTY), ("ts", "wb"), (600, 800), (1, 1), (100, 250), -1
    yield "first cannot pay", (EMPTY, EMPTY), ("s", ""), (9, 20), (1, 1), (10, 0), -1
    yield "second cannot pay", (EMPTY, EMPTY), ("", "b"), (20, 9), (1, 1), (0, 10), -1
    yield "exact cap and purse", (EMPTY, EMPTY), ("s", ""), (100, 19900), (1, 2), (100, 0), -1
    yield "gross exceeds second cap", (EMPTY, EMPTY), ("", ""), (100, 9950), (1, 1), (51, 51), -1
    yield "gross exceeds first cap", (EMPTY, EMPTY), ("", ""), (9950, 100), (1, 1), (51, 51), -1
    yield "gross fails after first passes", (EMPTY, EMPTY), ("", ""), (9950, 100), (1, 1), (50, 51), -1
    yield "second offer reaches first cap", (EMPTY, EMPTY), ("", ""), (9900, 100), (1, 1), (0, 100), -1
    yield "second pack full", (EMPTY, FULL), ("s", ""), (100, 100), (1, 1), (10, 20), -1
    yield "first pack full", (FULL, EMPTY), ("", "s"), (100, 100), (1, 1), (10, 20), -1
    yield "fragmented", (".#.#" * 4, EMPTY), ("", "b"), (100, 100), (1, 1), (10, 20), -1
    yield "reserves each footprint", (".###############", EMPTY), ("", "ss"), (100, 100), (1, 1), (0, 0), -1
    yield "own offer frees pack space", (".###############", ".###############"), ("s", "s"), (0, 0), (1, 1), (0, 0), -1
    yield "first pickup refused", (EMPTY, EMPTY), ("s", "s"), (100, 100), (1, 1), (10, 20), 0
    yield "second pickup refused", (EMPTY, EMPTY), ("s", "s"), (100, 100), (1, 1), (10, 20), 1
    pack, incoming = move_failure_case(world)
    yield "first move fails", (EMPTY, pack), (incoming, ""), (100, 100), (1, 1), (10, 20), -1
    yield "second move fails after first succeeds", (pack, EMPTY), ("s", incoming), (100, 100), (1, 1), (10, 20), -1


def pair(values):
    return "{" + ", ".join(f'"{v}"' if isinstance(v, str) else str(v) for v in values) + "}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--out", type=Path, help="write the C++ fixture")
    options = parser.parse_args()
    if hashlib.sha256(options.exe.read_bytes()).hexdigest() != SHA256:
        parser.error("expected stock game.exe 1.14d")
    world = World(real=(0x63B850,), exe=options.exe)
    world.player_dims = DIMS
    world.e.stub(1, {0x621050: 3})
    world.e.stub(2, {0x628250: 1})
    rig = Rig(options.exe)
    lines = ["// SPDX-License-Identifier: GPL-3.0-or-later",
             "// Generated by tools/emu/trade_rules.py from stock game.exe 1.14d."]
    for name, packs, offers, gold, level, amounts, refuse in scenarios(world):
        fit = trade_fit(world, packs, offers)
        original = [pack_moves(world, pack, offered) for pack, offered in zip(packs, offers, strict=True)]
        if any(positions is None for positions in original):
            raise AssertionError(f"{name}: impossible original offer")
        moved = [pack_moves(world, pack, offered) for pack, offered in zip(packs, reversed(offers), strict=True)]
        failure, side, balance = accept(rig, gold, level, amounts, refuse, fit, moved)
        if failure != "none":
            moved = ["", ""]
        fields = [f'"{name}"', pair(packs), pair(offers), pair(original), pair(gold), pair(level), pair(amounts),
                  str(refuse), f"TradeFailure::{failure}", str(side), pair(balance), pair(moved)]
        lines.append("{ " + ", ".join(fields) + " },")
    if options.out:
        options.out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"ok: {len(lines) - 2} stock trade rules cases")


if __name__ == "__main__":
    main()
