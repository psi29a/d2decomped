# SPDX-License-Identifier: GPL-3.0-or-later
"""A door's swing on the client (FUN_004bcde0, FUN_004bcb20, FUN_004bca90) in stock game.exe 1.14d.

    cd tools/emu && uv run --no-sync python door_swing.py check       # each door's modes and frames, against the model
    cd tools/emu && uv run --no-sync python door_swing.py inc         # C++ rows for tests/test_door_swing.cpp

# gaps-runs: FUN_004bcde0 FUN_004bcb20 FUN_004bca90

A made-up object unit and Objects.txt row. FUN_004bcde0 tells it the server's new mode; FUN_004bcb20 is then called once a
frame while it is in mode 1 or 3. Hooked: the graphics load, the room, the footprint stamps, the position and the row lookup.
"""
import struct
import sys

import emu

TOLD, STEP, MODE_RATE = 0x4BCDE0, 0x4BCB20, 0x624690
CASES = [(opening, shutting, start, was, to) for opening, shutting, start in ((4, 4, 3), (3, 3, 3), (8, 1, 8), (1, 1, 0), (14, 1, 0), (5, 6, 2)) for was, to in ((0, 2), (2, 0))]


def machine():
    exe = emu.Emu()
    for address, answer, pops in ((0x470610, 0, 0), (0x620BB0, 0, 1), (0x620A70, 0, 4), (0x623830, 0, 1), (0x45ADF0, 0, 0), (0x45AE20, 0, 0)):
        exe.hook(address, lambda _, answer=answer: answer, pops)
    return exe


def swing(exe, opening, shutting, start, was, to):
    """(mode, frame) after the message and after each frame, to the first settled one."""
    unit, data, row = exe.alloc(0x200), exe.alloc(0x40), exe.alloc(0x200)
    exe.hook(0x640E90, lambda _: row, 1)
    exe.w32(unit, 2)
    exe.w32(unit + 0x14, data)
    exe.w32(data, row)
    for mode in range(8):
        exe.w32(row + 0xD8 + 4 * mode, {1: opening, 3: shutting}.get(mode, 1) << 8)
        exe.mu.mem_write(row + 0x129 + mode, bytes([start if mode == 3 else 0]))
        exe.mu.mem_write(row + 0xF8 + 2 * mode, struct.pack("<H", 256))
    exe.mu.mem_write(row + 0x175, b"\1")                          # Sync: no roll of the rate
    exe.mu.mem_write(row + 0x13A, b"\1")
    exe.w32(unit + 0x10, was)
    exe.call(TOLD, 0, regs={"esi": unit, "edi": to})
    seen = [(exe.r32(unit + 0x10), exe.r32(unit + 0x44) >> 8)]
    while seen[-1][0] in (1, 3):
        exe.call(STEP, regs={"eax": unit})
        seen.append((exe.r32(unit + 0x10), exe.r32(unit + 0x44) >> 8))
    return seen


def model(opening, shutting, start, was, to):
    if to == 2 and was == 0 and opening != 1:
        return [(1, frame) for frame in range(opening)] + [(2, 0)]
    if to == 0 and was == 2 and shutting != 1:
        return [(3, start - step) for step in range(start + 1)] + [(0, 0)]
    return [(to, 0)]


def main():
    if sys.argv[1:] not in (["check"], ["inc"]):
        raise SystemExit(__doc__)
    exe = machine()
    shown = [swing(exe, *case) for case in CASES]
    for case, seen in zip(CASES, shown):
        assert seen == model(*case), (case, seen, model(*case))
    if sys.argv[1] == "check":
        print(f"door_swing: {len(CASES)} doors: 0 differ")
        return
    print("// tools/emu/door_swing.py inc: { FrameCnt1, FrameCnt3, Start3, was, told, client frame, mode, frame (0 when settled) },")
    for case, seen in zip(CASES, shown):
        for step, (mode, frame) in enumerate(seen):
            print(f"{{ {', '.join(map(str, case))}, {step}, {mode}, {frame} }},")


if __name__ == "__main__":
    main()
