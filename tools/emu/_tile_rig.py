# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared harness for the tile helpers of `Src/SubTile.cpp`.

A subtile is 0x200 bytes: sixteen rows of 0x20, and the isometric window that
`FUN_0060d7e0` scans and `FUN_0060d9c0` fills starts at `+0xe` with four bytes
on the first row, widens by four every row down to the eighth, then narrows
back to four at `+0x10`.  The descriptors the helpers build are 0x14 bytes:
a word at `+0x8`, the word size at `+0xa` and the data pointer at `+0x10`.

Scripted here: `SMemAlloc` 0x40b380 (size in ECX, file in EDX, line and a zero
on the stack), `SMemFree` 0x40b3c0 (pointer in ECX, same two words) and, for
the helpers that build a descriptor from the tile grid, `FUN_0060d430`.  The
`memset` 0x681ef0 and `memcpy` 0x6829c0 are game.exe's own and run for real.
"""
import struct

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

ALLOC = 0x40B380
FREE = 0x40B3C0
GRID = 0x60D430
MASK = 0xFFFFFFFF
SIDE = 0x20
ROWS = 16
DESCRIPTOR = 0x14


def dwords(data):
    """One little-endian dword."""
    return struct.pack("<I", data & MASK)


class Run:
    """What one run produced: the answer in EAX, the fields and the call log."""

    def __init__(self, eax, fields, calls):
        self.eax = eax
        self.fields = fields
        self.calls = calls

    def __eq__(self, other):
        return (self.eax, self.fields, self.calls) == (other.eax, other.fields, other.calls)

    def __repr__(self):
        return f"Run(eax={self.eax:#x}, fields={self.fields!r}, calls={self.calls!r})"


class Case:
    """One run: the buffer the helper reads, the blocks the allocator hands out."""

    def __init__(self, **fields):
        self.label = fields.get("label", "")
        self.buffer = bytes(fields.get("buffer", b""))
        self.grid_size = fields.get("grid_size", 0)
        self.answers = dict(fields.get("answers", {}))
        self.blocks = []

    def answer(self, name, default=0):
        """What the case says about `name`."""
        return self.answers.get(name, default)


class World:
    """One game.exe process with a few blocks for the allocator to hand out."""

    def __init__(self, exe):
        self.e = emu.Emu(exe=exe)
        self.calls = []
        self.case = None
        self.blocks = [self.e.alloc(0x1000) for _ in range(4)]
        self.e.hook(ALLOC, self._alloc, 2)
        self.e.hook(FREE, self._free, 2)
        self.e.hook(GRID, self._grid, 0)

    def _alloc(self, e):
        size = e.mu.reg_read(UC_X86_REG_ECX)
        if not self.case.blocks:
            raise AssertionError(f"the body asked for {size:#x} bytes with no block left")
        block = self.case.blocks.pop(0)
        self.calls.append(("ALLOC", size, block))
        return block

    def _free(self, e):
        self.calls.append(("FREE", e.mu.reg_read(UC_X86_REG_ECX)))
        return 1

    def _grid(self, e):
        size_out = e.mu.reg_read(UC_X86_REG_EDX)
        block = self.case.blocks.pop(0)
        self.calls.append(("GRID", block))
        e.w32(size_out, self.case.grid_size)
        return block


def blank(world, case):
    """Clear the case's blocks and log; every helper starts from a known memory."""
    for block in world.blocks:
        world.e.mu.mem_write(block, b"\xcc" * 0x1000)
    world.calls = []
    world.case = case
    case.blocks = list(world.blocks[:case.answer("BLOCKS", 1)])
    return world


def check(world, func, model, cases, run_real, setup):
    """Run every case through game.exe and the model; return the first disagreement."""
    for index, case in enumerate(cases):
        blank(world, case)
        context = setup(world, case)
        real = run_real(world, func, case, context)
        expected = model.run(case)
        if real != expected:
            return f"case {index} {case.label!r}: real {real!r} != model {expected!r}"
    return None


def cli(func, name, sha256, model_class, case_builder, mutations, run_real, setup):
    """The command line every tile oracle shares: run the cases, then the mutants."""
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
    if digest != sha256:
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
