# SPDX-License-Identifier: GPL-3.0-or-later
"""Run game.exe 1.14d's river rows (FUN_006663c0) on act 1's real river and town presets.

    uv run python drlg_river.py [--inc ../../tests/drlg_river_cases.inc]

A client's room coming up for the first time in a preset of LvlPrest Def 1, 3,
26, 27, 28 or 300 (FUN_00667890, room flag 0x40000: the client's DRLG) runs
FUN_006663c0 on the preset's record (ECX; +0 Def, +8 its LvlPrest row, +0xc its
DS1, +0x10 / +0x14 its x / y in tiles, +0x18 / +0x1c its width / height, +0x38
its unit list). That scans the first row of the DS1's first floor layer for
main index 2 / sub-index 0x18 (Def 27: once, one column left of the preset) and
for each one runs FUN_006661a0 (object 0x41 every 8 tiles down the next column)
and FUN_00666220 (objects 0x28, 0x29, 0x29, 0x29, 0x2a across five subtiles on
every row, three rows skipped after a floor cell of main index 4 with
sub-index 0, 4, 8, 0x10, 0x1d or 0x27).

Everything runs for real except the unit allocator FUN_0066bf30, which logs
(type, id, mode, x, y) and hands out a zeroed block; the list FUN_006663c0
leaves at +0x38 is read back and must be the log, newest first, each block's
+0x1c with bit 0 set. The DS1 header is parsed here only as far as the first
floor stream (docs/research/re/drlg.md "The DS1 file layout"); game.exe reads
that stream in place, so its words are the file's.

--inc writes game.exe's units for tests/test_drlg_river.cpp, per file and origin.
"""
# gaps-runs: FUN_006663c0 FUN_006661a0 FUN_00666220 FUN_00643560 FUN_0067cd30 FUN_0067c570 FUN_0067cdc0
import argparse
import struct
from pathlib import Path

import emu

UNIT_NEW = 0x66BF30
RIVER_ROWS = 0x6663C0
PRESETS = {   # LvlPrest Def: its files (File1..6 that name a DS1)
    1: ("Act1/Town/TownN1.ds1", "Act1/Town/TownE1.ds1", "Act1/Town/TownS1.ds1", "Act1/Town/TownW1.ds1"),
    3: ("Act1/Town/TownSTrans.ds1", "Act1/Town/TownSTrans2.ds1"),
    26: ("Act1/Outdoors/URiverC.ds1", "Act1/Outdoors/URiverN.ds1", "Act1/Outdoors/URiverS.ds1", "Act1/Outdoors/URiver.ds1"),
    27: ("Act1/Outdoors/LRiverC.ds1", "Act1/Outdoors/LRiverN.ds1", "Act1/Outdoors/LRiverS.ds1", "Act1/Outdoors/LRiver.ds1"),
    28: ("Act1/Outdoors/BridgeU.ds1", "Act1/Outdoors/BridgeL.ds1", "Act1/Outdoors/BridgeS.ds1"),
    300: ("Act1/Tristram/Tri_Town4.ds1",),
}
ORIGINS = ((37, 12),)


def require(condition, message):
    """Stop when game.exe's run disagrees with what this script reads back."""
    if not condition:
        raise RuntimeError(message)


def first_floor(data):
    """(width - 1, height - 1, the first floor layer's words) of a DS1 of version 4 or more."""
    require(len(data) >= 12, f"{len(data)} bytes: no DS1 header")
    version, width, height = struct.unpack_from("<iii", data, 0)
    require(version >= 4, f"version {version}: no layer counts")
    at = 12
    if version >= 8:
        at += 4                                     # act
    if version >= 10:
        at += 4                                     # substitution type
    if version >= 3:
        (names,) = struct.unpack_from("<i", data, at)
        at += 4
        for _ in range(names):
            at = data.index(b"\0", at) + 1
    if 9 <= version <= 13:
        at += 8
    (walls,) = struct.unpack_from("<i", data, at)
    at += 4
    if version >= 16:
        at += 4                                     # floor count
    cells = (width + 1) * (height + 1)
    at += walls * 2 * 4 * cells                     # each wall: its words, then its orientations
    require(at + 4 * cells <= len(data), f"{len(data)} bytes: the first floor runs past the end")
    return width, height, list(struct.unpack_from(f"<{cells}I", data, at))


def run(machine, ds1, definition, origin_x, origin_y):
    """FUN_006663c0 on one preset record: the units FUN_0066bf30 was asked for, in order."""
    width, height, floor = ds1
    floor_at = machine.alloc(4 * len(floor))
    machine.mu.mem_write(floor_at, struct.pack(f"<{len(floor)}I", *floor))
    record = machine.alloc(0x5C)
    machine.w32(record + 0xC, width)
    machine.w32(record + 0x10, height)
    machine.w32(record + 0x3C, floor_at)
    row = machine.alloc(0x100)
    machine.w32(row, definition)
    preset = machine.alloc(0x40)
    for offset, value in ((0, definition), (8, row), (0xC, record), (0x10, origin_x), (0x14, origin_y),
                          (0x18, width), (0x1C, height), (0x38, 0)):
        machine.w32(preset + offset, value)
    made = []

    def unit_new(e):
        """FUN_0066bf30 (ECX 0, EDX pool; type, id, mode, x, y): log it, hand out a zeroed block."""
        block = e.alloc(0x40)
        made.append((block, tuple(e.arg(i) for i in range(5))))
        return block
    machine.hook(UNIT_NEW, unit_new, 5)
    machine.call(RIVER_ROWS, ecx=preset, regs={"eax": 0x5000})
    listed, node = [], machine.r32(preset + 0x38)
    while node:
        listed.append(node)
        require(machine.r32(node + 0x1C) & 1, f"unit {node:x} without bit 0 at +0x1c")
        node = machine.r32(node + 0xC)
    require(listed == [block for block, _ in reversed(made)], "the +0x38 list isn't the allocations, newest first")
    return [fields for _, fields in made]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe")
    parser.add_argument("--inc")
    args = parser.parse_args()
    machine = emu.Emu(args.exe)
    cache = emu.mpq_cache()
    lines = []
    total = 0
    for definition, files in PRESETS.items():
        for name in files:
            ds1 = first_floor(cache.read("data\\global\\tiles\\" + name.replace("/", "\\")))
            for origin_x, origin_y in ORIGINS:
                units = run(machine, ds1, definition, origin_x, origin_y)
                total += len(units)
                print(f"{name} Def {definition} at ({origin_x}, {origin_y}): {len(units)} units")
                body = ", ".join(f"{{ {t}, 0x{i:x}, {m}, {x}, {y} }}" for t, i, m, x, y in units)
                lines.append(f'    {{ {definition}, "{name}", {origin_x}, {origin_y}, {{ {body} }} }},')
    print(f"{total} units, every list as game.exe linked it")
    if args.inc:
        Path(args.inc).write_text(
            "// Stock game.exe 1.14d, FUN_006663c0; generated by tools/emu/drlg_river.py --inc.\n"
            "// Def, DS1, the preset's x and y (tiles), then each unit FUN_0066bf30 made, in order:\n"
            "// {type, id, mode, x, y} (subtiles).\n"
            "const RiverCase kRiverCases[]{\n" + "\n".join(lines) + "\n};\n", encoding="utf-8")


if __name__ == "__main__":
    main()
