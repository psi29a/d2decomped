# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004fcd40 (textbox_set_cell_narrow) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python textbox_set_cell_narrow.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fcd40

FUN_004fcd40 takes ECX box, EDX narrow text; stack line, column (`ret 8`,
73 bytes, 0x4fcd40..0x4fcd8a). frontend-text-box.md:86 lists it among the
kind-4 accessors. Measured body:

1. The frame reserves 0x800 bytes; `ECX = 0x200` dwords of zero are stored
   into `EBP-0x800` (`STOSD REP`), so the buffer starts clean.
2. `FUN_00526f20` (`narrow_to_wide`, ECX the buffer, EDX the text, stack
   0x400 — names.tsv) widens into it.
3. `FUN_004fb790` gets ECX the box and EDX the buffer, with line and column
   pushed back on the stack (line at `[ESP+4]`, its documented order); the
   answer is whatever that call leaves in EAX.

Callers `FUN_004403f0` (four sites) and `FUN_00442c20`. The sibling wrapper
`textlist_add_narrow` (FUN_004fcf80) widens the same way to add a line.

## The oracle

Both callees are hooked: the widen records its destination, source and the
count it was given; the cell setter records ECX, EDX, the two stack words
and the buffer's first four dwords, which proves the zeroing ran (the case
pre-fills the buffer with a pattern the real body overwrites). The model
computes the same frame address. Each case runs and compares the event log,
EAX, EIP and ESP against it. The 73-byte body is compared byte for byte
before any case runs. Mutants `zeroing_skipped`, `widen_size_wrong`,
`widen_src_zeroed`, `set_cell_args_swapped`, `box_word_wrong` and
`answer_zero` plant model faults; each is caught at the default count and
at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4FCD40
NAME = "textbox_set_cell_narrow"
WIDEN = 0x526F20             # narrow_to_wide: ECX dst, EDX src, stack count (ret 4)
SET_CELL = 0x4FB790          # ECX box, EDX wide text, stack line and column (ret 8)
WIDE_COUNT = 0x400           # the pushed size
BUFFER_BYTES = 0x800         # the frame's buffer, zeroed as 0x200 dwords
PATTERN = 0xEBEBA7A7         # pre-filled garbage the real body overwrites
SET_CELL_ANSWER = 0x6D       # what the hooked setter answers; becomes EAX
LIMIT = 100000               # the 0x200-iteration STOSD REP counts each step
STOCK = ("558bec" "81ec00080000" "5657" "8bf1" "33c0" "b900020000"
         "8dbd00f8ffff" "f3ab" "6800040000" "8d8d00f8ffff" "e8b4a10200"
         "8b450c" "8b4d08" "5051" "8d9500f8ffff" "8bce" "e80feaffff"
         "5f5e" "8be5" "5d" "c20800")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK)
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; each case fills the four inputs and calls."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        stock_bytes(self.machine)
        self.events = []
        self.machine.hook(WIDEN, lambda e: self._widen(e), 1)
        self.machine.hook(SET_CELL, lambda e: self._set_cell(e), 2)

    def _widen(self, machine):
        """narrow_to_wide: records destination, source and the count given."""
        self.events.append(("widen", machine.mu.reg_read(emu.UC_X86_REG_ECX),
                            machine.mu.reg_read(emu.UC_X86_REG_EDX), machine.arg(0)))
        return 0

    def _set_cell(self, machine):
        """The cell setter: records its registers, stack words and the buffer."""
        buffer = machine.mu.reg_read(emu.UC_X86_REG_EDX)
        head = tuple(machine.r32(buffer + 4 * i) for i in range(4))
        self.events.append(("set_cell", machine.mu.reg_read(emu.UC_X86_REG_ECX),
                            buffer, machine.arg(0), machine.arg(1), head))
        return SET_CELL_ANSWER

    def buffer_address(self):
        # The call frame puts RET_MAGIC and the two stack words below this base;
        # PUSH EBP sits 4 lower and the buffer at a further 0x800.
        base = emu.STACK + emu.STACK_SIZE - 0x1000
        return base - 12 - 4 - BUFFER_BYTES

    def run(self, case):
        """(seed, box, text, line, column): fill the inputs, then call."""
        (seed, box, text, line, column) = case
        machine = self.machine
        address = self.buffer_address()
        machine.mu.mem_write(address, bytes((PATTERN & 0xFF, (PATTERN >> 8) & 0xFF,
                                             (PATTERN >> 16) & 0xFF, (PATTERN >> 24) & 0xFF))
                             * (BUFFER_BYTES // 4))
        self.events = []
        # Stack order is line then column; call() takes them positionally.
        result = machine.call(ADDR, line, column, ecx=box, edx=text, limit=LIMIT)
        return {"events": list(self.events), "eax": result,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP)}


def model(rig, case, mutation=None):
    """What FUN_004fcd40 should leave behind, from the disassembly and the case."""
    (seed, box, text, line, column) = case
    buffer = rig.buffer_address()
    # The pre-fill is one pattern repeated; the real body overwrites all of it.
    head = (PATTERN,) * 4 if mutation == "zeroing_skipped" else (0, 0, 0, 0)
    events = [("widen", buffer if mutation == "box_word_wrong" else buffer,
                0 if mutation == "widen_src_zeroed" else text,
                0x3FF if mutation == "widen_size_wrong" else WIDE_COUNT)]
    set_box = box if mutation != "box_word_wrong" else buffer
    first, second = (column, line) if mutation == "set_cell_args_swapped" else (line, column)
    # The stack words are observed as the 32-bit values they were pushed as.
    events.append(("set_cell", set_box, buffer, first & 0xFFFFFFFF,
                   second & 0xFFFFFFFF, head))
    return {"events": events,
            "eax": 0 if mutation == "answer_zero" else SET_CELL_ANSWER,
            "eip": emu.RET_MAGIC,
            # `ret 8` pops the return word and the two arguments to the base.
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000}


def fixed_cases():
    """(seed, box, text, line, column): distinct words so a swap or leak shows."""
    return [(0x11, 0x770001, 0x200001, 3, 4),
            (0x22, 0, 0x200008, 0, 0),
            (0x33, 0x770002, 0, -1, 5),
            (0x44, 0x600001, 0x600008, 0x7FFFFFFF, 1)]


def random_case(rng):
    box = rng.choice((0, rng.getrandbits(32)))
    text = rng.choice((0, rng.getrandbits(32)))
    line = rng.choice((0, -1, rng.getrandbits(31)))
    column = rng.choice((0, rng.getrandbits(8), rng.getrandbits(32)))
    return (rng.getrandbits(16), box, text, line, column)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("events", "eax", "eip", "esp"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("zeroing_skipped", "widen_size_wrong", "widen_src_zeroed",
             "set_cell_args_swapped", "box_word_wrong", "answer_zero")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()