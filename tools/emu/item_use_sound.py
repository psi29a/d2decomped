# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004c17f0 of game.exe 1.14d, an item's use (pick-up) sound, and d2d's item_sound(use = true).

    cd tools/emu && .venv/bin/python item_use_sound.py --exe /path/to/game.exe --mutation-check [--write]

# gaps-runs: 004c17f0

ESI the item unit; the answer is the sound id in EAX. game.exe's code runs with its four reads hooked
(the base row FUN_006335f0, quality FUN_00627e70, file index FUN_00629da0) and the unique / set tables
planted at *0x744304 (+0xc24 / +0xc28 unique rows of 0x14c bytes, +0xc18 / +0xc1c set rows of 0x1b8).
The answer is compared with a model written from the disassembly (with --mutation-check, bent ones must
be caught), and `--write` freezes it for tests/game/test_item_use_sound.cpp, which runs d2d's
item_sound on the same rows. Not covered: the parsing of the real tables into those rows, and the
callers (FUN_004c1e20, item_use_sound_forward.py).
"""
import random
import struct

import emu
import item_client_rig as rig

FUNC = 0x4C17F0
BASE_ROW, QUALITY, FILE_INDEX = 0x6335F0, 0x627E70, 0x629DA0
TABLES = 0x744304
ROWS = 3                                # rows planted in each of the unique and set tables
OUT = "item_use_sound_cases.inc"

MUTATIONS = ("base_needs_drop", "unique_needs_drop", "set_needs_drop", "unique_wins_below", "set_wins_below",
             "row_zero_skipped", "quality_swapped")


def model(base, quality, index, uniques, sets, mutation):
    """The answer of 0x4c17f0 from the rows: (drop, use) pairs; base None means no row."""
    out = 0
    if base is not None and (base[0] > 0 or mutation == "base_needs_drop"):
        out = base[1]
    table = None
    if quality == (5 if mutation == "quality_swapped" else 7):
        table = uniques
    elif quality == (7 if mutation == "quality_swapped" else 5):
        table = sets
    if table is None:
        return out
    first = 1 if mutation == "row_zero_skipped" else 0
    if first <= index < len(table):
        drop, use = table[index]
        needs = "unique_needs_drop" if quality == 7 else "set_needs_drop"
        below = "unique_wins_below" if quality == 7 else "set_wins_below"
        if drop > 0 or mutation == needs or (mutation == below and drop == 0):
            return use
    return out


def cases(count):
    """Fixed branch cases, then random rows. A sound id is 0 (none), -1 or a small positive number."""
    row = lambda drop, use: (drop, use)
    uniques = [row(11, 12), row(0, 13), row(14, 0)]
    sets = [row(21, 22), row(0, 23), row(24, 0)]
    fixed = []
    for base in (None, row(1, 2), row(0, 3), row(4, 0)):
        for quality in (2, 5, 7):
            for index in (-1, 0, 1, 2, 3, 99):
                fixed.append((base, quality, index, uniques, sets))
    rng = random.Random(0x17F0)
    pick = lambda: rng.choice((-1, 0, 0, rng.randrange(1, 30)))
    for _ in range(count):
        fixed.append((None if rng.random() < 0.1 else row(pick(), pick()), rng.choice((1, 4, 5, 6, 7, 7, 5)),
                      rng.randrange(-2, ROWS + 2), [row(pick(), pick()) for _ in range(ROWS)],
                      [row(pick(), pick()) for _ in range(ROWS)]))
    return fixed


def run_all(exe, mutation, count, write):
    """Run every case in game.exe and the model."""
    machine = emu.Emu(exe)
    current = {}
    base_row = machine.alloc(0x200)
    machine.hook(BASE_ROW, lambda e: current["base"], 1)
    machine.hook(QUALITY, lambda e: current["quality"], 1)
    machine.hook(FILE_INDEX, lambda e: current["index"] & 0xFFFFFFFF, 1)
    tables = machine.alloc(0x1000)
    unique_rows, set_rows = machine.alloc(ROWS * 0x14C), machine.alloc(ROWS * 0x1B8)
    for offset, value in ((0xC24, unique_rows), (0xC28, ROWS), (0xC18, set_rows), (0xC1C, ROWS)):
        machine.w32(tables + offset, value)
    machine.w32(TABLES, tables)
    item = machine.alloc(0x40)
    lines = []
    total = 0
    for base, quality, index, uniques, sets in cases(count):
        current.update(quality=quality, index=index, base=base_row if base else 0)
        if base:
            machine.mu.mem_write(base_row + 0x124, struct.pack("<hh", *base))
        for i in range(ROWS):
            machine.mu.mem_write(unique_rows + i * 0x14C + 0x84, struct.pack("<hh", *uniques[i]))
            machine.mu.mem_write(set_rows + i * 0x1B8 + 0x82, struct.pack("<hh", *sets[i]))
        got = machine.call(FUNC, regs={"esi": item}, limit=10000)
        want = model(base, quality, index, uniques, sets, mutation) & 0xFFFFFFFF
        if got != want:
            raise rig.CaseFailure(f"base {base} quality {quality} row {index} {uniques} {sets}: "
                                  f"game.exe {got:#x}, model {want:#x}")
        total += 1
        if write:
            signed = got - (1 << 32) if got >> 31 else got
            flat = lambda pairs: ", ".join(f"{{ {d}, {u} }}" for d, u in pairs)
            lines.append(f"{{ {int(base is not None)}, {{ {base[0] if base else 0}, {base[1] if base else 0} }}, "
                         f"{quality}, {index}, {{ {flat(uniques)} }}, {{ {flat(sets)} }}, {signed} }},")
    if write:
        keep = lines[:72] + lines[72::max(1, (len(lines) - 72) // 200)]
        (emu.ROOT / "tests" / OUT).write_text(
            "// Generated by tools/emu/item_use_sound.py --write from game.exe 1.14d's FUN_004c17f0.\n"
            "// { has base row, base {drop, use}, quality, file index, unique rows, set rows, sound id }\n"
            + "\n".join(keep) + "\n")
    return f"ok: {total} cases, FUN_004c17f0 as the model"


if __name__ == "__main__":
    rig.main(__doc__, run_all, MUTATIONS)
