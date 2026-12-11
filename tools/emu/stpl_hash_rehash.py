# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_006101B0 of game.exe 1.14d, the hash-table rehash pass, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python stpl_hash_rehash.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_006101B0

`FUN_006101B0` (`0x6101b0..0x610372`) takes the table object in `ECX` and ends on
a bare `RET`, so it reads no stack word. `DumpBytes 0x6101b0 0x610373 0x1c3` on
2026-12-11; `game-ranges.tsv` lists the three blocks `0x6101b0-0x610207`,
`0x610210-0x6102cc` and `0x6102d0-0x610372`, and the export's 440-byte size
(`game-functions.tsv`) stops at `0x610368` inside the last block. `XrefsTo
0x6101b0` on 2026-12-11 lists one call, `FUN_00610840` at `0x6108c1`;
`game-calls.tsv` lists the two callees `FUN_0060e820` and `FUN_0060f9d0`. The
caller is the grow check of `FUN_00610be0` (`stpl_hash_insert`): it counts the
chain of the bucket the new hash lands in, and past thirteen collisions it
zeroes the counter and calls this pass. `FUN_006108d0` carries the same body
with `CALL 0x0060ecb0` in place of `0x0060e820` and is the check `FUN_00610ca0`
calls; it is not covered here.

The table: `[ECX+0x24]` is the bucket mask, `[ECX+0x1c]` the bucket array, and
the twelve-byte descriptor at `+0x14` holds `+0` capacity, `+4` count, `+8`
array and `+0xc` stride (`FUN_0060f9d0` reads it that way). A bucket is a list
header `{4, terminator.prev_link, terminator.next_node}` whose terminator link
sits at bucket `+4`, and a node's embedded link at `+4` holds its previous
link and its next node, the negative encoding being the complement of the
terminator link (`h-lists.md`, `FUN_0060e820`). So `[bucket+8]` is the first
node, signed-positive while the bucket is non-empty.

    006101bb  MOV EDI,[EBX+0x24]      ; n = mask + 1
    006101c3  ADD EDI,1
    006101c6  LEA EAX,[EDI+EDI]       ; 2n, the grow target and the new mask + 1
    006101ce  LEA ECX,[EBP-0x1c]
    006101e1  CALL 0x0060e820         ; the local header is emptied first

The phases:

`0x610203..0x61027e` walks the `n` old buckets at `[this+0x1c] + 12*j`. While
`[bucket+8]` is signed-positive it takes the node's link at `node + [bucket+0]`,
unlinks it with the shared idiom, and appends it at the tail of the local list
at `[EBP-0x1c]`. The unlink moves `[bucket+8]` on to the next node, or to the
complement of the terminator once the bucket is empty, so one offset is drained
node by node and the walk only advances when the bucket reads non-positive.
The `JMP 0x610210` back edge that a probe once reported as a loop is that
retry: a bucket whose first node has a zero previous link never becomes empty
and spins, but a list built by this cluster's insert and unlink always has one.

`0x610283..0x6102c8` calls `FUN_0060f9d0` on the descriptor at `+0x14` with
`2n`: the list grower of `stpl_list_grow_thunk` rounds the request to its
stride, resizes, initialises the records from the old count to `2n` with
`{0xdddddddd, rec+4, ~(rec+4)}` and stores `2n` as the count. Then each of the
`2n` records whose first dword is not 4 is emptied with `FUN_0060e820` and
rewritten `{4, rec+4, ~(rec+4)}`; the old records already read 4 after the
drain and are left alone. `[ECX+0x24]` becomes `2n-1`.

`0x6102d0..0x61032f` drains the local list again: while `[EBP-0x14]` (the
header's next node) is signed-positive it masks the node's hash `[node]` with
the new mask, selects `[this+0x1c] + 12*(hash & (2n-1))`, unlinks the node from
the local list and appends it at the tail of that bucket. The unlink moves the
header's next node on, so the loop ends on the complement of the terminator and
every node lands in its new bucket in list order.

`0x610331..0x610372` empties the local header once more and restores its
terminator `{T, ~T}`, then returns `EAX = ~(EBP-0x18)`; `ECX` and `EDX` hold
`EBP-0x18` there. The frame it leaves: `[EBP-0x1c]` 4, `[EBP-0x18]` and
`[EBP-0x14]` the restored terminator, `[EBP-0x10]` `2n` until the redistribution
overwrites it with the last node it moved, `[EBP-0xc]` 0, `[EBP-0x8]` the
object, `[EBP-0x4]` `12n`.

The oracle runs the real bytes. `FUN_0060e820` and `FUN_0060f9d0` are stand-ins:
the first implements the same drain loop, the second grows the descriptor in
place (the realloc-returns-the-same-pointer path) or, in the moving cases,
initialises a fresh array the way `FUN_0060f390`'s allocation fallback does.
The grower's own resize, the allocator, and a realloc that moves are outside
these cases. A case builds a table of 0 to 4 buckets whose nodes carry the
hashes of the tuple, runs the entry, and compares the whole 0x1000-byte arena
(buckets, both arrays, nodes and guard dwords), the 0x40-byte stack window
under the entry ESP (the grower's pushed word and return word, the saved
registers, every frame word and the last CALL's return word), the registers
the entry leaves and the call log: the grow call with its descriptor and
target, and every `FUN_0060e820` call, which names the records phase 3
reinitialises and the two local-header calls.

`--mutation-check` plants one defect at a time in the model: the drain
(`phase2_stops_after_one`, `phase2_offset_step_is_four`, `next_back_not_written`),
the local order (`drain_appends_at_head`), the growth
(`grow_not_called`, `grow_target_is_n`, `new_records_keep_marker`,
`new_records_link_to_self`), the new mask and bucket choice
(`mask_not_written`, `mask_stays_old`, `count_word_not_updated`,
`hash_shifted`, `bucket_constant`), the unlink target
(`unlink_target_uses_next_node`) and the frame
(`target_word_not_written`, `offset_word_not_written`, `this_word_not_written`,
`index_word_is_n`, `last_node_not_tracked`).

`d2d` has no counterpart of this pass (not compared).
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x6101B0
NAME = "stpl_hash_rehash"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_LEN = 0x1C3                 # 0x6101b0..0x610372, the RET included
STOCK_SHA256 = "d439e497edcbeaf7f43560fd99534a4d2c86eade2d3df6b6f870af495117f854"
UNLINK_ALL = 0x60E820             # the list drain, a bare RET
GROW = 0x60F9D0                   # the list grower, RET 0x4
M = 0xFFFFFFFF
CALL_LIMIT = 200000
STEP_LIMIT = 20000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4           # the entry has no stack word
EBP = ENTRY_ESP - 4
LOCAL = EBP - 0x1C                # the local header H
TERMINATOR = LOCAL + 4            # its terminator link, T = H + 4
TARGET_WORD = EBP - 0x10          # 2n, then the last node the redistribution moved
INDEX_WORD = EBP - 0xC            # j, then the phase-3 countdown
THIS_WORD = EBP - 0x8             # the object
OFFSET_WORD = EBP - 0x4           # the bucket offset, 12n at the end
STACK_LO = ENTRY_ESP - 0x38
STACK_WINDOW = 0x40               # [E0-0x38, E0+0x8): the grower's pushed word and
                                  # return word, the three pushes, the frame,
                                  # the last CALL's return word, EBP and RET_MAGIC
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp")

ARENA = 0x24000000
ARENA_SIZE = 0x1000
THIS = ARENA + 0x000              # the table object, 0x30 bytes
OLD = ARENA + 0x100               # the bucket array, 0x100 bytes
NEW = ARENA + 0x200               # the array the moving grower hands over
NODES = ARENA + 0x300             # 16 nodes of 0x20 bytes
NODE_SIZE = 0x20
MAX_NODES = 16
TABLE_SIZE = 0x30
MARKER = 0xDDDDDDDD               # the tag FUN_0060f9d0 writes in the new records


def pattern(size, seed):
    """A deterministic dword pattern: the guard words and the unread fields."""
    out = bytearray()
    value = (seed * 0x9E3779B1 + 0x5EED0000) & M
    for _ in range(size // 4):
        value = (value * 1664525 + 1013904223) & M
        out += struct.pack("<I", value)
    return bytes(out)


class Boundary(Exception):
    """An address outside the image the model reads or writes."""


class Mem:
    """A dword image of one region, with bounds checking."""

    def __init__(self, data, base):
        self.data = bytearray(data)
        self.base = base
        self.end = base + len(data)

    def r32(self, address):
        if not self.base <= address <= self.end - 4:
            raise Boundary(f"read 0x{address:08x} outside 0x{self.base:08x}")
        return struct.unpack_from("<I", self.data, address - self.base)[0]

    def w32(self, address, value):
        if not self.base <= address <= self.end - 4:
            raise Boundary(f"write 0x{address:08x} outside 0x{self.base:08x}")
        struct.pack_into("<I", self.data, address - self.base, value & M)


class Runaway(Exception):
    """A model loop that did not terminate."""


class Steps:
    def __init__(self):
        self.count = 0

    def tick(self):
        self.count += 1
        if self.count > STEP_LIMIT:
            raise Runaway("model loop did not terminate")


def drain(read, write, header, steps=None):
    """FUN_0060e820: unlink the signed-positive head while one is there."""
    while True:
        if steps:
            steps.tick()
        node = read(header + 8)
        if node == 0 or node & 0x80000000:
            return
        link = (read(header) + node) & M
        previous = read(link)
        if previous == 0:
            raise Boundary("unlink_all met a node whose link has no previous link")
        following = read(link + 4)
        if following & 0x80000000:
            target = (~following) & M
        else:
            target = (following + link - read(previous + 4)) & M
        write(target, previous)
        write(previous + 4, following)
        write(link, 0)
        write(link + 4, 0)


def unlink(read, write, link, mutation=None):
    """The shared unlink: 0x61023c..0x610253 and its copies."""
    previous = read(link)
    if previous == 0 or mutation == "unlink_skipped":
        return
    following = read(link + 4)
    if following & 0x80000000:
        target = (~following) & M
    elif mutation == "unlink_target_uses_next_node":
        target = following
    else:
        target = (following + link - read(previous + 4)) & M
    write(target, previous)
    if mutation != "next_back_not_written":
        write(previous + 4, following)
    write(link, 0)
    write(link + 4, 0)


def append(read, write, terminator, node, mutation=None):
    """Insert the node's link at the tail: link.prev = T[0], link.next = [T[0]+4]."""
    link = node + 4
    if mutation == "drain_appends_at_head":
        write(link, terminator)
        write(link + 4, read(terminator + 4))
        write(terminator + 4, node)
        return
    tail = read(terminator)
    write(link, tail)
    write(link + 4, read(tail + 4))
    write(tail + 4, node)
    write(terminator, link)


def build_case(seed, spec):
    """A table of ``n`` buckets, the nodes their chains hold and the table fields."""
    n = spec["n"]
    sizes = spec["sizes"]
    hashes = spec["hashes"]
    capacity = spec["capacity"]
    stride = spec.get("stride", 0x10)
    mode = spec.get("mode", "place")
    image = Mem(pattern(ARENA_SIZE, seed), ARENA)
    total = sum(sizes)
    if total > MAX_NODES or len(hashes) < total:
        raise SystemExit(f"case {seed}: {total} nodes for {len(hashes)} hashes")
    nodes = [NODES + NODE_SIZE * index for index in range(total)]
    position = 0
    for bucket_index in range(n):
        bucket = OLD + 12 * bucket_index
        terminator = bucket + 4
        members = nodes[position:position + sizes[bucket_index]]
        position += len(members)
        image.w32(bucket, 4)
        image.w32(terminator, members[-1] + 4 if members else terminator)
        image.w32(terminator + 4, members[0] if members else (~terminator) & M)
        for index, node in enumerate(members):
            previous = members[index - 1] + 4 if index else terminator
            following = members[index + 1] if index + 1 < len(members) else (~terminator) & M
            image.w32(node, hashes[position - len(members) + index])
            image.w32(node + 4, previous)
            image.w32(node + 8, following)
    image.w32(THIS + 0x10, 7)                      # the collision counter, not read here
    image.w32(THIS + 0x14, capacity)
    image.w32(THIS + 0x18, n)
    image.w32(THIS + 0x1c, OLD)
    image.w32(THIS + 0x20, stride)
    image.w32(THIS + 0x24, (n - 1) & M)
    return {"seed": seed, "n": n, "sizes": sizes, "hashes": hashes,
            "capacity": capacity, "stride": stride, "mode": mode,
            "nodes": nodes, "image": bytes(image.data),
            "stack": pattern(STACK_WINDOW, (seed + 1) & 0x7F)}


FIXED = (
    # two buckets, three nodes; the new mask 3 sends them to three buckets
    dict(n=2, sizes=(2, 1), hashes=(3, 5, 2), capacity=2),
    # no node at all: the redistribution is skipped and the frame keeps 2n
    dict(n=2, sizes=(0, 0), hashes=(), capacity=2),
    # one bucket of three nodes; two collide under the new mask and keep their order
    dict(n=1, sizes=(3,), hashes=(3, 1, 2), capacity=1),
    # a mask of -1: no bucket, no record, no grow
    dict(n=0, sizes=(), hashes=(), capacity=0),
    # four buckets; the new mask 7 splits two of them
    dict(n=4, sizes=(2, 1, 1, 2), hashes=(1, 9, 6, 14, 3, 11), capacity=4),
    # three buckets with a collision in both the old and the new mask
    dict(n=3, sizes=(1, 2, 1), hashes=(5, 1, 9, 4), capacity=3),
    # the grower moves the array: the records are rebuilt at NEW
    dict(n=2, sizes=(1, 1), hashes=(3, 6), capacity=2, mode="move"),
    # the capacity already fits: the grower only initialises the new records
    dict(n=2, sizes=(2, 2), hashes=(2, 6, 3, 7), capacity=0x10),
    # a moving case with a collision, so the node order crosses the move
    dict(n=3, sizes=(2, 0, 2), hashes=(0, 2, 1, 5), capacity=3, mode="move"),
)


def fixed_cases():
    return tuple(build_case(index + 1, spec) for index, spec in enumerate(FIXED))


def make_case(rng, seed):
    n = rng.choice((0, 1, 2, 2, 3, 4))
    sizes = tuple(rng.choice((0, 0, 1, 2, 3)) for _ in range(n))
    total = sum(sizes)
    if total > MAX_NODES:
        sizes = tuple(0 for _ in range(n))
        total = 0
    hashes = tuple(rng.randrange(0, 0x20) for _ in range(total))
    capacity = rng.choice((n if n else 0, 0x10, max(n, 1)))
    mode = rng.choice(("place", "move"))
    return build_case(seed, dict(n=n, sizes=sizes, hashes=hashes,
                                 capacity=capacity, mode=mode))


def model(case, mutation=None):
    """What the entry should do, from the disassembly and the case only."""
    arena = Mem(case["image"], ARENA)
    stack = Mem(case["stack"], STACK_LO)
    steps = Steps()
    calls = []

    def read(address):
        return stack.r32(address) if STACK_LO <= address < STACK_LO + STACK_WINDOW \
            else arena.r32(address)

    def write(address, value):
        if STACK_LO <= address < STACK_LO + STACK_WINDOW:
            stack.w32(address, value)
        else:
            arena.w32(address, value)

    # the three pushes and the saved EBP, from emu.call's cleared registers
    for address in (ENTRY_ESP - 0x24, ENTRY_ESP - 0x28, ENTRY_ESP - 0x2c, ENTRY_ESP - 4):
        write(address, 0)
    write(ENTRY_ESP, emu.RET_MAGIC)                # the word emu.call leaves there

    n = (read(THIS + 0x24) + 1) & M
    target = (n + n) & M
    if mutation == "grow_target_is_n":
        target = n
    masked = (target - 1) & M if mutation != "mask_stays_old" else (n - 1) & M

    # 0x6101ce..0x6101fd: the local header, emptied, then initialised
    write(LOCAL, 0xDDDDDDDD)
    write(LOCAL + 4, LOCAL + 4)
    write(LOCAL + 8, (~(LOCAL + 4)) & M)
    if mutation != "phase1_not_called":
        calls.append(("unlink", LOCAL))
        drain(read, write, LOCAL, steps)
    write(LOCAL, 4)
    write(LOCAL + 4, LOCAL + 4)
    write(LOCAL + 8, (~(LOCAL + 4)) & M)
    if mutation != "target_word_not_written":
        write(TARGET_WORD, n + n)
    if mutation != "this_word_not_written":
        write(THIS_WORD, THIS)
    write(INDEX_WORD, 0)
    if n and mutation != "offset_word_not_written":
        write(OFFSET_WORD, 0)

    # 0x610203..0x61027e: drain every old bucket into the local list
    index = 0
    offset = 0
    while index < n:
        steps.tick()
        base = read(THIS + 0x1c)
        bucket = (base + offset) & M
        moved = 0
        while True:
            steps.tick()
            node = read(bucket + 8)
            if node == 0 or node & 0x80000000:
                break
            if mutation == "phase2_stops_after_one" and moved:
                break
            moved += 1
            link = (read(bucket) + node) & M
            unlink(read, write, link, mutation)
            append(read, write, TERMINATOR, node, mutation)
        index += 1
        write(INDEX_WORD, index)
        offset += 4 if mutation == "phase2_offset_step_is_four" else 12
        if mutation != "offset_word_not_written":
            write(OFFSET_WORD, offset)

    # 0x610283..0x6102c8: grow the array to 2n, then re-initialise its new records
    base = read(THIS + 0x1c)
    if mutation == "grow_not_called":
        pass
    else:
        capacity = read(THIS + 0x14)
        count = read(THIS + 0x18)
        calls.append(("grow", THIS + 0x14, target, capacity, count))
        if target > count:
            if target > capacity:
                stride = read(THIS + 0x20)
                capacity = ((target + stride - 1) // stride) * stride
            out = base if case["mode"] == "place" else NEW
            if out != base:
                for number in range(min(count, target)):
                    record = out + 12 * number
                    write(record, read(base + 12 * number))
                    write(record + 4, record + 4)
                    write(record + 8, (~(record + 4)) & M)
            for number in range(count, target):
                record = out + 12 * number
                write(record, MARKER)
                write(record + 4, record + 4)
                write(record + 8, (~(record + 4)) & M)
            write(THIS + 0x14, capacity)
            write(THIS + 0x18, target)
            write(THIS + 0x1c, out)
    base = read(THIS + 0x1c)
    if mutation == "mask_not_written":
        pass                                        # [this+0x24] keeps n-1
    elif mutation != "count_word_not_updated":
        write(THIS + 0x24, (target - 1) & M)
    number = 0
    while number < target:
        steps.tick()
        record = (base + 12 * number) & M
        if read(record) != 4:
            calls.append(("unlink", record))
            drain(read, write, record, steps)
            if mutation == "new_records_keep_marker":
                pass
            else:
                write(record, 4)
                write(record + 4, record if mutation == "new_records_link_to_self" else record + 4)
                write(record + 8, (~(record + 4)) & M)
        number += 1
    write(INDEX_WORD, 0)

    # 0x6102d0..0x61032f: move every local node into its new bucket
    last = read(TARGET_WORD)
    while True:
        steps.tick()
        node = read(LOCAL + 8)
        if node == 0 or node & 0x80000000:
            break
        hashed = read(node)
        if mutation == "hash_shifted":
            selection = (hashed >> 1) & M
        elif mutation == "bucket_constant":
            selection = 0
        else:
            selection = hashed
        bucket = (base + 12 * (selection & masked)) & M
        link = node + 4
        unlink(read, write, link)
        append(read, write, bucket + 4, node)
        last = node
    if mutation != "last_node_not_tracked":
        write(TARGET_WORD, last)
    if mutation == "index_word_is_n":
        write(INDEX_WORD, n)

    # 0x610331..0x610372: empty the local header and restore its terminator
    write(ENTRY_ESP - 0x30, 0x610339)              # the epilogue CALL's return word
    write(ENTRY_ESP - 0x34, 0x61028F)              # the grower CALL's return word
    calls.append(("unlink", LOCAL))
    drain(read, write, LOCAL, steps)
    previous = read(LOCAL + 4)
    if previous != 0:
        node = read(LOCAL + 8)
        if node & 0x80000000:
            target_link = (~node) & M
            write(target_link, previous)
            write(read(LOCAL + 4) + 4, read(LOCAL + 8))
        else:
            delta = ((LOCAL + 4) - read(previous + 4)) & M
            write((node + delta) & M, previous)
            write((node + delta + 4) & M, read(LOCAL + 8))
    return {"arena": bytes(arena.data), "stack": bytes(stack.data), "calls": calls,
            "eax": read(LOCAL + 8), "ecx": read(LOCAL + 4), "edx": read(LOCAL + 4),
            "ebx": 0, "esi": 0, "edi": 0, "ebp": 0,
            "esp": ENTRY_ESP + 4}


MUTATIONS = (
    "phase2_stops_after_one", "phase2_offset_step_is_four", "next_back_not_written",
    "drain_appends_at_head", "grow_not_called", "grow_target_is_n",
    "new_records_keep_marker", "new_records_link_to_self", "mask_not_written",
    "mask_stays_old", "count_word_not_updated", "hash_shifted", "bucket_constant",
    "unlink_target_uses_next_node", "target_word_not_written",
    "offset_word_not_written", "this_word_not_written", "index_word_is_n",
    "last_node_not_tracked",
)


def describe(key, got, want):
    if isinstance(got, (bytes, bytearray)) and isinstance(want, (bytes, bytearray)):
        if len(got) == len(want):
            for index in range(len(got)):
                if got[index] != want[index]:
                    return (f"{key}: first difference at +0x{index:x}: "
                            f"got=0x{got[index]:02x} want=0x{want[index]:02x}")
        return f"{key}: length got={len(got)} want={len(want)}"
    if isinstance(got, tuple) and isinstance(want, (tuple, list)):
        return f"{key}: got={got!r} want={want!r}"
    if isinstance(got, int) and isinstance(want, int):
        return f"{key}: got=0x{got:08x} want=0x{want:08x}"
    return f"{key}: got={got!r} want={want!r}"


class Rig:
    """One emulator with the drain and the grower hooked; each case refills the
    arena and the stack window."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        if hashlib.sha256(bytes(self.machine.read(FUNC, STOCK_LEN))).hexdigest() != STOCK_SHA256:
            raise SystemExit(f"0x{FUNC:08x} does not carry the bytes this oracle pins")
        self.seen = []
        self.mode = "place"
        self.machine.hook(UNLINK_ALL, self.unlink_all, 0)
        self.machine.hook(GROW, self.grow, 1)

    def unlink_all(self, machine):
        header = machine.mu.reg_read(UC_X86_REG_ECX)
        self.seen.append(("unlink", header))
        drain(machine.r32, machine.w32, header)
        return 0

    def grow(self, machine):
        descriptor = machine.mu.reg_read(UC_X86_REG_ECX)
        target = machine.arg(0)
        capacity = machine.r32(descriptor)
        count = machine.r32(descriptor + 4)
        base = machine.r32(descriptor + 8)
        stride = machine.r32(descriptor + 0xc)
        self.seen.append(("grow", descriptor, target, capacity, count))
        if target <= count:
            return 0
        if target > capacity:
            capacity = ((target + stride - 1) // stride) * stride
        out = base if self.mode == "place" else NEW
        if out != base:
            for number in range(min(count, target)):
                record = out + 12 * number
                machine.w32(record, machine.r32(base + 12 * number))
                machine.w32(record + 4, record + 4)
                machine.w32(record + 8, (~(record + 4)) & M)
        for number in range(count, target):
            record = out + 12 * number
            machine.w32(record, MARKER)
            machine.w32(record + 4, record + 4)
            machine.w32(record + 8, (~(record + 4)) & M)
        machine.w32(descriptor, capacity)
        machine.w32(descriptor + 4, target)
        machine.w32(descriptor + 8, out)
        return 0

    def run(self, case):
        machine = self.machine
        self.seen = []
        self.mode = case["mode"]
        machine.mu.mem_write(ARENA, case["image"])
        machine.mu.mem_write(STACK_LO, case["stack"])
        machine.call(FUNC, ecx=THIS, limit=CALL_LIMIT)
        result = {"arena": machine.read(ARENA, ARENA_SIZE),
                  "stack": bytes(machine.mu.mem_read(STACK_LO, STACK_WINDOW)),
                  "calls": list(self.seen),
                  "eip": machine.mu.reg_read(UC_X86_REG_EIP)}
        for name in REGISTERS:
            result[name] = machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper()))
        return result


def check(exe, seed, count, mutation=None):
    rig = Rig(exe)
    fixed = fixed_cases()
    rng = random.Random(seed)
    for number in range(1, count + 1):
        case = fixed[number - 1] if number <= len(fixed) else make_case(rng, number)
        got = rig.run(case)
        try:
            want = model(case, mutation)
        except Runaway as reason:
            return f"model runaway: {reason}"
        except Boundary as reason:
            return f"model boundary: {reason}"
        for key in ("calls", "arena", "stack", "eax", "ebx", "ecx", "edx",
                    "esi", "edi", "ebp", "esp"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case['seed']:02x} "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.exe is None:
        parser.error("--exe is required")
    if args.count < 0:
        parser.error("--count must not be negative")
    exe = Path(args.exe)
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not the game.exe 1.14d this oracle reads")
    if args.mutation_check:
        for mutation in MUTATIONS:
            found = check(exe, args.seed, max(args.count, 12), mutation)
            if found is None:
                print(f"FAIL mutation {mutation} not caught")
                return 1
            print(f"caught {mutation}: {found}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x} {NAME}")
        return 0
    found = check(exe, args.seed, args.count)
    if found is not None:
        print(found)
        return 1
    fixed = len(fixed_cases())
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} "
          f"({min(fixed, args.count)} of them fixed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
