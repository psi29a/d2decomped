# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00476e30 (palshift_lookup_init) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python palshift_lookup_init.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00476e30

FUN_00476e30 is the PalShift.cpp initialiser behind DAT_0x7bb384, the lookup
`palshift_block_apply` (0x477060, names.tsv) reads and `palshift_free`
(0x476fb0) clears. It takes no argument and ends in a plain `ret`. It opens
`Data\Global\Monsters\GreenBlood.dat` through FUN_00516e46 with the stack words
(&a local, 1) and the path in EDX; when that answers 0 the function does nothing
else and leaves DAT_0x7bb384 alone. Otherwise FUN_0040b380 runs with the size
0x100 in ECX, the path `.\GAME\PalShift.cpp` in EDX and the stack words 0x52 and
0, its answer goes into DAT_0x7bb384 and into the 0x100-byte `memset` (0x681ef0)
that follows, `file_read_error_name` (FUN_00516f85, names.tsv) then takes that
block and the size 0x100 with the open's word in EDX, and FUN_00516e84 takes the
same word with ECX 0. The answer is whatever the last call leaves: 0 on the
failed open, the close's answer otherwise.

The oracle hooks the five callees and compares the whole call log, the global's
final value, the block's contents and the answer. Before each run the block is
filled with 0xC3, so a skipped clear, a short clear or a reader handed a wrong
buffer leaves that fill where the model expects zeros or content. The reader's
hook writes the case's stand-in content at the buffer it is handed. The two
callees that take stack words clean them themselves (`ret 8`), while the caller
pops for `memset`, so the hooks take 2 and 0 there.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x476E30
OPEN = 0x516E46              # (out, 1) with the path in EDX, ret 8
ALLOC = 0x40B380             # size in ECX, the path in EDX, (0x52, 0), ret 8
CLEAR = 0x681EF0             # memset(destination, value, count); the caller pops
READ = 0x516F85              # file_read_error_name (buffer, 0x100), ret 8
CLOSE = 0x516E84             # the handle in EDX, ECX 0
GLOBAL = 0x7BB384            # DAT_0x7bb384: the lookup block
DATA_FILE = "Data\\Global\\Monsters\\GreenBlood.dat"   # string at 0x6d6f7c
SOURCE_FILE = ".\\GAME\\PalShift.cpp"                  # string at 0x6d6f68
SIZE = 0x100
LINE = 0x52
STALE = 0xC3                 # what the block holds before the call, to see if it is written
LIMIT = 200_000

# machine.call leaves RET_MAGIC alone on the stack, so PUSH EBP lands EBP on that
# base less the return address, and the open's word sits below it
FRAME = emu.STACK + emu.STACK_SIZE - 0x1000 - 8
LOCAL = FRAME - 4             # the word the open writes its handle into

MUTATIONS = (
    "open_result_ignored",     # the failed open runs the rest anyway
    "open_flag_wrong",         # the open's second stack word is 0
    "open_path_wrong",         # the open is given the source path
    "alloc_size_wrong",        # the block is 0x108 bytes
    "alloc_path_wrong",        # the allocation is tagged with the data path
    "alloc_line_wrong",        # the allocation's line word is 0x53
    "global_store_missed",     # DAT_0x7bb384 keeps the value it had
    "global_store_wrong",      # DAT_0x7bb384 gets the open's word
    "clear_count_wrong",       # the clear covers 0xfc bytes
    "clear_value_wrong",       # the clear fills with 1
    "clear_missed",            # the block is not cleared
    "read_size_wrong",         # the reader is told 0x108 bytes
    "read_buffer_wrong",       # the reader writes four bytes into the block
    "read_handle_wrong",       # the reader gets 0 in EDX
    "close_handle_wrong",      # the close gets 0 in EDX
    "close_missed",            # the close does not run
)

Case = namedtuple("Case", "handle opens content initial closed")


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.state = None
        self.block = machine.alloc(SIZE + 0x20)
        machine.hook(OPEN, self.on_open, 2)
        machine.hook(ALLOC, self.on_alloc, 2)
        machine.hook(CLEAR, self.on_clear, 0)
        machine.hook(READ, self.on_read, 2)
        machine.hook(CLOSE, self.on_close, 0)

    def on_open(self, current):
        self.events.append(("open", current.cstr(current.mu.reg_read(UC_X86_REG_EDX)),
                            current.arg(0), current.arg(1)))
        current.w32(current.arg(0), self.state.handle)
        return self.state.handle if self.state.opens else 0

    def on_alloc(self, current):
        self.events.append(("alloc", current.mu.reg_read(UC_X86_REG_ECX),
                            current.cstr(current.mu.reg_read(UC_X86_REG_EDX)),
                            current.arg(0), current.arg(1)))
        return self.block

    def on_clear(self, current):
        destination, value, count = current.arg(0), current.arg(1), current.arg(2)
        self.events.append(("clear", destination, value, count))
        current.mu.mem_write(destination, bytes([value & 0xFF]) * count)
        return destination

    def on_read(self, current):
        buffer = current.arg(0)
        self.events.append(("read", buffer, current.arg(1),
                            current.mu.reg_read(UC_X86_REG_EDX)))
        current.mu.mem_write(buffer, self.state.content)
        return 0

    def on_close(self, current):
        self.events.append(("close", current.mu.reg_read(UC_X86_REG_EDX),
                            current.mu.reg_read(UC_X86_REG_ECX)))
        return self.state.closed

    def run(self, case):
        machine = self.machine
        machine.w32(GLOBAL, case.initial)
        machine.mu.mem_write(self.block, bytes([STALE]) * (SIZE + 0x20))
        self.events = []
        self.state = case
        answer = machine.call(ADDR, limit=LIMIT)
        return answer, list(self.events), machine.r32(GLOBAL), machine.read(self.block, SIZE)


def model(case, mutation):
    """What the call leaves, from the case's inputs alone."""
    opened = case.opens if mutation != "open_result_ignored" else True
    log = [("open", SOURCE_FILE if mutation == "open_path_wrong" else DATA_FILE,
            LOCAL, 0 if mutation == "open_flag_wrong" else 1)]
    if not opened:
        return 0, log, case.initial, bytes([STALE]) * SIZE
    block = model.block
    log.append(("alloc", SIZE + 8 if mutation == "alloc_size_wrong" else SIZE,
                DATA_FILE if mutation == "alloc_path_wrong" else SOURCE_FILE,
                0x53 if mutation == "alloc_line_wrong" else LINE, 0))
    buffer = block + 4 if mutation == "read_buffer_wrong" else block
    after = bytearray([STALE]) * (SIZE + 0x20)
    if mutation != "clear_missed":
        count = 0xFC if mutation == "clear_count_wrong" else SIZE
        filler = 1 if mutation == "clear_value_wrong" else 0
        after[:count] = bytes([filler]) * count
        log.append(("clear", block, filler, count))
    after[buffer - block:buffer - block + SIZE] = case.content
    log.append(("read", buffer, SIZE + 8 if mutation == "read_size_wrong" else SIZE,
                0 if mutation == "read_handle_wrong" else case.handle))
    if mutation != "close_missed":
        log.append(("close", 0 if mutation == "close_handle_wrong" else case.handle, 0))
    global_value = case.handle if mutation == "global_store_wrong" else block
    if mutation == "global_store_missed":
        global_value = case.initial
    return case.closed, log, global_value, bytes(after[:SIZE])


def compare(number, case, got, want):
    """got is (answer, log, global, block) from the real code, want the model's."""
    if got[1] != want[1]:
        raise SystemExit(f"case {number} opens={case.opens} handle={case.handle:#x}: "
                         f"call log {got[1]}, want {want[1]}")
    if got[2] != want[2]:
        raise SystemExit(f"case {number}: DAT_0x7bb384 reads {got[2]:#x}, want {want[2]:#x}")
    if got[3] != want[3]:
        raise SystemExit(f"case {number}: the block's first bytes read "
                         f"{got[3][:8].hex()}, want {want[3][:8].hex()}")
    if got[0] != want[0]:
        raise SystemExit(f"case {number}: answer {got[0]:#x}, want {want[0]:#x}")


def fixed_cases():
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    return [
        Case(0x1234, True, bytes(range(SIZE)), 0, 0x77),
        Case(0, False, bytes(SIZE), 0x5678, 0x11),
        Case(0xFFFF, True, bytes(SIZE), 0x9ABC, 0),
        Case(1, True, bytes([0xA5]) * SIZE, 0, 0xFFFFFFFF),
        Case(0x7F000123, False, bytes(SIZE), 0xFFFFFFFF, 3),
    ]


def random_cases(rng, n):
    """Random handles, stand-in content and previous global values, with the open
    succeeding in three cases in four so both sides of the test run often."""
    return [Case(rng.getrandbits(32), rng.random() < 0.75,
                 bytes(rng.getrandbits(8) for _ in range(SIZE)), rng.getrandbits(32),
                 rng.getrandbits(32)) for _ in range(n)]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261213)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases always run)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(emu.Emu(str(exe)))
    model.block = rig.block
    model.machine = rig.machine
    rng = random.Random(args.seed)
    cases = list(fixed_cases()) + random_cases(rng, args.count - len(fixed_cases()))

    def check(number, case, mutation):
        want = model(case, mutation)
        got = rig.run(case)
        compare(number, case, got, want)

    for number, case in enumerate(cases):
        check(number, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (palshift_lookup_init)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, case, mutation)
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()