# SPDX-License-Identifier: GPL-3.0-or-later
"""A quest record's player-id list, as the oracle: FUN_00545200 (add),
FUN_00545240 (remove), FUN_00545290 (contains) and FUN_00545300 (clear).

    uv run python quest_players.py > cases.tmp && mv cases.tmp ../../tests/quest_players_cases.inc

The list is 32 u32 ids then a u16 count at +0x80 (act1-end.md); each
function takes it in ECX and the id in EDX, plain `ret`. Add stops once the
count is 0x20 (`cmp si, 0x20` at 0x545208) and skips an id already there;
remove copies the last id into the hole (0x54526f) and answers 1, or 0 when
the id isn't there. One stream of operations from a fixed seed runs on one
list in game.exe: ids mostly 1..48, so the list fills to 32 often, some
random 32-bit words, an occasional clear. Prints one
`{op, id, answer, count, hash}` line per operation, the hash FNV-1a over the
listed ids in order, the file d2d's test reads.
"""
import random
import struct

import emu

ADD, REMOVE, HAS, CLEAR = 0, 1, 2, 3
FUNCTIONS = {ADD: 0x545200, REMOVE: 0x545240, HAS: 0x545290, CLEAR: 0x545300}
LIST_SIZE = 0x84
CASES = 3000


def fnv(ids):
    """FNV-1a 32 over each id's four little-endian bytes."""
    value = 0x811C9DC5
    for byte in b"".join(struct.pack("<I", item) for item in ids):
        value = ((value ^ byte) * 0x01000193) & 0xFFFFFFFF
    return value


def main():
    e = emu.Emu()
    assert e.read(0x545208, 4) == bytes((0x66, 0x83, 0xFE, 0x20)), "no cmp si, 0x20"
    listing = e.alloc(LIST_SIZE)
    rng = random.Random(0x545200)
    print("// tools/emu/quest_players.py: {op (0 add, 1 remove, 2 has, 3 clear), id, answer, count, FNV-1a of the ids}")
    for _ in range(CASES):
        roll = rng.random()
        op = ADD if roll < 0.5 else REMOVE if roll < 0.8 else HAS if roll < 0.98 else CLEAR
        player = rng.randrange(1, 49) if rng.random() < 0.9 else rng.getrandbits(32)
        answer = e.call(FUNCTIONS[op], ecx=listing, edx=player)
        if op in (ADD, CLEAR):
            answer = 0
        count = e.r16(listing + 0x80)
        if count > 32:
            raise SystemExit(f"quest_players: count {count}")
        ids = [e.r32(listing + 4 * index) for index in range(count)]
        print(f"{{{op}, {player:#x}u, {answer & 0xFF}, {count}, {fnv(ids):#010x}u}},")


if __name__ == "__main__":
    main()
