# SPDX-License-Identifier: GPL-3.0-or-later
"""The hands' ammunition alerts, as the oracle: FUN_00497e00 and FUN_00497c50.

    uv run python ammo_alerts.py gen 2000 1 > cases.tsv
    uv run python ammo_alerts.py game cases.tsv > g.txt   # each case line + game.exe's draws
    uv run python ammo_alerts.py inc cases.tsv > ../../tests/ammo_alerts_cases.inc

FUN_00497e00 (the in-game draw, from FUN_00456ee0) draws Panel\\Invwarn's
frame 2 when a hand's item shoots and the other hand's isn't of that type,
then each hand's low stack by the table at 0x722380.

A case line is `width automap hostile`, the two hands (slots 4, 5), each
`item shoots fits warning quality quantity code`, the stacks' count and each
stack's `page quantity code`. `game` hooks the player (0x463dd0, +0x60 the
inventory), the held item (0x63bde0), Shoots (0x62e6f0), the type test
(0x629bb0), stat 0x46 (0x625480), the automap's UI flag (0x4538d0, ECX 10),
the roster's hostility (0x47a560) and the cel draw (0x4f6480). The rest runs
for real on items and an Items table in memory: the class id, the Items row,
qntwarning, the quality, the page and the inventory's walk (0x451f60,
0x6335f0, 0x629800, 0x62a0f0, 0x628250, 0x63b2c0, 0x63dfd0, 0x63dfa0) and
both functions. The walk holds the hands' items too, on page 0xff.
"""
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX

import emu

SCREEN_WIDTH = 0x71146C
WARN_CEL = 0x7BEF24
CEL_MARK = 0x5EED0CE1
ITEMS_COUNT, ITEMS_ROWS = 0x96CA58, 0x96CA5C
ROW_SIZE, ROW_CODE, ROW_WARNING = 0x1A8, 0x80, 0x136
CLASSES = 40
SHOOTS = 0x5300                       # + the hand's index: the type it shoots
MAX_STACKS = 12


def gen_quantity(rng):
    if rng.random() < 0.03:
        return rng.choice((-1, 1 - (1 << 31), (1 << 31) - 1))
    return rng.choice((0, 1, 2, 3, 4, 5, 6, 9, 10, 11, 15, 16, 24, 25, 26, 49, 50, 51, rng.randint(0, 60), rng.randint(0, 511)))


def gen(count, seed):
    rng = random.Random(seed)
    for _ in range(count):
        case = [rng.choice((640, 800, 800, rng.randint(200, 4000))), int(rng.random() < 0.3), int(rng.random() < 0.3)]
        for _ in range(2):
            if rng.random() < 0.2:
                case += [0] * 7
                continue
            # a warning of 6 and up names no row of the table
            case += [1, int(rng.random() < 0.4), int(rng.random() < 0.5), rng.choice((0, 1, 2, 3, 4, 5, 1, 2, 4, 6, 200, 255)),
                     rng.choice((1, 2, 2, 2, 3, 4, 5, 6, 7, 8, 9, 10)), gen_quantity(rng), rng.randint(1, 4)]
        stacks = rng.choice((0, 0, 1, 2, 3, rng.randint(0, MAX_STACKS)))
        case.append(stacks)
        for _ in range(stacks):
            case += [rng.choice((0, 0, 0, 3, 4, 0xFF)), rng.choice((gen_quantity(rng), rng.randint(0, 20))), rng.randint(1, 4)]
        print(*case)


def parse(line):
    values = list(map(int, line.split("|")[0].split()))
    hands = [values[3:10], values[10:17]]
    stacks = [values[18 + 3 * index:21 + 3 * index] for index in range(values[17])]
    return values, hands, stacks


def run_game(path):
    e = emu.Emu()
    player, inventory = e.alloc(0x100), e.alloc(0x40)
    e.w32(player + 0x60, inventory)
    e.w32(inventory, 0x1020304)
    rows = e.alloc(ROW_SIZE * CLASSES)
    e.w32(ITEMS_COUNT, CLASSES)
    e.w32(ITEMS_ROWS, rows)
    units = [e.alloc(0x100) for _ in range(2 + MAX_STACKS)]
    datas = [e.alloc(0x100) for _ in units]
    now, draws = {}, []

    def held(e):
        assert e.arg(0) == inventory and e.arg(1) in (4, 5)
        index = e.arg(1) - 4
        return units[index] if now["hands"][index][0] else 0

    def shoots(e):
        index = units.index(e.arg(0))
        return SHOOTS + index if now["hands"][index][1] else 0

    def of_type(e):
        owner = e.arg(1) - SHOOTS
        assert owner in (0, 1) and e.arg(0) == units[1 - owner]
        return now["hands"][owner][2]

    def stat(e):
        assert e.arg(1) == 0x46 and e.arg(2) == 0
        return now["quantity"][e.arg(0)] & 0xFFFFFFFF

    def ui_flag(e):
        assert e.mu.reg_read(UC_X86_REG_ECX) == 10
        return now["automap"]

    def draw(e):
        assert e.r32(e.arg(0) + 0x34) == CEL_MARK and (e.arg(3), e.arg(4), e.arg(5)) == (0xFFFFFFFF, 5, 0)
        draws.append((e.r32(e.arg(0)), e.arg(1), e.arg(2)))
        return 1

    def put(index, code, warning, quality, page, quantity, next_unit):
        # a class of its own, so two rows of one code are met
        row = rows + ROW_SIZE * index
        e.w32(row + ROW_CODE, code)
        e.mu.mem_write(row + ROW_WARNING, bytes([warning]))
        e.w32(units[index], 4)
        e.w32(units[index] + 4, index)
        e.w32(units[index] + 0x14, datas[index])
        e.w32(datas[index], quality)
        e.mu.mem_write(datas[index] + 0x45, bytes([page]))
        e.w32(datas[index] + 0x64, next_unit)
        now["quantity"][units[index]] = quantity

    e.hook(0x463DD0, lambda e: player, 0)
    e.hook(0x63BDE0, held, 2)
    e.hook(0x62E6F0, shoots, 1)
    e.hook(0x629BB0, of_type, 2)
    e.hook(0x625480, stat, 3)
    e.hook(0x4538D0, ui_flag, 0)
    e.hook(0x47A560, lambda e: now["hostile"], 0)
    e.hook(0x4F6480, draw, 6)
    e.w32(WARN_CEL, CEL_MARK)
    with open(path) as lines:
        for line in lines:
            values, hands, stacks = parse(line)
            now.update(hands=hands, automap=values[1], hostile=values[2], quantity={})
            e.w32(SCREEN_WIDTH, values[0])
            walk = [(index, hand[6], hand[3], hand[4], 0xFF, hand[5]) for index, hand in enumerate(hands) if hand[0]]
            walk += [(2 + index, code, 0, 2, page, quantity) for index, (page, quantity, code) in enumerate(stacks)]
            for place, entry in enumerate(walk):
                put(*entry, units[walk[place + 1][0]] if place + 1 < len(walk) else 0)
            e.w32(inventory + 0xC, units[walk[0][0]] if walk else 0)
            draws.clear()
            e.call(0x497E00)
            yield values, hands, stacks, [(frame, x - (1 << 32) if x >> 31 else x, y) for frame, x, y in draws]


def game(path):
    for values, _, _, draws in run_game(path):
        print(*values, "|", len(draws), *[value for one in draws for value in one])


def inc(path):
    def braced(entries):
        return ", ".join("{ " + ", ".join(map(str, entry)) + " }" for entry in entries)

    print("// Stock game.exe 1.14d, FUN_00497e00 / FUN_00497c50; generated by tools/emu/ammo_alerts.py (gen 2000 1, then inc).")
    print("// width, automap, hostile, {2 hands: item, shoots, fits, warning, quality, quantity, code},")
    print("// stacks, {page, quantity, code}..., draws, {frame, x, y}...")
    for values, hands, stacks, draws in run_game(path):
        print("    { %d, %d, %d, { { %s } }, %d, { { %s } }, %d, { { %s } } }," % (
            *values[:3], braced(hands), len(stacks), braced(stacks) or "{ 0, 0, 0 }", len(draws), braced(draws) or "{ 0, 0, 0 }"))


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "gen":
        gen(int(sys.argv[2]), int(sys.argv[3]))
    elif len(sys.argv) == 3 and sys.argv[1] in ("game", "inc"):
        (game if sys.argv[1] == "game" else inc)(sys.argv[2])
    else:
        sys.exit(__doc__)
