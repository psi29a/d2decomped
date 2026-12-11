# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared harness for the DC6 row and subtile codec of `SRC/CelCmp.cpp`.

The codec's records are 0x14-byte descriptors: a word at `+0x8` (bit 0 the data
is ours, bit 2 three bytes a pixel, bit 3 the grid form), the word size at
`+0xa` and the data pointer at `+0x10`.  A subtile is 0x200 bytes, sixteen rows
of 0x20; its isometric window is the one `_tile_rig` describes.

Scripted here: `SMemAlloc` 0x40b380 (size in ECX, file in EDX, line and a zero
on the stack) and `SMemFree` 0x40b3c0 (pointer in ECX, the same two words).
`memset` 0x681ef0, `memcpy` 0x6829c0, the run scanners 0x60d280 / 0x60d310 /
0x60d3a0 and the three helpers of `Src/SubTile.cpp` (`0x60d7e0`, `0x60d840`,
`0x60d9c0`) run for real, as game.exe's own code.

The pixel callback both decoders take is a stub written into the emulator's
heap: it adds its three byte arguments and forces the low bit, so a case can
tell which byte went where and the call never answers 0 (the decoders assert
on that).
"""
import struct

import _tile_rig as tile

SHA256 = tile.SHA256
MASK = 0xFFFFFFFF

ALLOC = 0x40B380
FREE = 0x40B3C0

DESCRIPTOR = 0x14

# movzx eax, byte [esp+4]; imul eax,eax,3; add eax,[esp+8]; add eax,[esp+12]; or eax,1; ret 0xc
CALLBACK = bytes.fromhex("0fb64424046bc003034424080344240c83c801c20c00")


def r16(raw, offset=0):
    """One little-endian word, checked for length before it is read."""
    if len(raw) < offset + 2:
        raise ValueError(f"{len(raw)} bytes for a word at {offset}")
    return int.from_bytes(raw[offset:offset + 2], "little")


def r32(raw, offset=0):
    """One little-endian dword, checked for length before it is read."""
    if len(raw) < offset + 4:
        raise ValueError(f"{len(raw)} bytes for a dword at {offset}")
    return int.from_bytes(raw[offset:offset + 4], "little")


def dword(value):
    """One little-endian dword."""
    return struct.pack("<I", value & MASK)


def pixels_stub(e):
    """An address holding the callback stub; write it once per emulator."""
    code = e.alloc(len(CALLBACK) + 8)
    e.mu.mem_write(code, CALLBACK)
    return code


class Run:
    """What one run produced: the answer, the bytes it wrote, and the calls."""

    def __init__(self, eax, out=(), desc=None, calls=()):
        self.eax = eax & MASK
        self.out = bytes(out)
        self.desc = desc
        self.calls = tuple(calls)

    def __eq__(self, other):
        return (self.eax, self.out, self.desc, self.calls) == (other.eax, other.out, other.desc, other.calls)

    def __repr__(self):
        return f"Run(eax={self.eax:#x}, out={self.out!r}, desc={self.desc!r}, calls={self.calls!r})"


class Case:
    """One run: the bytes a case hands the codec and what its callback answers."""

    def __init__(self, **fields):
        self.label = fields.get("label", "")
        self.buffer = bytes(fields.get("buffer", b""))
        self.pixels = bytes(fields.get("pixels", b""))
        self.key = fields.get("key", 0)
        self.max = fields.get("max", 0x7F)
        self.byte = fields.get("byte", 0)
        self.pitch = fields.get("pitch", 0x20)
        self.rows = fields.get("rows", 1)
        self.flags = fields.get("flags", 1)
        self.desc = tuple(fields.get("desc", (0, 0, 0, 0, 0, 0, 0)))
        self.dest = tuple(fields.get("dest", (0, 0, 0, 0, 0)))
        self.size = fields.get("size", 0)
        self.answers = dict(fields.get("answers", {}))
        self.blocks = []

    def answer(self, name, default=0):
        """What the case says about `name`."""
        return self.answers.get(name, default)


class World(tile.World):
    """The tile rig's process, with the pixel callback's stub ready."""

    def __init__(self, exe):
        super().__init__(exe)
        self.blocks += [self.e.alloc(0x1000) for _ in range(4)]
        self.callback = pixels_stub(self.e)

    def descriptor(self, addr):
        """The 0x14-byte descriptor as (dwords, flags, size, data)."""
        raw = self.e.read(addr, DESCRIPTOR)
        return ((r32(raw, 0), r32(raw, 4), r32(raw, 8), r32(raw, 0xC)),
                r16(raw, 8), r16(raw, 0xA), r32(raw, 0x10))


def window():
    """(row, start, length) for the fifteen rows of the isometric window."""
    start, length, out = 0x0E, 4, []
    for row in range(16):
        if row < 15:
            out.append((row, start, length))
        if row < 7:
            start, length = start - 2, length + 4
        elif row < 15:
            start, length = start + 2, length - 4
    return out


def holes(data):
    """The window's bytes, in order, as a flat list of indices no byte may be zero at."""
    return [row * 0x20 + start + column for row, start, length in window() for column in range(length)]


def has_holes(data):
    """1 when a zero byte sits in the window, as FUN_0060d7e0 answers."""
    return 1 if any(data[index] == 0 for index in holes(data)) else 0


def diamond(data):
    """The 0x100 bytes FUN_0060d9c0 packs, in window order."""
    return bytes(data[index] for index in holes(data))


def call_names(calls, named=None):
    """The call log with the harness's heap addresses folded to names."""
    names, out = dict(named or {}), []
    for call in calls:
        if call[0] == "ALLOC":
            names[call[2]] = f"block{len(names)}"
            out.append(("ALLOC", call[1]))
        elif call[0] == "FREE":
            out.append(("FREE", names.get(call[1], "?")))
        else:
            out.append(tuple(call))
    return tuple(out)


def blank(world, case):
    """The tile rig's clean slate, with the case's block budget."""
    return tile.blank(world, case)


def check(world, func, model, cases, run_real, setup):
    """Run every case through game.exe and the model; return the first disagreement."""
    return tile.check(world, func, model, cases, run_real, setup)


def cli(func, name, model_class, case_builder, mutations, run_real, setup):
    """The command line every codec oracle shares: run the cases, then the mutants."""
    import argparse
    import hashlib
    import os
    from pathlib import Path

    parser = argparse.ArgumentParser(description=f"oracle for FUN_{func:08x} {name}")
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    world = World(exe=str(exe))
    all_cases = case_builder(options.count)
    message = check(world, func, model_class(), all_cases, run_real, setup)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {len(all_cases)} cases for FUN_{func:08x} {name}")
    if options.mutation_check:
        uncaught = []
        for mutant in mutations:
            model = model_class()
            model.defect = mutant
            if check(world, func, model, all_cases, run_real, setup):
                print(f"caught FUN_{func:08x}.{mutant}")
            else:
                uncaught.append(mutant)
        if uncaught:
            raise SystemExit(f"MUTATION NOT CAUGHT: {', '.join(uncaught)}")
        print(f"ok: {len(mutations)} mutations caught for FUN_{func:08x}")
