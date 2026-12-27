# SPDX-License-Identifier: GPL-3.0-or-later
r"""Duplicating a string (SStrDup), on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python ss_dup.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00414310

FUN_00414310 (`0x414310..0x41435c`, 79 bytes, one stack word, `RET 4`)
is called from 12 sites, all string-table and stpl helpers:

- A null argument calls `FUN_0041c340` with line `0x57` and returns 0.
- Otherwise the length from `FUN_00413750` (strlen) plus one is
  allocated by `FUN_00413020` with the stack words size, the file
  `".\SOURCE\SSTR.CPP"` at `0x6ceef8`, line `0x1f2` and `0`, and
  `FUN_0041d2a0` copies length + one bytes from the source into the
  new block, which is returned.

## The oracle

`FUN_00414310` runs as game.exe wrote it, including `FUN_00413750`.
The allocator `FUN_00413020` (four stack words) returns a scripted
block and logs its arguments; the copy wrapper `FUN_0041d2a0` (three
stack words) performs the copy and logs its arguments; the assert
`FUN_0041c340` (one stack word) logs the line. Fixed cases cover a
null argument, an empty string and a string past one byte; random
cases re-roll the string. `--mutation-check` plants defects in the
model: `alloc_size_no_plus_one`, `copy_len_no_plus_one`,
`assert_line_wrong`, `null_allocates` and `file_arg_wrong`.

No MPQs are read. `source_storm.py` runs `FUN_00414310` inside its
booted tables; this oracle runs it on its own.
"""
import argparse
import random
import string
from pathlib import Path

import checked_emu
import emu

FUNC = 0x414310                  # SStrDup
ALLOC = 0x413020                 # checked allocation (4 stack words)
COPY = 0x41D2A0                  # memcpy wrapper (dst, src, n; 3 stack words)
ASSERT = 0x41C340                # assert with line (1 stack word)
FILE_ADDR = 0x6CEEF8             # ".\SOURCE\SSTR.CPP"


def expected(case, mutation=None):
    """(events, return value, block bytes) the model predicts."""
    if case is None:
        line = 0x56 if mutation == "assert_line_wrong" else 0x57
        if mutation == "null_allocates":
            return [("alloc", 1, FILE_ADDR, 0x1F2, 0), ("copy", 1)], 0xD00D, bytes([0])
        return [("assert", line)], 0, None
    data = case.encode() + b"\0"
    size = len(case) if mutation == "alloc_size_no_plus_one" else len(data)
    file_addr = 0 if mutation == "file_arg_wrong" else FILE_ADDR
    events = [("alloc", size, file_addr, 0x1F2, 0)]
    copied = data if mutation != "copy_len_no_plus_one" else data[:-1]
    block = bytearray(b"\xee" * len(data))
    block[:len(copied)] = copied
    return events + [("copy", len(copied))], 0xD00D, bytes(block)


class Rig:
    """One emulated game.exe with the allocator, copy and assert hooked."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.source = self.machine.alloc(0x100)
        self.block = self.machine.alloc(0x100)
        self.events = []

        def alloc(current):
            self.events.append(("alloc", current.arg(0), current.arg(1),
                                current.arg(2), current.arg(3)))
            return self.block

        def copy(current):
            dst, src, count = current.arg(0), current.arg(1), current.arg(2)
            self.events.append(("copy", count))
            self.machine.mu.mem_write(dst, bytes(self.machine.mu.mem_read(src, count)))
            return dst

        def assert_(current):
            self.events.append(("assert", current.arg(0)))
            return 0

        self.machine.hook(ALLOC, alloc, 4)
        self.machine.hook(COPY, copy, 3)
        self.machine.hook(ASSERT, assert_, 1)


def fixed_cases():
    """Null, empty, one byte and a longer string."""
    return [None, "", "a", "Hello, world!", "x" * 33]


def random_case(rng):
    length = rng.choice((0, 1, 2, 7, 16, 32, 64))
    return "".join(rng.choice(string.ascii_letters + string.digits) for _ in range(length))


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        machine = rig.machine
        if one is None:
            argument = 0
            want_block = None
        else:
            machine.mu.mem_write(rig.source, one.encode() + b"\0")
            argument = rig.source
            want_block = bytes(bytearray(b"\xee" * (len(one) + 1)))
        machine.mu.mem_write(rig.block, b"\xee" * 0x100)
        rig.events.clear()
        got = machine.call(FUNC, argument)
        got_block = bytes(machine.mu.mem_read(rig.block, len(one) + 1)) if one is not None else None
        want_events, want_return, want_block = expected(one, mutation)
        want_return = rig.block if want_return == 0xD00D else want_return
        if (rig.events, got, got_block) != (want_events, want_return, want_block):
            return (f"case {number}: {one!r} gives ({rig.events}, {got:#x}, {got_block}), "
                    f"the model says ({want_events}, {want_return:#x}, {want_block})")
    return None


MUTATIONS = [
    "alloc_size_no_plus_one",  # the block is len bytes, no room for the NUL
    "copy_len_no_plus_one",    # the copy leaves the NUL out
    "assert_line_wrong",       # the null assert cites line 0x56
    "null_allocates",          # a null argument allocates a one-byte block
    "file_arg_wrong",          # the allocation cites no source file
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    rig = Rig(exe)
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    total = max(args.count, len(fixed_cases()))
    print(f"ok: {total} FUN_{FUNC:08x} SStrDup cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
