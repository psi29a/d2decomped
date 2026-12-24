# SPDX-License-Identifier: GPL-3.0-or-later
"""Where Tyrael's portal comes out in Lut Gholein (game.exe 1.14d): spawn type 12, which no list ever has.

    uv run python tyrael_portal_spot.py check

# gaps-runs: FUN_0066ac40 FUN_0059dfd0 FUN_00545830

FUN_0059dfd0 asks FUN_0061b060 for level 40's spawn type 12 while quest 13's data +0x3c is 1. The town's DS1 has a style-34
tile for it, but the list's maker takes styles 30..33 only (0x667d0c cmp edi, 3; ja), so FUN_0066ac40 counts none,
steps no seed and answers the list's first tile. Run for real over the lists LutW.ds1 and LutN.ds1 give; the tile
lookup, the searches and the room loader are answered here.
"""
import argparse

import emu

# {x, y, type} in the maker's order: wall layer, then y, then x.
LISTS = {"LutW": ((33, 9, 10), (35, 10, 11), (41, 11, 5), (30, 40, 0)),
         "LutN": ((33, 9, 10), (35, 10, 11), (41, 11, 5), (32, 13, 11), (30, 40, 0))}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("mode", choices=("check",))
    parser.add_argument("--exe")
    e = emu.Emu(parser.parse_args().exe)
    e.hook(0x642C30, lambda _: 0, 3)
    level, x, y = e.alloc(0x400), e.alloc(4), e.alloc(4)
    pick = lambda kind: (e.call(0x66AC40, kind, x, y, ecx=level), (e.r32(x), e.r32(y)))[1]
    for name, tiles in LISTS.items():
        e.w32(level + 0x1D8, len(tiles))
        for index, tile in enumerate(tiles):
            for word, value in enumerate(tile): e.w32(level + 0x2C + index * 12 + word * 4, value)
        for kind in (12, 11):
            e.w32(level + 0x1C4, 1234); e.w32(level + 0x1C8, 666)
            spots = {pick(kind) for _ in range(64)}
            stepped = e.r32(level + 0x1C4) != 1234
            print(f"{name} type {kind}: tiles {sorted(spots)}, the level's seed {'stepped' if stepped else 'left alone'}")
            if kind == 12 and (spots != {(33, 9)} or stepped): raise SystemExit("not the first tile")
    # FUN_00545830 -> FUN_0059dfd0: only from level 73 with the flag.
    record, data, spot, room, found = e.alloc(0x100), e.alloc(0x100), e.alloc(8), e.alloc(4), e.alloc(0x100)
    e.w32(record + 0x18, data)
    e.hook(0x543640, lambda _: record, 0)
    e.hook(0x61B060, lambda _: (e.w32(e.arg(3), 168), e.w32(e.arg(4), 48), found)[2], 6)
    e.hook(0x52D0F0, lambda _: 0, 0)
    e.hook(0x64E7E0, lambda _: found, 5)
    game = e.alloc(0x200)
    for origin, flag in ((73, 1), (73, 0), (72, 1)):
        e.w32(spot, 178); e.w32(spot + 4, 53)
        e.mu.mem_write(data + 0x3C, bytes([flag]))
        answer = e.call(0x545830, origin, room, ecx=game, edx=spot)
        print(f"from level {origin}, flag {flag}: {'taken' if answer else 'not taken'}, spot ({e.r32(spot)}, {e.r32(spot + 4)})")
        if (e.r32(spot) == 168) != (origin == 73 and flag == 1): raise SystemExit("the gate is wrong")


if __name__ == "__main__":
    main()
