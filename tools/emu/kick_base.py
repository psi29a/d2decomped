# SPDX-License-Identifier: GPL-3.0-or-later
"""A kick skill's own damage (Skills.txt Kick, row +5 bit 1): game.exe's FUN_00647bc0 (min) and FUN_00647d00 (max,
through FUN_00644c20) against the formula, on a made-up skill row.

Usage: uv run --no-sync python kick_base.py check   (exits 1 on a difference)
       uv run --no-sync python kick_base.py inc     (rows {type, str, dex, level, min, max} for a test)
"""
# gaps-runs: FUN_00647bc0 FUN_00647d00 FUN_00644c20
import random
import sys

import emu

MIN, MAX, STAT, TABLES = 0x647bc0, 0x647d00, 0x625480, 0x744304
ROW = 0x23c


def cut(value, by):
    """C's signed division."""
    return abs(value) // by * (1 if value >= 0 else -1)


def model(unit_type, strength, dexterity, level):
    base = max(strength + dexterity - 20 if unit_type == 0 else level * 3, 1)
    return cut(base, 4) << 8, cut(base, 3) << 8


def cases(count=400):
    rng = random.Random(0x647bc0)
    yield from ((0, 10, 10, 1), (0, 10, 11, 1), (0, 12, 12, 1), (0, 20, 20, 1), (0, 156, 201, 80), (1, 0, 0, 1), (1, 0, 0, 85))
    for _ in range(count):
        yield rng.choice((0, 0, 1)), rng.randrange(1, 600), rng.randrange(1, 600), rng.randrange(1, 100)


def main(mode):
    machine = emu.Emu()
    tables, rows, unit = machine.alloc(0x1000), machine.alloc(ROW * 2), machine.alloc(0x200)
    machine.w32(TABLES, tables)
    machine.w32(tables + 0xb98, rows)
    machine.w32(tables + 0xba0, 2)
    machine.mu.mem_write(rows + ROW + 5, b"\x02")
    stats = {}
    machine.hook(STAT, lambda *_: stats[machine.arg(1)], 3)
    wrong = done = 0
    for unit_type, strength, dexterity, level in cases():
        machine.w32(unit, unit_type)
        stats.update({0: strength, 2: dexterity, 0xc: level})
        got = tuple(machine.call(entry, unit, 1, 5, 0) for entry in (MIN, MAX))
        want = model(unit_type, strength, dexterity, level)
        done += 1
        if mode == "inc":
            print(f"{{ {unit_type}, {strength}, {dexterity}, {level}, {got[0]}, {got[1]} }},")
        elif got != want:
            wrong += 1
            print("differs", unit_type, strength, dexterity, level, "game.exe", got, "model", want)
    if mode != "inc":
        print(f"{done} cases, {wrong} differ")
    return wrong != 0


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("check", "inc"):
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1]))
