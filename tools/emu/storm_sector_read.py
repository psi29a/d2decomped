# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00416ad0 (sfile_sector_read) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python storm_sector_read.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00416ad0

FUN_00416ad0 (0x416ad0..0x416fad) reads one file's sectors out of an archive:

    (file, position, dst, bytes; ret 0x10)

The file record holds the archive list at +0x114 (its sector size at +0x124,
the read handle at +0x10c, the read context at +0x8 and +0x144), the entry
header at +0x118 (the archive offset at +0, the last-sector mask at +8, the
kind flags at +0xc), the decrypt key base at +0x11c, the sector table count at
+0x128, the table itself at +0x12c and the loaded flag at +0x130.

A position that is not a multiple of the sector size reports error 0x57 and
returns 0; so does 0 bytes. The first read of an entry whose kind flags are set
loads its table (count + 1 dwords) through FUN_004154b0, decrypting it with
FUN_004152d0 when the flags carry 0x10000, and a table whose offsets go down
returns 0. Then +0x130 is set.

A compressed entry (kind & 0xff00) takes its span from the table,
table[(position + bytes) / sector] - table[position / sector], and reads that
many bytes into a buffer allocated with line 0x382; a plain entry reads the
bytes at the position itself. What came back turns into a length: at least the
asked bytes gives that, a short read of a compressed entry counts whole sectors
while the next table offset stays covered, and a short read of a plain entry is
the answer.

An encrypted entry (0x10000) then decrypts in place, one sector at a time, with
the key base plus the sector index. A compressed entry unpacks each sector into
the caller's buffer: one stored at or above its full size is copied with
FUN_0041d2a0, one stored smaller goes to FUN_00415240 for kind 0x100 and to
FUN_0041e720 for kind 0x200 (a zero answer from the latter reports
0x85100083 through FUN_0041caf0). Kind 0x200 also latches +0x150 when the first
stored byte of a sector carries bits 0xc0. The scratch buffer is freed with
line 0x3ef when it is not the caller's buffer.

The oracle hooks the record read, the decryptor, the allocator, the free, the
two unpackers, the copy, the report and the error setter, and feeds each case
its own sector size, table, flags and answer sequence. The fixed cases cover
the unaligned position, a zero length, a plain read that arrives whole and one
that comes back short, a table load and one that fails, a table whose offsets
go down, an encrypted table, an encrypted plain file, the two compressed kinds
with a sector stored smaller than its size, and the last-sector mask. The
planted bugs drop the alignment test, the zero-length test, the loaded guard,
the table load answer and the offset order check, drop or mis-key the table
decrypt, drop the loaded store, take the span from the wrong table entry, change
the allocation size and its line, drop the free and change its line, answer a
whole read with zero, start the sector count one entry low, hand the decryptor
an unmasked count and the wrong key, drop the sector cap and the two
last-sector masks, take a sector's stored size from the wrong table pair,
advance the output with the stored size, drop the decode-failure report, hand
the second unpacker a wrong extra word and drop the +0x150 latch.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_ESI)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x416AD0

RECORD_READ = 0x4154B0           # (context, buffer, size) + EBX handle, EDI position, ESI &bytes
DECRYPT = 0x4152D0               # EAX byte count, ECX key, EDX buffer
ALLOC = 0x413020                 # (size, source tag, line, flags), ret 0x10
FREE = 0x412650                  # (buffer, source tag, line, flags), ret 0x10
INFLATE = 0x415240               # (dst, src, src size), ret 0xc
UNPACK = 0x41E720                # (dst, &limit, src, size, extra), ret 0x14
COPY = 0x41D2A0                  # (dst, src, size), ret 0xc
REPORT = 0x41CAF0                # six words, ret 0x18
SET_ERROR = 0x41C340             # (code), ret 4

SOURCE_TAG = 0x6CF084
ALLOC_LINE = 0x382
FREE_LINE = 0x3EF
DECODE_FAIL = 0x85100083
BAD_ARGUMENT = 0x57

F_LIST = 0x114                   # the archive list
F_HEADER = 0x118                 # the entry header
F_KEY = 0x11C                    # the decrypt key base
F_COUNT = 0x128                  # the sector table count
F_TABLE = 0x12C                  # the sector table
F_LOADED = 0x130                 # the table is loaded
F_CHECK = 0x14C                  # the checksum state
F_LATCH = 0x150                  # the kind 0x200 latch
L_CONTEXT = 0x8
L_HANDLE = 0x10C
L_SECTOR = 0x124
L_RECORD = 0x144
H_OFFSET = 0x0
H_MASK = 0x8
H_FLAGS = 0xC

BUF = 0x800                      # the caller's buffer and the scratch buffer
LIST_BLOCK = 0x200
LIMIT = 400_000

MUTATIONS = (
    "align_test_inverted",       # an aligned position reports the error
    "zero_length_dropped",       # 0 bytes runs on
    "loaded_guard_dropped",      # a loaded table is loaded again
    "load_answer_dropped",       # a table load that failed runs on
    "table_order_dropped",       # a table whose offsets go down runs on
    "table_decrypt_dropped",     # the encrypted table is not decrypted
    "table_key_wrong",           # the table decrypt uses the key base
    "loaded_store_dropped",      # +0x130 keeps its value
    "span_entry_wrong",          # the span starts at the end entry
    "alloc_size_wrong",          # the scratch is sized without its +4
    "alloc_line_wrong",          # the scratch is charged to the next line
    "free_dropped",              # the scratch is not freed
    "free_line_wrong",           # the free is charged to the next line
    "whole_read_zero",           # a read that arrived whole answers 0
    "count_start_low",           # the sector count starts one entry low
    "decrypt_count_unmasked",    # the decryptor gets the unmasked count
    "decrypt_key_wrong",         # every sector decrypts with the key base
    "sector_cap_dropped",        # a plain encrypted sector is not cut to the size
    "decrypt_mask_dropped",      # the last-sector mask of the decrypt loop
    "last_mask_dropped",         # the last-sector mask of the unpack loop
    "stored_size_wrong",         # a sector's stored size reads the wrong pair
    "output_advance_wrong",      # the output moves by the stored size
    "report_dropped",            # a failed unpack is not reported
    "unpack_context_wrong",      # the second unpacker gets the other context
    "latch_store_dropped",       # +0x150 keeps its value
)

Case = namedtuple("Case", "sect pos length handle hbase hmask hflags key lctx "
                          "lrec count table loaded load_answer got unpack_answer "
                          "check latch")

DEFAULTS = {"sect": 0x20, "pos": 0, "length": 0x40, "handle": 0x1234,
            "hbase": 0x4000, "hmask": 0, "hflags": 0x100, "key": 0x77,
            "lctx": 0x5A5A, "lrec": 0xA5A5, "count": 3,
            "table": (0, 0x18, 0x30, 0x48), "loaded": 1, "load_answer": 1,
            "got": 0x48, "unpack_answer": 1, "check": 0, "latch": 0}


def make(**overrides):
    """One case from the defaults, with the listed fields replaced."""
    values = dict(DEFAULTS)
    values.update(overrides)
    return Case(**values)


def masked(value):
    return value & 0xFFFFFFFF


def pattern(base, count):
    """The bytes the read, inflate and unpack stand-ins write."""
    return bytes(((base + 13 * index + 7) & 0xFF) for index in range(count))


def decrypt_word(key, index):
    """One dword the decryptor stand-in writes."""
    return masked(key + 0x9E3779B1 * (index + 1))


def blob(values):
    return b"".join(value.to_bytes(4, "little") for value in values)


class Rig:
    """Runs one case against the real code with the callees recorded."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        machine.hook(RECORD_READ, self.on_read, 4)
        machine.hook(DECRYPT, self.on_decrypt, 0)
        machine.hook(ALLOC, self.on_alloc, 4)
        machine.hook(FREE, self.on_free, 4)
        machine.hook(INFLATE, self.on_inflate, 3)
        machine.hook(UNPACK, self.on_unpack, 5)
        machine.hook(COPY, self.on_copy, 3)
        machine.hook(REPORT, self.on_report, 6)
        machine.hook(SET_ERROR, self.on_error, 1)
        self.case = None
        self.bases = []
        self.table_address = 0
        self.dst_address = 0

    def ref(self, address):
        """The name and offset of one of the blocks the case owns."""
        for base, name in self.bases:
            if base <= address < base + BUF:
                return f"{name}+{address - base:x}"
        return f"raw+{address:x}"

    def on_read(self, current):
        buffer = current.arg(1)
        size = current.arg(2)
        handle = current.mu.reg_read(UC_X86_REG_EBX)
        position = current.mu.reg_read(UC_X86_REG_EDI)
        slot = current.mu.reg_read(UC_X86_REG_ESI)
        table = buffer == self.table_address
        if table:
            arrived = 4 * self.case.count + 4
            for index, dword in enumerate(self.case.table):
                current.w32(buffer + 4 * index, dword)
        else:
            arrived = self.case.got
            current.mu.mem_write(buffer, pattern(position, arrived)[:size])
        current.w32(slot, arrived)
        self.events.append(("read", "table" if table else "data", handle, position,
                            self.ref(current.arg(0)), self.ref(buffer), size,
                            self.ref(current.arg(3)), arrived))
        return self.case.load_answer if table else 1

    def on_decrypt(self, current):
        count = current.mu.reg_read(UC_X86_REG_EAX)
        key = current.mu.reg_read(UC_X86_REG_ECX)
        buffer = current.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("decrypt", count, key, self.ref(buffer)))
        for index in range(count // 4):
            current.w32(buffer + 4 * index, decrypt_word(key, index))
        return 0

    def on_alloc(self, current):
        address = self.machine.alloc(BUF)
        self.bases.append((address, "work"))
        self.events.append(("alloc", current.arg(0), current.arg(1),
                            current.arg(2), current.arg(3)))
        return address

    def on_free(self, current):
        self.events.append(("free", self.ref(current.arg(0)), current.arg(1),
                            current.arg(2), current.arg(3)))
        return 1

    def on_inflate(self, current):
        dst, src, size = current.arg(0), current.arg(1), current.arg(2)
        self.events.append(("inflate", self.ref(dst), self.ref(src), size))
        current.mu.mem_write(dst, pattern(size, size))
        return 1

    def on_unpack(self, current):
        dst, limit, src, size, extra = (current.arg(index) for index in range(5))
        self.events.append(("unpack", self.ref(dst), size, self.ref(src),
                            current.r32(limit), self.ref(extra)))
        current.mu.mem_write(dst, pattern(size, size))
        return self.case.unpack_answer

    def on_copy(self, current):
        dst, src, size = current.arg(0), current.arg(1), current.arg(2)
        self.events.append(("copy", self.ref(dst), self.ref(src), size))
        current.mu.mem_write(dst, bytes(current.mu.mem_read(src, size)))
        return 0

    def on_report(self, current):
        self.events.append(("report", current.arg(0), self.ref(current.arg(1)),
                            current.arg(2), current.arg(3), current.arg(4),
                            current.arg(5)))
        return 0

    def on_error(self, current):
        self.events.append(("error", current.arg(0)))
        return 0

    def run(self, case):
        machine = self.machine
        self.case = case
        self.events = []
        file_block = machine.alloc(0x200)
        list_block = machine.alloc(LIST_BLOCK)
        header = machine.alloc(0x40)
        self.table_address = machine.alloc(BUF)
        self.dst_address = machine.alloc(BUF)
        self.bases = [(self.dst_address, "dst"), (self.table_address, "table"),
                      (list_block, "l"), (header, "h")]
        for offset, value in ((F_LIST, list_block), (F_HEADER, header), (F_KEY, case.key),
                              (F_COUNT, case.count), (F_TABLE, self.table_address),
                              (F_LOADED, case.loaded), (F_CHECK, case.check),
                              (F_LATCH, case.latch)):
            machine.w32(file_block + offset, value)
        for offset, value in ((L_CONTEXT, case.lctx), (L_HANDLE, case.handle),
                              (L_SECTOR, case.sect), (L_RECORD, case.lrec)):
            machine.w32(list_block + offset, value)
        for offset, value in ((H_OFFSET, case.hbase), (H_MASK, case.hmask), (H_FLAGS, case.hflags)):
            machine.w32(header + offset, value)
        for index, dword in enumerate(case.table):
            machine.w32(self.table_address + 4 * index, dword)
        answer = machine.call(ADDR, file_block, case.pos, self.dst_address, case.length, limit=LIMIT)
        return (list(self.events), answer, machine.r32(file_block + F_LOADED),
                machine.r32(file_block + F_LATCH), machine.read(self.dst_address, BUF),
                machine.read(self.table_address, 4 * (case.count + 1)))


def sectors(table, index, mutation):
    """The size one sector is stored at: the gap between its two table entries."""
    if mutation == "stored_size_wrong":
        index -= 1
    return masked(table[index + 1] - table[index])


def model(case, mutation):
    """The calls, the answer and the state, from the case's inputs alone."""
    events = []
    sect, pos, length = case.sect, case.pos, case.length
    count, flags = case.count, case.hflags
    table = list(case.table)
    dst = bytearray(BUF)
    work = None
    loaded, latch = case.loaded, case.latch
    answer = length

    aligned = masked(masked(sect - 1) & pos) == 0
    if mutation == "align_test_inverted":
        aligned = not aligned
    if not aligned:
        events.append(("error", BAD_ARGUMENT))
        return finish(events, 0, loaded, latch, dst, table, count)
    if length == 0 and mutation != "zero_length_dropped":
        return finish(events, 0, loaded, latch, dst, table, count)

    guard = loaded if mutation != "loaded_guard_dropped" else 1
    if (flags & 0xFF00) != 0 and guard == 0:
        size = 4 * count + 4
        events.append(("read", "table", case.handle, case.hbase, "l+144", "table+0",
                       size, "l+8", size))
        if case.load_answer == 0 and mutation != "load_answer_dropped":
            return finish(events, 0, loaded, latch, dst, table, count)
        if (flags & 0x10000) != 0 and mutation != "table_decrypt_dropped":
            key = case.key if mutation == "table_key_wrong" else masked(case.key - 1)
            events.append(("decrypt", size, key, "table+0"))
            for index in range(size // 4):
                table[index] = decrypt_word(key, index)
        if mutation != "table_order_dropped" and any(table[i] > table[i + 1] for i in range(count)):
            return finish(events, 0, loaded, latch, dst, table, count)
        if mutation != "loaded_store_dropped":
            loaded = 1

    kind = flags & 0xFF00
    start, span = pos, length
    if kind != 0:
        low, high = pos // sect, (pos + length) // sect
        start = table[high] if mutation == "span_entry_wrong" else table[low]
        span = masked(table[high] - start)
        work = bytearray(BUF)
        size = span if mutation == "alloc_size_wrong" else masked(span + 4)
        line = ALLOC_LINE + 1 if mutation == "alloc_line_wrong" else ALLOC_LINE
        events.append(("alloc", size, SOURCE_TAG, line, 0))
    name = "work" if kind != 0 else "dst"
    arrived = case.got
    events.append(("read", "data", case.handle, masked(case.hbase + start), "l+144",
                   f"{name}+0", span, "l+8", arrived))
    target = work if kind != 0 else dst
    payload = pattern(masked(case.hbase + start), arrived)[:span]
    target[0:len(payload)] = payload

    if arrived >= span:
        answer = 0 if mutation == "whole_read_zero" else length
    elif (flags & 0xFF00) != 0:
        answer = 0
        index = pos // sect + (0 if mutation == "count_start_low" else 1)
        while index <= count:
            if arrived < masked(table[index] - start):
                break
            answer = masked(answer + sect)
            index += 1
    else:
        answer = arrived

    if (flags & 0x10000) != 0:
        index, done = pos // sect, 0
        left = (sect + answer - 1) // sect
        if index < count:
            while True:
                steps = left
                left = masked(left - 1)
                if steps == 0:
                    break
                if (flags & 0xFF00) != 0:
                    keep = sectors(table, index, mutation)
                else:
                    keep = masked(answer - done)
                    if keep > sect and mutation != "sector_cap_dropped":
                        keep = sect
                    if index == count - 1 and case.hmask != 0 and (case.hmask & (sect - 1)) != 0:
                        cut = case.hmask & (sect - 1)
                        if mutation != "decrypt_mask_dropped" and keep >= cut:
                            keep = cut
                words = masked(keep & ~3) if mutation != "decrypt_count_unmasked" else keep
                key = case.key if mutation == "decrypt_key_wrong" else masked(case.key + index)
                events.append(("decrypt", words, key, f"{name}+{done:x}"))
                for word in range(words // 4):
                    at = done + 4 * word
                    packed = decrypt_word(key, word).to_bytes(4, "little")
                    if name == "work":
                        work[at:at + 4] = packed
                    else:
                        dst[at:at + 4] = packed
                done = masked(done + keep)
                index += 1
                if index >= count:
                    break

    if (flags & 0xFF00) != 0:
        index, out, stored = pos // sect, 0, 0
        left = (sect + answer - 1) // sect
        if index < count:
            while True:
                steps = left
                left = masked(left - 1)
                if steps == 0:
                    break
                size = sectors(table, index, mutation)
                if index == count - 1:
                    cut = case.hmask & (sect - 1)
                    keep = sect if case.hmask != 0 and cut == 0 else cut
                else:
                    keep = sect
                if mutation == "last_mask_dropped" and index == count - 1:
                    keep = sect
                if keep <= size:
                    if name != "dst":
                        events.append(("copy", f"dst+{out:x}", f"work+{stored:x}", keep))
                        dst[out:out + keep] = work[stored:stored + keep]
                else:
                    mode = flags & 0xFF00
                    if mode == 0x100:
                        events.append(("inflate", f"dst+{out:x}", f"work+{stored:x}", size))
                        dst[out:out + size] = pattern(size, size)
                    elif mode == 0x200:
                        if case.check != 0 and case.latch != 1 and (work[stored] & 0xC0) != 0:
                            latch = 1 if mutation != "latch_store_dropped" else case.latch
                        context = "l+144" if mutation == "unpack_context_wrong" else "l+8"
                        events.append(("unpack", f"dst+{out:x}", size, f"work+{stored:x}",
                                       keep, context))
                        if case.unpack_answer == 0 and mutation != "report_dropped":
                            events.append(("report", DECODE_FAIL, "l+8", masked(-4), 0, 0, 1))
                        dst[out:out + size] = pattern(size, size)
                out = masked(out + (stored if mutation == "output_advance_wrong" else keep))
                stored = masked(stored + size)
                index += 1
                if index >= count:
                    break

    if name != "dst" and mutation != "free_dropped":
        line = FREE_LINE - 1 if mutation == "free_line_wrong" else FREE_LINE
        events.append(("free", "work+0", SOURCE_TAG, line, 0))
    return finish(events, answer, loaded, latch, dst, table, count)


def finish(events, answer, loaded, latch, dst, table, count):
    return events, masked(answer), loaded, latch, bytes(dst), blob(table[:count + 1])


LABELS = ("call log", "answer", "+0x130", "+0x150", "buffer", "table")


def compare(number, case, got, want):
    """got is what the real code did, want the model's."""
    for label, seen, expected in zip(LABELS, got, want):
        if seen != expected:
            raise SystemExit(f"case {number}: {label} {seen}, want {expected}")


def fixed_cases():
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    return [
        make(pos=0x30, hflags=0),                              # off the sector grid
        make(length=0),                                         # 0 bytes
        make(length=0x20, got=0x20),                            # a plain read that arrived whole
        make(length=0x40, got=0x10),                            # a plain read that came back short
        make(loaded=0, length=0x40),                            # the table loads on this read
        make(loaded=0, load_answer=0),                          # the table load failed
        make(loaded=0, table=(0, 0x30, 0x18, 0x48)),            # the offsets go down
        make(loaded=0, hflags=0x10100, table=(0, 0x18, 0x30, 0x48)),   # an encrypted table
        make(hflags=0x10000, length=0x50, got=0x50, hmask=0x1E,
             count=2, table=(0, 0x20, 0x40)),                   # an encrypted plain file
        make(hflags=0x10200, length=0x20, got=0x30, check=1, key=0x100,
             unpack_answer=0, table=(0, 0x08, 0x20), count=2),  # kind 0x200, stored small
        make(hflags=0x100, length=0x20, got=0x30,
             table=(0, 0x08, 0x20), count=2),                   # kind 0x100, stored small
        make(hflags=0x200, length=0x30, got=0x30, hmask=0x06,
             table=(0, 0x08, 0x20), count=2),                   # the last sector cut by the mask
        make(length=0x60, got=0x20, table=(0, 0x18, 0x30, 0x48)),   # a short compressed read
    ]


SECTORS = (4, 8, 0x10, 0x20, 0x40)
KINDS = (0, 0x100, 0x200, 0x10000, 0x10100, 0x10200)


def random_cases(rng, n):
    """Random sector sizes, tables, flags and answers."""
    cases = []
    for _ in range(n):
        sect = rng.choice(SECTORS)
        count = rng.randrange(1, 7)
        first = rng.randrange(0, count)
        hflags = rng.choice(KINDS)
        length = rng.randrange(0, (count - first) * sect + 1)
        table = [0]
        for _ in range(count):
            table.append(masked(table[-1] + rng.randrange(0, sect + 1)))
        cases.append(make(
            sect=sect, pos=first * sect + (sect // 2 if rng.random() < 0.06 else 0),
            length=length, handle=rng.getrandbits(32), hbase=rng.getrandbits(16),
            hmask=rng.choice((0, 0, rng.getrandbits(6))), hflags=hflags,
            key=rng.getrandbits(32), lctx=rng.getrandbits(32), lrec=rng.getrandbits(32),
            count=count, table=tuple(table),
            loaded=1 if hflags & 0x10000 else rng.randrange(2),
            load_answer=0 if rng.random() < 0.15 else 1,
            got=rng.randrange(0, 2 * sect + 1), unpack_answer=rng.randrange(2),
            check=rng.randrange(2), latch=rng.randrange(2)))
    return cases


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
    rng = random.Random(args.seed)
    fixed = fixed_cases()
    cases = fixed + random_cases(rng, args.count - len(fixed))

    def check(number, case, mutation):
        want = model(case, mutation)
        got = rig.run(case)
        compare(number, case, got, want)

    for number, case in enumerate(cases):
        check(number, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (sfile_sector_read)")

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