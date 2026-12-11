# SPDX-License-Identifier: GPL-3.0-or-later
"""Src/SubTile.cpp's tile-grid descriptor: FUN_0060d510.

Run: cd tools/emu && .venv/bin/python subtile_grid.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060d510

`FUN_0060d510` (148 bytes, 0x60d510..0x60d5a3) builds a 0x14-byte descriptor
around a tile grid: `ECX` the source grid, `EDX` a second one or zero, the
descriptor comes back in `EAX`.

    0060d514  TEST EDX,EDX ; JE 0x60d543
    0060d526  MOV ECX,0xc00 / CALL 0x40b380     ; the copy (file 0x6e61f8, line 0x66)
    0060d532  MOV ECX,0x300 / REP MOVSD          ; 0x300 dwords = 0xc00 bytes
    0060d53b  MOV ESI,0xc00
    0060d543  LEA EDX,[EBP - 4] / CALL 0x60d430  ; else the grid comes from the caller
    0060d54b  MOV ESI,dword ptr [EBP - 4]        ; its size
    0060d559  MOV ECX,0x14 / CALL 0x40b380       ; the descriptor (line 0x6e)
    0060d565  CMP ESI,0xffff ; JG 0x60d597       ; *above* a word goes on, the rest is fatal (line 0x70)
    0060d597  MOV word ptr [EAX + 0xa],SI        ; the size, truncated to a word
    0060d59c  MOV [EAX + 0x10],EBX               ; the grid

with the five dwords of the descriptor zeroed first.

The `EDX` branch cannot survive its own check: it copies 0xc00 bytes and sets
`ESI = 0xc00`, and `CMP ESI,0xffff / JG` sends 0xc00 to the fatal-error report
(`FUN_00408a60`, line 0x70) — measured in this emulator, not read off the
listing.  The oracle therefore covers the path the game can take: `EDX` zero,
the size from `FUN_0060d430`, above 0xffff, truncated into the word at `+0xa`.
"""
import sys

import _tile_rig as rig

FUNC = 0x60D510
NAME = "subtile_grid"
SHA256 = rig.SHA256

MUTATIONS = (
    "size_from_copy",
    "desc_pointer",
    "no_zeroing",
    "size_at_0x8",
    "alloc_0x10",
    "size_untruncated",
    "pointer_zero",
    "pointer_plus_4",
)


class Model:
    """The grid `FUN_0060d430` hands over, a zeroed 0x14 descriptor around it and the size in its word."""

    def __init__(self):
        self.defect = None

    def run(self, case):
        return self.body(case)

    def body(self, case):
        blocks = list(case.answers["blocks"])
        grid = blocks.pop(0)
        calls = [("GRID", grid)]
        desc = blocks.pop(0)
        calls.append(("ALLOC", 0x10 if self.defect == "alloc_0x10" else 0x14, desc))
        size = 0xC00 if self.defect == "size_from_copy" else case.grid_size
        word = size if self.defect == "size_untruncated" else size & 0xFFFF
        if self.defect == "size_at_0x8":
            zeroed = (word, 0, 0, 0)
        else:
            zeroed = (0, 0, word << 16, 0)
        if self.defect == "no_zeroing":
            zeroed = (0xEEEEEEEE, 0xEEEEEEEE, (0xEEEE << 16) | word, 0xEEEEEEEE)
        if self.defect == "pointer_zero":
            pointer = 0
        elif self.defect == "desc_pointer":
            pointer = grid + 8
        elif self.defect == "pointer_plus_4":
            pointer = case.answers["source"] + 4
        else:
            pointer = grid
        return rig.Run(desc, (zeroed, pointer, case.buffer[:0x20]), tuple(calls))


def cases(count):
    """Sizes that get past the word check, each with its own grid contents."""
    shapes = [
        ("0x10000", 0x10000, lambda i: (i * 3 + 1) & 0xFF),
        ("0x10001", 0x10001, lambda i: 0x5A),
        ("0x1ffff", 0x1FFFF, lambda i: (i ^ 0x55) & 0xFF),
        ("0x12345", 0x12345, lambda i: i & 0xFF),
    ]
    out = []
    for index in range(max(count, len(shapes) * 2)):
        label, size, fill = shapes[index % len(shapes)]
        buffer = bytes(fill(i) for i in range(0xC00))
        out.append(rig.Case(label=label, buffer=buffer, grid_size=size, answers={"BLOCKS": 2}))
    return out


def setup(world, case):
    """The grid and the descriptor live in the first two blocks the allocator hands out."""
    e = world.e
    grid, desc = world.blocks[0], world.blocks[1]
    e.mu.mem_write(grid, case.buffer)
    e.mu.mem_write(desc, b"\xee" * rig.DESCRIPTOR)
    case.answers.update({"source": grid, "blocks": [grid, desc]})
    return (grid, desc)


def real_run(world, func, case, context):
    """Run game.exe's body on the grid path and collect the descriptor it built."""
    grid, desc = context
    e = world.e
    result = e.call(func, ecx=grid)
    zeroed = tuple(e.r32(result + off) for off in (0, 4, 8, 0xC))
    pointer = e.r32(result + 0x10)
    try:
        buffer = e.read(pointer, 0x20)
    except Exception:
        buffer = b""
    return rig.Run(result & rig.MASK, (zeroed, pointer, buffer), tuple(world.calls))


if __name__ == "__main__":
    sys.exit(rig.cli(FUNC, NAME, SHA256, Model, cases, MUTATIONS, real_run, setup))
