# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x41ef20 weight forest build of game.exe 1.14d against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python weight_forest_build.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041ef20

`FUN_0041ef20` (1070 bytes, 0x41ef20..0x41f34d, RET 0x4) is a thiscall
on an SLog record: ECX carries the record and the one stack word carries
the selector, read as `MOVZX EAX,byte [EBP+0x8]` — the low byte of the
stack word itself. That byte picks an entry of a static table at
0x6cf3a0 (256 entries, stride 0x102, the leading 0x100 bytes of an entry
being the weights). The two callers push a byte value, so the low byte
of the word is the byte they mean.

The record holds 515 nodes of 0x18 bytes from +0x8, a bump counter at
+0x3068, a free list behind +0x3058, an S list behind +0x3054 with its
bias at +0x3050, a chain tail at +0x3060 and a chain head at +0x3064,
and a 0x408 byte buffer at +0x306c. A node carries prev at +0, next at
+4, the weight index at +8, the weight at +0xc and two child words at
+0x10 and +0x14.

Four phases run per call. Phase 0 drains the +0x3064 chain into the S
list. The CRT memset wrapper at 0x41d300 clears the 0x408 byte buffer.
Phase 1 walks the 0x100 weights, takes a node from the free list or the
bump arena, links it at the chain tail, stores it in the buffer slot of
its index and, while its weight is below the running maximum, unlinks it
and re-inserts it before the first chain node whose weight reaches it.
Phase 2 runs the same acquire for the two indices 0x100 and 0x101 and
links those nodes at the chain head. Phase 3 walks the chain two nodes
at a time, takes a node per pair, sums the two weights, stores the pair
as the children and re-inserts the sum before the first node that
reaches it, until the walk runs into a negative next word.

The exit flag at +0x4 is written to 1 on every return. On the
combine-and-exit path the function returns EAX, the node it has just
built: its 0x41f31b exit sets the flag and returns without copying ESI
(the next link loaded at 0x41f2fb) into EAX. The other exit hands back
the negative next word the walk stopped on.

Callers: two references. XrefsTo (2026-12-12):
`0041f78b -> 0041ef20 [UNCONDITIONAL_CALL]  in FUN_0041f740`
`0041f85b -> 0041ef20 [UNCONDITIONAL_CALL]  in FUN_0041f850`

Provenance: disassembled 2026-12-12 with Ghidra headless (`Disasm
0x41ef20 0x41f360`, `XrefsTo 0x41ef20`, `Disasm 0x41f740 0x41f870`,
`Disasm 0x41d300 0x41d330`). The slices:

    0041f77f  MOVZX EBX,AL / PUSH EBX        ; the caller's selector byte
    0041f854  MOV EBX,[EBP+0x14] / PUSH EBX  ; the other caller's selector
    0041efb2  MOVZX EAX,byte [EBP+0x8]       ; the table selector byte
    0041efb8  IMUL EAX,EAX,0x102             ; the entry stride
    0041efbe  LEA ECX,[EAX+0x6cf3a0]         ; the table entry
    0041f06e  CMP ECX,[EBP-0xc] / JC         ; the weight below the maximum
    0041f085  CMP dword [EDX+0xc],ECX / JNC  ; the chain node reaching it
    0041f27b  ADD EDX,[ESI+0xc]              ; the pair sum
    0041f33b  MOV EDX,[EBP-4] / MOV dword [EDX+0x4],0x1 / RET 0x4 ; flag store at 0x41f340
"""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x41EF20
END = 0x41F34E
NAME = "weight_forest_build"
CALL_LIMIT = 2_000_000
M32 = 0xFFFFFFFF

# the record the drivers hand to the function (FUN_0041f980 allocates
# 0x3488 bytes and runs the record initialiser FUN_0041f4a0 on it)
RECORD_SIZE = 0x3488
FLAG_OFF = 0x4              # the exit flag the initialiser writes 1 to
ARENA_OFF = 0x8             # node k sits at record + 0x8 + k * 0x18
NODE_STRIDE = 0x18
BIAS_OFF = 0x3050           # the S list bias
SLIST_OFF = 0x3054          # the S list head word
SLIST_NEXT_OFF = 0x3058     # the S list next word, the free list head
BIAS2_OFF = 0x305C          # the chain head bias
TAIL_OFF = 0x3060           # the chain tail word
HEAD_OFF = 0x3064           # the chain head word
BUMP_OFF = 0x3068           # the arena bump counter
BUFFER_OFF = 0x306C         # 0x408 bytes of node pointers
BUFFER_SIZE = 0x408

TABLE_VA = 0x6CF3A0         # 256 entries of stride 0x102
TABLE_FILE_OFF = TABLE_VA - 0x400000
ENTRY_STRIDE = 0x102
WEIGHT_COUNT = 0x100
PHASE2_FIRST = 0x100
PHASE2_STOP = 0x102

MEMSET_WRAP = 0x41D300      # (dest, count) -> dest, RET 8
WALK_CAP = 4096             # a chain walk past this many nodes is a defect

STOCK = bytes.fromhex(
        "558bec83ec1053568bd957895dfc8bff"
    "8b836430000085c07e678b3085f67429"
    "8b500485d27d04f7d2eb078bc82b4e04"
    "03d189328b088b5004895104c7000000"
    "0000c74004000000008d8b5430000089"
    "088b51048950048b510485d28bb35030"
    "00007d09f7d28902894104eba385f67d"
    "078b398bf12b770403d68902894104eb"
    "8f68080400008db36c30000056e84ee3"
    "ffff0fb6450833ff69c0020100008d88"
    "a0f36c00897df4897df88975f0894d08"
    "8b5508803c3a000f84050100008b8358"
    "30000085c07e0275168b8b683000008d"
    "044983c1018d44c308898b6830000085"
    "c08bc875068d8b603000008339007430"
    "8b710485f67d04f7d6eb0c8b398bd12b"
    "57048b7df803f28b1189168b118b7104"
    "897204c70100000000c7410400000000"
    "8b936030000089118b72048971048942"
    "048b5508898b603000008b4df033f689"
    "701089701489018978080fb60c3a3b4d"
    "f489480c7205894df4eb678b93643000"
    "003bd67e10394a0c730d8b52043bd67e"
    "0475f2eb0233d28b3885ff74298b7004"
    "85f67d04f7d6eb078bc82b4f0403f189"
    "3e8b088b7004897104c70000000000c7"
    "40040000000085d275068d9360300000"
    "8b0a8b7df889088b7104897004894104"
    "89028345f00483c70181ff0001000089"
    "7df80f8cd8feffff81ff020100000f8d"
    "d10000008bd78d84936c300000894508"
    "8b835830000085c07e02751a8b8b6830"
    "00008d14498d44d30883c10185c0898b"
    "6830000074048bc8eb068d8b60300000"
    "8b3985ff74298b710485f67d04f7d6eb"
    "078bd12b570403f2893e8b118b710489"
    "7204c70100000000c74104000000008d"
    "936030000089118b72048971048b7204"
    "85f68bbb5c3000007d04f7d6eb1085ff"
    "7d0a8b1a8bfa2b7b048b5dfc03f7890e"
    "8942048b550833c98948108948148b4d"
    "f8890289480883c10183c20481f90201"
    "0000c7400c01000000894df88955080f"
    "8c3bffffff8bb36430000085f60f8e48"
    "0100008b460485c08945080f8e4a0100"
    "008b4dfc8b815830000085c07e027516"
    "8b91683000008d045283c2018d44c108"
    "89916830000085c074048bc8eb0681c1"
    "603000008b1985db74298b790485ff7d"
    "04f7d7eb078bd12b530403fa891f8b11"
    "8b7904897a04c70100000000c7410400"
    "0000008b7dfc8b976030000089118b5a"
    "04895904894204898f603000008b4d08"
    "33db8958148958108b510c03560c8970"
    "1489500c8946108941108b500c3b55f4"
    "72058955f4eb648b49043bcb7e128bff"
    "39510c730d8b49043bcb7e0475f2eb02"
    "33c98b383bfb74218b70043bf37d04f7"
    "d6eb078bd02b570403f2893e8b108b70"
    "0489720489188958043bcb75098b4dfc"
    "81c1603000008b118b7dfc89108b7204"
    "89700489420489018b4d088b71043bf3"
    "7e190f85dbfeffff8b45fc5f5ec74004"
    "010000005b8be55dc20400c747040100"
    "00005f5e5b8be55dc204005f5ec74304"
    "010000005b8be55dc204008b55fc5f5e"
    "c74204010000005b8be55dc20400"
)
assert len(STOCK) == END - FUNC


def wrap(v):
    return v & M32


def signed(v):
    v &= M32
    return v - 0x100000000 if v >= 0x80000000 else v


def load_table(exe):
    """The 256 table entries the selector byte indexes into."""
    data = Path(exe).read_bytes()
    return data[TABLE_FILE_OFF:TABLE_FILE_OFF + 256 * ENTRY_STRIDE]


def model(case, mutation=None, table=None):
    """Transcribe the function: the returned words and the record bytes."""
    record = case["R"]
    answers = []
    mem = bytearray(RECORD_SIZE)
    st = {"mx": 0}

    def put(off, value):
        index = off - record
        if not 0 <= index <= RECORD_SIZE - 4:
            raise AssertionError(f"write outside the record: {off:#x}")
        struct.pack_into("<I", mem, index, value & M32)

    def get(off):
        index = off - record
        if not 0 <= index <= RECORD_SIZE - 4:
            raise AssertionError(f"read outside the record: {off:#x}")
        return struct.unpack_from("<I", mem, index)[0]

    def zero_range(off, count):
        index = off - record
        if not 0 <= index + count <= RECORD_SIZE:
            raise AssertionError(f"clear outside the record: {off:#x}")
        mem[index:index + count] = b"\0" * count

    # the fields the record initialiser leaves behind
    put(record + FLAG_OFF, 1)
    put(record + SLIST_OFF, record + SLIST_OFF)
    put(record + SLIST_NEXT_OFF, wrap(~(record + SLIST_OFF)))
    put(record + BIAS_OFF, 0)
    put(record + TAIL_OFF, record + TAIL_OFF)
    put(record + HEAD_OFF, wrap(~(record + TAIL_OFF)))
    put(record + BIAS2_OFF, 0)
    put(record + BUMP_OFF, 0)
    if case["flag0"]:
        put(record + FLAG_OFF, 0)

    def unlink(node):
        prev = get(node)
        if prev == 0:
            return
        nxt = get(node + 4)
        if signed(nxt) >= 0:
            target = wrap(nxt + (node - get(prev + 4)))
        else:
            target = wrap(~nxt)
        put(target, prev)
        put(prev + 4, nxt)
        put(node, 0)
        put(node + 4, 0)

    def acquire():
        stride = 0x14 if mutation == "node_stride_20" else NODE_STRIDE
        free = get(record + SLIST_NEXT_OFF)
        if mutation == "bump_first":
            counter = get(record + BUMP_OFF)
            node = wrap(record + ARENA_OFF + counter * stride)
            put(record + BUMP_OFF, counter + 1)
        elif signed(free) > 0:
            node = free
        else:
            counter = get(record + BUMP_OFF)
            node = wrap(record + ARENA_OFF + counter * stride)
            put(record + BUMP_OFF, counter + 1)
        if node == 0:
            node = record + TAIL_OFF
        return node

    def set_flag(value):
        if mutation == "phase3_exit_flag_skip":
            return
        if mutation == "phase3_exit_flag_zero":
            value = 0
        put(record + FLAG_OFF, value)

    def phase0():
        head = get(record + HEAD_OFF)
        for _ in range(WALK_CAP):
            if signed(head) <= 0:
                break
            prev = get(head)
            if prev != 0:
                unlink(head)
            sentinel = record + SLIST_OFF
            put(head, sentinel)
            pivot = get(record + SLIST_NEXT_OFF)
            put(head + 4, pivot)
            bias = get(record + BIAS_OFF)
            if signed(pivot) < 0:
                put(wrap(~pivot), head)
            else:
                if signed(bias) < 0:
                    first = get(record + SLIST_OFF)
                    bias = wrap(sentinel - get(first + 4))
                put(wrap(pivot + bias), head)
            if mutation != "phase0_slist_next_skip":
                put(record + SLIST_NEXT_OFF, head)
            head = get(record + HEAD_OFF)
        else:
            raise AssertionError("phase 0 drain ran past the arena")

    def phase1(entry):
        index = 0
        cursor = record + BUFFER_OFF
        while index < WEIGHT_COUNT:
            wt = table[entry + index]
            if wt != 0 or mutation == "phase1_process_zero_weights":
                node = acquire()
                if mutation != "phase1_unlink_before_insert_missing":
                    if get(node) != 0:
                        unlink(node)
                tail = get(record + TAIL_OFF)
                put(node, tail)
                put(node + 4, get(tail + 4))
                put(tail + 4, node)
                if mutation != "phase1_tail_not_updated":
                    put(record + TAIL_OFF, node)
                if mutation != "phase1_slot_write_missing":
                    put(cursor, node)
                put(node + 8, 0 if mutation == "phase1_index_field_zero"
                    else index)
                put(node + 0x10, 0)
                put(node + 0x14, 0)
                put(node + 0xC, index if mutation == "phase1_weight_is_index"
                    else wt)
                below = wt <= st["mx"] if mutation == "phase1_max_le" \
                    else wt < st["mx"]
                if below:
                    pos = 0
                    walker = get(record + HEAD_OFF)
                    while signed(walker) > 0:
                        reaches = get(walker + 0xC) > wt \
                            if mutation == "phase1_reaches_strict" \
                            else get(walker + 0xC) >= wt
                        if reaches:
                            pos = walker
                            break
                        walker = get(walker + 4)
                    if get(node) != 0:
                        unlink(node)
                    if pos == 0:
                        pos = record + TAIL_OFF
                    anchor = get(pos)
                    put(node, anchor)
                    put(node + 4, get(anchor + 4))
                    put(anchor + 4, node)
                    put(pos, node)
                elif mutation != "phase1_max_update_missing":
                    st["mx"] = wt
            cursor += 1 if mutation == "phase1_cursor_step1" else 4
            index += 1

    def phase2():
        last = 0
        index = PHASE2_FIRST
        slot = record + BUFFER_OFF + PHASE2_FIRST * 4
        stop = PHASE2_FIRST + 1 if mutation == "phase2_one_node" else PHASE2_STOP
        while index < stop:
            node = acquire()
            if get(node) != 0:
                unlink(node)
            anchor_slot = record + TAIL_OFF
            put(node, anchor_slot)
            pivot = get(record + HEAD_OFF)
            put(node + 4, pivot)
            if signed(pivot) < 0:
                target = wrap(~pivot)
            else:
                bias2 = get(record + BIAS2_OFF)
                if signed(bias2) >= 0:
                    target = wrap(pivot + bias2)
                else:
                    tail_node = get(record + TAIL_OFF)
                    bias2 = wrap(anchor_slot - get(tail_node + 4))
                    target = wrap(pivot + bias2)
            if mutation != "phase2_target_skip":
                put(target, node)
            put(record + HEAD_OFF, node)
            put(node + 0x10, 0)
            put(node + 0x14, 0)
            if mutation != "phase2_slot_write_missing":
                put(slot, node)
            if mutation != "phase2_index_field_missing":
                put(node + 8, index)
            put(node + 0xC, 2 if mutation == "phase2_weight_is_two" else 1)
            last = node
            index += 1
            slot += 4
        return last

    def phase3(last):
        head = get(record + HEAD_OFF)
        if signed(head) <= 0:
            set_flag(1)
            return last
        for _ in range(WALK_CAP):
            pair = get(head + 4)
            if signed(pair) <= 0:
                set_flag(1)
                return pair
            node = acquire()
            if get(node) != 0:
                unlink(node)
            tail = get(record + TAIL_OFF)
            put(node, tail)
            put(node + 4, get(tail + 4))
            put(tail + 4, node)
            put(record + TAIL_OFF, node)
            put(node + 0x14, 0)
            put(node + 0x10, 0)
            total = wrap(get(pair + 0xC) + get(head + 0xC))
            if mutation == "phase3_sum_first_child":
                total = wrap(get(head + 0xC))
            put(node + 0x14, pair if mutation == "phase3_children_swapped"
                else head)
            put(node + 0xC, total)
            if mutation != "phase3_child_parent_skip":
                put(head + 0x10, node)
                put(pair + 0x10, node)
            if total < st["mx"]:
                if mutation != "phase3_reinsert_skip":
                    pos = 0
                    walker = get(pair + 4)
                    while signed(walker) > 0:
                        if get(walker + 0xC) >= total:
                            pos = walker
                            break
                        walker = get(walker + 4)
                    if get(node) != 0:
                        unlink(node)
                    if pos == 0:
                        pos = record + TAIL_OFF
                    anchor = get(pos)
                    put(node, anchor)
                    put(node + 4, get(anchor + 4))
                    put(anchor + 4, node)
                    put(pos, node)
            else:
                st["mx"] = total
            if mutation == "phase3_advance_from_head":
                step = get(head + 4)
            else:
                step = get(pair + 4)
            if signed(step) <= 0:
                set_flag(1)
                return node
            head = step
        else:
            raise AssertionError("phase 3 walk ran past the arena")

    for idx in case["idxs"]:
        if mutation == "idx_entry_off_one":
            entry = idx * ENTRY_STRIDE + 1
        elif mutation == "idx_scale_0x100":
            entry = idx * 0x100
        else:
            entry = idx * ENTRY_STRIDE
        if mutation != "phase0_skip":
            phase0()
        if mutation == "zero_fill_skip":
            pass
        elif mutation == "zero_fill_half":
            zero_range(record + BUFFER_OFF, BUFFER_SIZE // 2)
        else:
            zero_range(record + BUFFER_OFF, BUFFER_SIZE)
        st["mx"] = 0
        phase1(entry)
        last = phase2()
        answers.append(phase3(last) & M32)

    return {"eax": tuple(answers), "mem": bytes(mem)}


MUTATIONS = (
    "idx_scale_0x100",
    "idx_entry_off_one",
    "phase0_skip",
    "phase0_slist_next_skip",
    "zero_fill_skip",
    "zero_fill_half",
    "phase1_process_zero_weights",
    "phase1_cursor_step1",
    "phase1_slot_write_missing",
    "phase1_index_field_zero",
    "phase1_weight_is_index",
    "phase1_max_update_missing",
    "phase1_max_le",
    "phase1_reaches_strict",
    "phase1_unlink_before_insert_missing",
    "phase1_tail_not_updated",
    "phase2_one_node",
    "phase2_slot_write_missing",
    "phase2_index_field_missing",
    "phase2_weight_is_two",
    "phase2_target_skip",
    "phase3_children_swapped",
    "phase3_sum_first_child",
    "phase3_child_parent_skip",
    "phase3_reinsert_skip",
    "phase3_advance_from_head",
    "phase3_exit_flag_skip",
    "phase3_exit_flag_zero",
    "node_stride_20",
    "bump_first",
)


class Rig:
    """One emulator for many runs: the hooks are registered once and
    read the per-run state."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        m = self.machine
        if bytes(m.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the "
                             f"{len(STOCK)} body bytes the oracle rebuilds")
        m.hook(MEMSET_WRAP, self._memset, 2)

    def _memset(self, e):
        dest = e.arg(0)
        count = e.arg(1)
        e.mu.mem_write(dest, b"\0" * count)
        return dest

    def run(self, case):
        m = self.machine
        record = m.alloc(RECORD_SIZE)
        m.w32(record + FLAG_OFF, 1)
        m.w32(record + SLIST_OFF, record + SLIST_OFF)
        m.w32(record + SLIST_NEXT_OFF, wrap(~(record + SLIST_OFF)))
        m.w32(record + BIAS_OFF, 0)
        m.w32(record + TAIL_OFF, record + TAIL_OFF)
        m.w32(record + HEAD_OFF, wrap(~(record + TAIL_OFF)))
        m.w32(record + BIAS2_OFF, 0)
        m.w32(record + BUMP_OFF, 0)
        if case["flag0"]:
            m.w32(record + FLAG_OFF, 0)
        answers = []
        for idx in case["idxs"]:
            answer = m.call(FUNC, idx & M32, ecx=record, limit=CALL_LIMIT) & M32
            if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
                raise RuntimeError(f"call for index {idx} did not return")
            answers.append(answer)
        case.update(R=record)
        return {"eax": tuple(answers),
                "mem": bytes(m.read(record, RECORD_SIZE))}


def case(**kw):
    base = {"idxs": (0,), "flag0": False}
    base.update(kw)
    return base


def fixed_cases():
    """The pinned cases: one per table entry shape and per call shape."""
    return [
        # 1: the entry whose 0x100 weights are a run of zeros
        case(idxs=(148,)),
        # 2: the entry with two weights set, at index 0 and 0xff
        case(idxs=(0,)),
        # 3: the dense entry, the sort path runs on most indices
        case(idxs=(1,)),
        # 4: a mid density entry, 98 weights set
        case(idxs=(2,)),
        # 5: the densest entry, the chain runs long
        case(idxs=(44,)),
        # 6: a late dense entry, 249 weights set
        case(idxs=(128,)),
        # 7: the last entry, 235 weights set
        case(idxs=(255,)),
        # 8: the exit flag preset to 0, the returns write it
        case(idxs=(0,), flag0=True),
        # 9: the exit flag preset to 0 on a dense entry
        case(idxs=(1,), flag0=True),
        # 10: two calls, the second one drains the first chain
        case(idxs=(0, 1)),
        # 11: two calls over the empty entry
        case(idxs=(0, 148)),
        # 12: two calls over two dense entries
        case(idxs=(1, 148)),
        # 13: a dense entry then a sparse one
        case(idxs=(2, 0)),
    ]


def random_case(rng):
    """A random call: the selector byte varied over the table, with two
    calls now and then so the second one sees the first one's chain."""
    if rng.random() < 0.15:
        idxs = tuple(rng.randrange(256) for _ in range(2))
    else:
        idxs = (rng.randrange(256),)
    return case(idxs=idxs, flag0=rng.random() < 0.2)


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "eax":
        for position in range(max(len(got), len(want))):
            g = got[position] if position < len(got) else None
            w = want[position] if position < len(want) else None
            if g != w:
                return (f"call {position}: got=0x{g:08x} "
                        f"want=0x{w:08x}")
        return f"length got={len(got)} want={len(want)}"
    if key == "mem":
        for off in range(0, len(want) - 3, 4):
            g = int.from_bytes(got[off:off + 4], "little")
            w = int.from_bytes(want[off:off + 4], "little")
            if g != w:
                return (f"record+0x{off:x}: got=0x{g:08x} "
                        f"want=0x{w:08x}")
        return "record bytes differ"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None, table=None):
    """Run the fixed cases then random ones; compare the run against the
    model key by key. Return a message on the first difference, else
    None."""
    rig = Rig(str(exe))
    if table is None:
        table = load_table(exe)
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, run in enumerate(cases):
        try:
            got = rig.run(run)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} did not return: {err}"
        try:
            want = model(run, mutation, table)
        except AssertionError as err:
            return f"case {number} FUN_{FUNC:08x} model: {err}"
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    table = load_table(exe)
    message = check(exe, options.seed, options.count, table=table)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {options.count} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name, table)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                print(f"MUTATION NOT CAUGHT: {name}")
                raise SystemExit(f"FUN_{FUNC:08x}.{name} is not caught")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()