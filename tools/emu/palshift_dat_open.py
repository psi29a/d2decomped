# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00477170 (palshift_dat_open) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python palshift_dat_open.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00477170

FUN_00477170 takes a monster class in ECX and ends in a plain `ret`. It asks
`monstats_row` (0x451f80, names.tsv) for the row and leaves when that answers 0,
then asks `palshift_find` (0x477030, names.tsv) for a node whose first dword is
the same class and leaves when one turns up. Otherwise it reads the three bytes at
the row's +0x10, +0x11 and +0x12 — each a zero where the byte is a space, its own
value elsewhere — keeps the first two in four frame bytes whose last two are
zeros, copies the string at 0x6d6fdc ("Data\\Global\\Monsters\\", 22 bytes with
the NUL) into the frame, appends the code block after the prefix terminator (the
copy length is the index of the first zero byte plus one, so it stops at the
first mapped space), and writes the string at 0x6d6fc8 ("\\Cof\\palshift.dat",
18 bytes with the NUL) over that trailing zero. The path file_open sees is
therefore the prefix characters, then the code stem — the two mapped codes up
to the first zero byte, empty when the first maps to a space — then the suffix.

The built path reaches `file_open` (0x516e46) in EDX with the stack words
(&a frame local, 1), and a zero answer ends the call there. Otherwise the
allocation thunk (0x40b380) runs with the size 0x1008 in ECX and the source path
at 0x6d6f68 in EDX, `memset` (0x681ef0) zeroes those bytes, `file_read_error_name`
(0x516f85, names.tsv) reads 0x800 of the open's word into block + 4 and
`file_close` (0x516e84) takes the same word. `palshift_block_apply` (0x477060,
names.tsv) then gets the class in EAX and the block in EDX; the block's first
dword carries the class, its +0x1004 carries DAT_0x7b957c's earlier value, and
that global takes the block. A counter then runs under `monstats_count` (0x45c460,
names.tsv): each id below the count that equals the block's first dword puts the
block's pointer at [DAT_0x7b9578] + 4 + id * 8 (that global is a pointer; the
oracle seeds it with its own table buffer), and the answer is the last count.

The oracle hooks the callees and compares the call log, the answer,
DAT_0x7b957c, the block's bytes and the seeded table buffer. Before each run the
stack under the entry ESP is filled with zeros: the function copies a fixed string
into its frame and then scans that frame for the terminator, so an untouched frame
would leave where it stops writing undefined.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x477170
ROW_CALL = 0x451F80           # monstats_row(id): the id in ECX, plain ret
FIND = 0x477030               # palshift_find: the class in ECX
OPEN = 0x516E46               # file_open: path in EDX, (out, 1), ret 8
ALLOC = 0x40B380              # size in ECX, the source path pointer in EDX
CLEAR = 0x681EF0              # memset(destination, value, count); the caller pops
READ = 0x516F85               # file_read_error_name: buffer and count on the stack, handle in EDX
CLOSE = 0x516E84              # file_close: the handle in EDX with ECX 0
APPLY = 0x477060              # palshift_block_apply: the class in EAX, the block in EDX
COUNT = 0x45C460              # monstats_count(): no argument, the count in EAX

HEAD = 0x7B957C               # DAT_0x7b957c: the cached node list head
INDEX = 0x7B9578              # DAT_0x7b9578: one block pointer per id, a slot per id at +4
PREFIX = b"Data\\Global\\Monsters\\"   # string at 0x6d6fdc, 22 bytes with the NUL
SUFFIX = b"\\Cof\\palshift.dat"        # string at 0x6d6fc8, 18 bytes with the NUL
TAG = b".\\GAME\\PalShift.cpp"         # string at 0x6d6f68
SIZE = 0x1008                 # the block's size
DATA = 0x800                  # what is read into block + 4
LINE = 0xF4                   # the allocation's line word
CLASS_OFF = 0x10              # the row's three class-code bytes start here
ROW_SIZE = 0x1A8              # monstats_row's stride, so the fake row has that width
SLOTS = 23                    # index-table slots planted and compared (ids up to 22)
STALE = 0xC3                  # what the block and the table hold before the call
LIMIT = 400_000

# The prologue leaves EBP at SP_INIT - 8, so the handle's out-word sits at
# ebp - 8. Everything below that is frame and callee scratch, which the run fills
# with zeros first: two of the string's scans stop on a byte they find there.
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
SCRATCH_TOP = SP_INIT - 8
SCRATCH_BASE = SP_INIT - 0x1200
LOCAL = SP_INIT - 0x10

MUTATIONS = (
    "space_mapping_dropped",   # a class-code byte stays a space instead of 0
    "third_code_byte_used",    # the discarded third code byte joins the key
    "code_bytes_swapped",      # the two bytes trade places in the path
    "prefix_short",            # the frame copy loses the trailing backslash
    "suffix_dropped",          # the path stops after the class code
    "alloc_size_wrong",        # the block is 0x1010 bytes
    "clear_count_wrong",       # the clear covers only the first DATA bytes
    "read_size_wrong",         # the reader is asked for SIZE bytes
    "read_buffer_wrong",       # the reader writes into block + 8
    "close_handle_wrong",      # the close gets 0 in EDX
    "close_missed",            # the file stays open
    "apply_index_wrong",       # palshift_block_apply gets 0 instead of the class
    "class_store_missed",      # the block's first dword keeps what the clear left
    "head_store_missed",       # DAT_0x7b957c keeps the value it had
    "index_offset_wrong",      # a table slot starts at +0 per id instead of +4
    "loop_bound_wrong",        # the counter also runs for the count itself
)

Case = namedtuple("Case", "klass handle opens content row_bytes count head node_set row_null")


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.state = None
        self.block = machine.alloc(SIZE + 0x20)
        self.row = machine.alloc(ROW_SIZE + 0x20)
        self.tbl = machine.alloc(SLOTS * 8 + 0x40)   # what DAT_0x7b9578 points at
        machine.hook(ROW_CALL, self.on_row, 0)
        machine.hook(FIND, self.on_find, 0)
        machine.hook(OPEN, self.on_open, 2)
        machine.hook(ALLOC, self.on_alloc, 2)
        machine.hook(CLEAR, self.on_clear, 0)
        machine.hook(READ, self.on_read, 2)
        machine.hook(CLOSE, self.on_close, 0)
        machine.hook(APPLY, self.on_apply, 0)
        machine.hook(COUNT, self.on_count, 0)

    def on_row(self, current):
        current.mu.mem_write(self.row, bytes([STALE]) * ROW_SIZE)
        if self.state is not None and not self.state.row_null:
            current.mu.mem_write(self.row + CLASS_OFF, self.state.row_bytes)
        self.events.append(("row", current.mu.reg_read(UC_X86_REG_ECX)))
        return 0 if self.state.row_null else self.row

    def on_find(self, current):
        self.events.append(("find", current.mu.reg_read(UC_X86_REG_ECX)))
        return self.state.handle if self.state.node_set else 0

    def cpath(self, current):
        """The NUL-terminated byte string the callee's EDX points at."""
        start = current.mu.reg_read(UC_X86_REG_EDX)
        return bytes(self.machine.read(start, 96).split(b"\x00", 1)[0])

    def on_open(self, current):
        path = self.cpath(current)
        self.events.append(("open", path, current.arg(0), current.arg(1)))
        current.w32(current.arg(0), self.state.handle)
        return self.state.handle if self.state.opens else 0

    def on_alloc(self, current):
        self.events.append(("alloc", current.mu.reg_read(UC_X86_REG_ECX),
                            self.cpath(current),
                            current.arg(0), current.arg(1)))
        return self.block

    def on_clear(self, current):
        destination, value, count = current.arg(0), current.arg(1), current.arg(2)
        self.events.append(("clear", destination, value, count))
        current.mu.mem_write(destination, bytes([value & 0xFF]) * count)
        return destination

    def on_read(self, current):
        buffer, asked = current.arg(0), current.arg(1)
        handle = current.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("read", buffer, asked, handle))
        given = min(len(self.state.content), asked)
        if given > 0:
            current.mu.mem_write(buffer, self.state.content[:given])
        return 0

    def on_close(self, current):
        self.events.append(("close", current.mu.reg_read(UC_X86_REG_EDX),
                            current.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_apply(self, current):
        self.events.append(("apply", current.mu.reg_read(UC_X86_REG_EAX),
                            current.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def on_count(self, current):
        self.events.append(("count",))
        return self.state.count

    def run(self, case):
        machine = self.machine
        mu = machine.mu
        mu.mem_write(SCRATCH_BASE, b"\x00" * (SCRATCH_TOP - SCRATCH_BASE))
        # The table fill first: HEAD (INDEX+4) sits inside the stale window.
        mu.mem_write(INDEX, bytes([STALE]) * (SLOTS * 8 + 8))
        machine.w32(HEAD, case.head)
        mu.mem_write(self.block, bytes([STALE]) * (SIZE + 0x20))
        mu.mem_write(self.tbl, bytes([STALE]) * (SLOTS * 8))
        machine.w32(INDEX, self.tbl)     # the counter loop stores through this pointer
        self.events = []
        self.state = case
        answer = machine.call(ADDR, ecx=case.klass, limit=LIMIT)
        eip = machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{ADDR:08x} did not return cleanly: eip=0x{eip:08x}")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise SystemExit(f"FUN_{ADDR:08x} left ESP at 0x{esp:08x}")
        return (answer, list(self.events), machine.r32(HEAD), machine.read(self.block, SIZE),
                machine.read(self.tbl, SLOTS * 8))


def expected_path(case, mutation):
    """The path string the function hands to file_open, as a byte sequence."""
    codes = []
    for offset in range(2 if mutation != "third_code_byte_used" else 3):
        byte = case.row_bytes[offset]
        if byte == 0x20 and mutation != "space_mapping_dropped":
            codes.append(0)                      # a space maps to zero
        else:
            codes.append(byte & 0xFF)
    if mutation == "code_bytes_swapped":
        codes[0], codes[1] = codes[1], codes[0]
    stem = bytearray()
    for code in codes:                      # the copy stops at the first zero
        if code == 0:
            break
        stem.append(code)
    path = PREFIX[:-1] + bytes(stem) if mutation == "prefix_short" else PREFIX + bytes(stem)
    return path if mutation == "suffix_dropped" else path + SUFFIX


def word(value):
    return value.to_bytes(4, "little")


def expected_state(case, mutation, block):
    """(answer, log, head, block, table) as the model reads them afterwards."""
    stale = bytes([STALE]) * SIZE
    empty_table = bytes([STALE]) * (SLOTS * 8)

    if case.row_null:
        return 0, [("row", case.klass)], case.head, stale, empty_table
    log = [("row", case.klass), ("find", case.klass)]
    if case.node_set:
        return case.handle, log, case.head, stale, empty_table

    path = expected_path(case, mutation)
    log.append(("open", path, LOCAL, 1))
    if not case.opens:
        return 0, log, case.head, stale, empty_table

    size = SIZE + 8 if mutation == "alloc_size_wrong" else SIZE
    log.append(("alloc", size, TAG, LINE, 0))
    clear_count = DATA if mutation == "clear_count_wrong" else SIZE
    log.append(("clear", block, 0, clear_count))
    after = bytearray(SIZE)
    after[:clear_count] = b"\x00" * clear_count

    asked = SIZE if mutation == "read_size_wrong" else DATA
    buffer = block + 8 if mutation == "read_buffer_wrong" else block + 4
    log.append(("read", buffer, asked, case.handle))
    given = min(len(case.content), asked)
    after[buffer - block:buffer - block + given] = case.content[:given]

    if mutation != "close_missed":
        log.append(("close", 0 if mutation == "close_handle_wrong" else case.handle, 0))
    klass_for_apply = 0 if mutation == "apply_index_wrong" else case.klass
    log.append(("apply", klass_for_apply, block))

    stored = after[0] & 0xFF if mutation == "class_store_missed" else case.klass
    after[0:4] = word(stored)
    after[0x1004:0x1008] = word(case.head)

    head = case.head if mutation == "head_store_missed" else block
    runs_to = case.count + 1 + (1 if mutation == "loop_bound_wrong" else 0)
    answer = case.count
    base = 0 if mutation == "index_offset_wrong" else 4
    table = bytearray([STALE]) * (SLOTS * 8)
    for index in range(case.count + (1 if mutation == "loop_bound_wrong" else 0)):
        if stored == index and index < SLOTS:
            start = base + index * 8
            table[start:start + 4] = word(block)
    for _ in range(runs_to):
        log.append(("count",))
    return answer, log, head, bytes(after), bytes(table)


def filler(seed):
    """A deterministic DATA-byte stand-in for what the file holds."""
    return bytes((seed * i + seed) % 256 for i in range(DATA))


def fixed_cases():
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    return [
        Case(0x2A, 0x1234, True, filler(1), b"no\x00", 5, 0xAAAA, False, False),
        Case(0x00, 0x00, False, filler(7), b"\x20\x20\x20", 0, 0x11, False, False),
        Case(0xFFFF, 0xDEAD, True, bytes([0xA5] * DATA), b"de\xff", SLOTS - 1, 0xFFFFFFFF, False, False),
        Case(SLOTS - 1, 0x7F000208, True, filler(3), b"\x1f\x20\x41", 3, 0x22, False, False),
        Case(0x1234, 0x1, False, bytes([7] * DATA), b"xx\x7f", 2, 0x33, True, False),
        Case(0x7BEE, 0x9, True, filler(5), b"\x00\x41\x20", 1, 0x44, False, True),
        # a class below the count: the counter loop finds it and fills a slot
        Case(0x02, 0xBEEF, True, filler(9), b"qr\x00", 7, 0x55, False, False),
    ]


def random_cases(rng, n):
    cases = []
    for _ in range(n):
        opens = rng.random() < 0.75
        node_set = rng.random() < 0.15
        handle = rng.getrandbits(32)
        if opens or node_set:
            handle = handle or 1          # a success flag always has a live handle
        cases.append(Case(rng.getrandbits(32) & 0xFFFF, handle, opens,
                          bytes(rng.getrandbits(8) for _ in range(DATA)),
                          bytes(rng.getrandbits(8) for _ in range(3)), rng.randrange(SLOTS),
                          rng.getrandbits(32), node_set, False))
    return cases


def compare(number, case, got, want):
    """got is (answer, log, head, block, table) from the real code."""
    answer, log, head, block, table = got
    if log != want[1]:
        raise SystemExit(f"case {number} klass={case.klass:#x}: call log\n  {log}\n  want {want[1]}")
    if answer != want[0]:
        raise SystemExit(f"case {number}: answer {answer:#x}, want {want[0]:#x}")
    if head != want[2]:
        raise SystemExit(f"case {number}: DAT_0x7b957c reads {head:#x}, want {want[2]:#x}")
    if block != want[3]:
        where = [i for i in range(SIZE) if block[i] != want[3][i]][:6]
        raise SystemExit(f"case {number}: the block differs at {where}, "
                         f"got {bytes(block[where[0] - 4:where[0] + 4]).hex() if where else ''}"
                         f" of {block[:8].hex()}")
    if table != want[4]:
        raise SystemExit(f"case {number}: the index table differs, got {table[:32].hex()}, "
                         f"want {want[4][:32].hex()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261215)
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
    rng = random.Random(args.seed)
    cases = list(fixed_cases()) + random_cases(rng, args.count - len(fixed_cases()))

    def check(number, case, mutation):
        want = expected_state(case, mutation, rig.block)
        compare(number, case, rig.run(case), want)

    for number, case in enumerate(cases):
        check(number, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} palshift_dat_open")

    if args.mutation_check:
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
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print("mutants ok")


if __name__ == "__main__":
    main()