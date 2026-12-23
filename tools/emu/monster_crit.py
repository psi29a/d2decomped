# SPDX-License-Identifier: GPL-3.0-or-later
"""A monster's critical hit (FUN_005a5560) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python monster_crit.py [cases [seed]]
    .venv/bin/python monster_crit.py inc --out ../../tests/monster_crit_cases.inc

# gaps-runs: 005a5560 00554650

Runs the real function over a planted MonStats table (Crit at row +0xa6), an
attacker of type 1 (or a player, or none) with a random seed at +0x20 and a
record of random fields. Checks that a hit doubles exactly +8, +0x10, +0x1c,
+0x20, +0x24 and +0x28 and puts 0x10 in the hit class (+0x60) when its high
nibble is clear, that a miss changes nothing, and that only a monster with a
Crit takes a step of its seed. FUN_00621e40 (stat list flag 0x36, a class
already there) is hooked. The .inc: Crit, the seed before and after, hit.
"""
import argparse
import random
import struct

import emu

CRIT, TABLES = 0x5A5560, 0x744304
DAMAGE = (0x8, 0x10, 0x1C, 0x20, 0x24, 0x28)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", nargs="?", choices=("print", "inc"), default="print")
    parser.add_argument("cases", nargs="?", type=int, default=60)
    parser.add_argument("seed", nargs="?", type=int, default=1223)
    parser.add_argument("--out")
    options = parser.parse_args()
    machine, rng = emu.Emu(), random.Random(options.seed)
    tables, rows, attacker, struck, record = (machine.alloc(size) for size in (0xC00, 0x1A8 * 4, 0x100, 0x100, 0x70))
    flagged = []
    machine.hook(0x621E40, lambda e: flagged.append(e.arg(0)) or 0, 3)
    machine.w32(TABLES, tables)
    machine.w32(tables + 0xA78, rows)
    machine.w32(tables + 0xA80, 4)
    lines = "// Stock game.exe 1.14d, FUN_005a5560; tools/emu/monster_crit.py inc.\n// MonStats Crit, the attacker's seed (low, high) before and after, a critical hit\n"
    for index in range(options.cases):
        crit, unit_type = rng.choice((0, 5, 50, 95, 100, 255)), 1 if index % 8 else rng.choice((0, 3))
        low, high = rng.getrandbits(32), rng.choice((666, rng.getrandbits(31)))
        fields = [rng.randint(-5000, 1 << 20) for _ in range(28)]
        fields[0x18] = rng.choice((0, 3, 0x40, 0x21))
        machine.mu.mem_write(rows + 0x1A8 * 2 + 0xA6, bytes((crit,)))
        for offset, value in ((0, unit_type), (4, 2), (0x20, low), (0x24, high)):
            machine.w32(attacker + offset, value)
        machine.mu.mem_write(record, struct.pack("<28i", *fields))
        flagged.clear()
        machine.call(CRIT, record, ecx=attacker, edx=struck)
        after = list(struct.unpack("<28i", machine.read(record, 0x70)))
        seed_after = machine.r32(attacker + 0x20), machine.r32(attacker + 0x24)
        hit = after != fields
        if hit:
            wanted = [value * 2 if 4 * at in DAMAGE else value for at, value in enumerate(fields)]
            if not fields[0x18] & 0xF0:
                wanted[0x18] |= 0x10
            assert after == wanted and flagged == ([struck] if fields[0x18] & 0xF0 else []), (fields, after)
        if unit_type != 1 or not crit:
            assert not hit and seed_after == (low, high)
            crit = 0
        lines += f"    {{ {crit}, {low:#x}, {high:#x}, {seed_after[0]:#x}, {seed_after[1]:#x}, {str(hit).lower()} }},\n"
    if options.mode == "inc":
        with open(options.out, "w", encoding="utf-8") as out:
            out.write(lines)
        print(f"{options.cases} cases -> {options.out}")
    else:
        print(lines, end="")


if __name__ == "__main__":
    main()
