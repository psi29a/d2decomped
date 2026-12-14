# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_006b5d40 (d3d_sprite_texture) on game.exe 1.14d, against a model of its
disassembly.

Run: cd tools/emu && .venv/bin/python d3d_sprite_texture.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_006b5d40

The reading (Disasm 0x6b5d40 0x6b6200 with the switch table at 0x6b6190 and the
raw bytes at 0x6b5d8d, 0x6b5dc1, 0x6b5e6d, 0x6b5eb3 and 0x6b6036, 2026-12-14;
XrefsTo 0x6b5d40 gives the seven sprite slots FUN_006b6730, FUN_006b6b40,
FUN_006b6bf0, FUN_006b6c90, FUN_006b6ee0, FUN_006b7000 and FUN_006b7090, whose
call sites carry kinds 1, 2, 3, 4 and 1):

    006b5d4b  MOV EDI,EAX                     the sprite kind
    006b5d4d  MOV ESI,ECX                     the sprite descriptor
    006b5d4f  MOV EAX,dword ptr [ESI]
    006b5d51  MOV EAX,dword ptr [EAX + 0x3c]  the cel's texture
    006b5d56  JNZ 0x006b5d77
    006b5d58  PUSH 0x11e                      -> the fatal block

EAX is the sprite kind, ECX the descriptor, and two stack words follow (the
cache key and the fill byte); the body ends in RET 0x8. A descriptor whose cel
has no texture takes the fatal block: FUN_00408090 with the line, FUN_00408a60
with the format 0x6cc837 and that result, ADD ESP,0xc, then exit(-1).

The texture goes into FUN_00601b10, which is `return tex[0x18]`: the cache
table. Four dword pairs sit at table + 8 * index for the index the kind picks (a
kind of 4 uses index 1), each holding a size class and a handle. An empty pair
takes its class from the descriptor's two sides, signed: both at most 0x20 give
3, both at most 0x80 give 2, both at most 0x100 give 1, and a side above 0x100
answers 0 at once.

The record for the class sits at 0x970eac + 28 * class: its first dword is the
entry count and its +0x18 the entry array. The class-3 record ends at 0x970f1b,
so its +0x18 is the dword at 0x970f18 that the lock table reads as lock[0], and
lock[3] is the manager table's first entry; the cases below keep class 3 out,
where the record would answer another table as its entry array.

A pair handle that is not zero reaches the cached path when the entry's key
equals the stack word or the kind is 4: FUN_006ba760 takes the record and the
handle, the entry's +0x14 surface goes into the device slot 0x98, and a nonzero
result is reported with the tag 0x6fc26c before the function answers 1.

Otherwise the entry is filled in. FUN_006ba920 hands out a handle when the
pair's handle is zero. The handle minus one must be signed non-negative (line
0x164) and below the record's count (line 0x165). The entry at the record's array
+ handle * 32 - 32 takes the table, the index and the key at +0x04, +0x08 and
+0x0c, then must have +0x10 set (line 0x16d) and +0x14 set (line 0x16e). The
scratch at 0x970f34 must be set (line 0x171) and the descriptor's byte count must
be at most 0x10000 (line 0x172); FUN_00681ef0 zeroes it, and the caller adds
ESP,0xc after each of its three call sites.

The index minus one picks the body through the table 0x6b6190 (3a 5f 6b,
69 5f 6b, ce 5f 6b, 3a 5f 6b), so index 0 runs no body and indices 1 and 4 share
one:

  * indices 1 and 4: one FUN_006014c0 blit of the scratch over the cel, with the
    key as its last argument.
  * index 2: the same blit, then the nonzero scratch bytes are replaced by the
    palette byte they name, through the table at [0x7c9150 + 0x118].
  * index 3: a blit whose anchor is one row and one column closer, then the
    buffer at 0x970f38 is zeroed (line 0x19a guards it; its own bound check at
    0x19b sits behind the 0x172 one) and each nonzero scratch byte from
    scratch + sides writes the fill byte into the four neighbours of the matching
    cell of that buffer.

The blit stub leaves its pattern in the buffer it is handed, so the palette pass
and the fill pass have pixels to work on; the index-3 body leaves that buffer in
[ebp-8] for the tail, the other bodies leave the scratch.

The tail needs the manager at 0x970f24 + 4 * class (line 0x1b4) and the lock at
0x970f18 + 4 * class (line 0x1b5). A 0x7c-byte block on the frame is zeroed and
goes into the manager's slot 0x64 with (manager, 0, block, 0x21, 0); a nonzero
result is reported with the tag 0x6fc2a4. Block byte 4 must carry bit 3 (line
0x1c0). FUN_006b1dc0 then takes the buffer the body left, the block's +0x24, the
descriptor's two sides and the block's +0x10 halved. The manager's slot 0x80
follows, reported with the tag 0x6fc284. With 0x96f3a8 and [0x6ce290] sharing a
bit, FUN_006b38a0 takes the entry's +0x10 and the manager; otherwise the entry's
surface takes the lock in its slot 0x14, whose result goes unread. The device's
slot 0x98 releases the surface, reported with the tag 0x6fc26c, and the function
answers 1.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6B5D40
NAME = "d3d_sprite_texture"
LIMIT = 4_000_000

# the callees this function drives
ASSERT = 0x408090
REPORT = 0x408A60
EXIT = 0x681E09
ZERO = 0x681EF0
BLIT = 0x6014C0
TABLE = 0x601B10
LOCK = 0x6BA760
ALLOC = 0x6BA920
RECT = 0x6B1DC0
NOTE = 0x6B20E0
BLEND = 0x6B38A0
RESULT = 0x6B39B0

# what the assert helper answers, and the line numbers it is asked with
ASSERT_VALUE = 0x00408190
LINE_TEXTURE = 0x11E
LINE_HANDLE = 0x164
LINE_RANGE = 0x165
LINE_SLOT = 0x16D
LINE_ENTRY = 0x16E
LINE_SCRATCH = 0x171
LINE_COUNT = 0x172
LINE_FILL = 0x19A
LINE_FILLCOUNT = 0x19B
LINE_MANAGER = 0x1B4
LINE_LOCK = 0x1B5
LINE_STATE = 0x1C0

# the globals the function reads in the image's .data
G_DEVICE = 0x970E78
G_RECORD = 0x970EAC
G_LOCK = 0x970F18
G_MANAGER = 0x970F24
G_SCRATCH = 0x970F34
G_FILL = 0x970F38
G_PALETTE = 0x7C9150
G_BLEND_ON = 0x96F3A8
BLEND_MASK = 0x6CE290          # a constant in .rdata: the rig reads it only

RECORD_SIZE = 28
NEEDED = 0x10000
ENTRY_SIZE = 32
ENTRIES = ENTRY_SIZE * 9 + 64          # the handles the cases hand out
BLOCK = -0x90                          # the frame block, as an offset from EBP
BLOCK_ZERO = -0x8C                     # the range the tail zeroes
BLOCK_SIZE = 0x78
MAX_HANDLE = 8

# the report tags, and the object names the trace uses
TAG_CACHED = 0x6FC26C
TAG_MANAGER = 0x6FC2A4
TAG_LOCKED = 0x6FC284
DEVICE = "device"
MANAGER = "manager"
SURFACE = "surface"

# the slots the function calls on them, and the stack words each takes
SLOTS = {(DEVICE, 0x98): 3, (MANAGER, 0x64): 5, (MANAGER, 0x80): 2,
         (SURFACE, 0x14): 2}
TAG_OF = {(DEVICE, 0x98): TAG_CACHED, (MANAGER, 0x64): TAG_MANAGER,
          (MANAGER, 0x80): TAG_LOCKED}

# the HRESULTs the fake objects answer with
DS_OK = 0
DSERR_UNSUPPORTED = 0x80004001
DSERR_NOINTERFACE = 0x80004002
DSERR_GENERIC = 0x80004005
DSERR_INVALIDPARAM = 0x80070057


def remap_byte(value):
    """The palette table the rig installs at [0x7c9150 + 0x118]."""
    return (value * 7 + 3) & 0xFF


def signed(word):
    return word - 0x1_0000_0000 if word >= 0x8000_0000 else word


def word32(value):
    return value & 0xFFFF_FFFF


def size_class(w, h):
    """The class the descriptor's two sides pick, or None when they run past
    0x100. Used by the model and by the case generator, which keeps class 3 off
    the cached path."""
    w, h = signed(word32(w)), signed(word32(h))
    if w <= 0x20 and h <= 0x20:
        return 3
    if w <= 0x80 and h <= 0x80:
        return 2
    if w <= 0x100 and h <= 0x100:
        return 1
    return None


BASE = {
    "kind": 1,
    "w": 0x40, "h": 0x40,          # the two sides the class comes from
    "ox": 3, "f4": 2, "f5": 8, "f6": 10, "count": 0x40,
    "tex": 1,                      # 0 takes the fatal block
    "key": 0x1234, "fill": 0x7F,
    "pair_class": 0,               # the class the table pair already holds
    "pair_key": 0,                 # the handle the pair holds, 0 for a free slot
    "new_handle": 2,               # what FUN_006ba920 answers
    "capacity": 4,
    "entry_key": 0x1234,           # the entry's +0x0c
    "entry_valid": 1,              # the entry's +0x10
    "entry_surface": 1,            # the entry's +0x14
    "scratch_on": 1, "fill_on": 1, "manager_on": 1, "lock_on": 1,
    "hr_cached": 0, "hr_device": 0, "hr_manager": 0, "hr_locked": 0,
    "hr_surface": 0,
    "state": 8,                    # what the manager writes at block + 4
    "block_10": 0x20, "block_24": 0x40,
    "blend": None,                 # None follows the image's own mask
}


def case_of(**overrides):
    out = dict(BASE)
    out.update(overrides)
    return out


def fixed_cases():
    """One case per index, per body and per guard, so --count 1 still walks the
    function."""
    return [
        case_of(),                                              # index 1, create
        case_of(kind=2),                                        # the palette body
        case_of(kind=0),                                        # index 0: no body
        case_of(kind=4, pair_class=2, pair_key=1),              # the pair of kind 1: cache hit
        case_of(kind=3),                                        # the fill body
        case_of(kind=3, fill_on=0),                             # line 0x19a
        case_of(kind=3, count=2),                               # the fill finds no room
        case_of(w=0x81, h=0x81),                                # class 1
        case_of(w=0x21, h=0x10),                                # class 2
        case_of(w=0x101),                                       # no class: 0
        case_of(h=0x101),                                       # the other side
        case_of(w=-1, h=0x40),                                  # signed sides
        case_of(tex=0),                                         # the fatal block
        case_of(pair_class=2, pair_key=1, entry_key=0x1234),     # the cache hit
        case_of(pair_class=2, pair_key=1, entry_key=0x4321),     # a miss
        case_of(pair_class=2, pair_key=1, entry_key=0x4321,
                kind=4),                                        # a miss, kind 4
        case_of(kind=4, pair_key=0),                            # kind 4 with no pair handle: create
        case_of(pair_class=0, pair_key=1, entry_key=0x1234),     # a class of its own
        case_of(pair_key=0, new_handle=1),                       # the first handle
        case_of(pair_key=3, capacity=4, entry_key=0x4321),       # the last entry
        case_of(pair_key=5, capacity=4),                         # line 0x165
        case_of(pair_key=0, new_handle=0),                       # line 0x164
        case_of(pair_key=0, new_handle=0x80000000),              # line 0x164 signed
        case_of(entry_valid=0),                                 # line 0x16d
        case_of(entry_surface=0),                               # line 0x16e
        case_of(scratch_on=0),                                  # line 0x171
        case_of(count=NEEDED + 1),                              # line 0x172
        case_of(count=NEEDED),                                  # the boundary
        case_of(kind=2, count=0),                               # no pixels at all
        case_of(kind=2, count=1),
        case_of(f5=0x400),                                      # the palette bound
        case_of(kind=2, f5=0),                                  # a zero side
        case_of(manager_on=0),                                  # line 0x1b4
        case_of(lock_on=0),                                     # line 0x1b5
        case_of(hr_manager=DSERR_GENERIC),                      # the tag 0x6fc2a4
        case_of(state=0),                                       # line 0x1c0
        case_of(state=4),                                       # the bit is not there
        case_of(hr_locked=DSERR_NOINTERFACE),                   # the tag 0x6fc284
        case_of(hr_device=DSERR_UNSUPPORTED),                   # the tag 0x6fc26c
        case_of(blend=1),                                       # the blend branch
        case_of(blend=0),                                       # the release branch
        case_of(hr_surface=DSERR_INVALIDPARAM),                 # the slot 0x14 result, unread
        case_of(pair_class=2, pair_key=1, entry_key=0x1234,
                hr_cached=DSERR_GENERIC),                       # the cached tag
    ]


def random_case(rng):
    """Random kinds, sides, handles and results: mostly successes with a guard
    somewhere."""
    def hr():
        return rng.choice((0, 0, 0, 0, DSERR_UNSUPPORTED, DSERR_GENERIC,
                           DSERR_NOINTERFACE, DSERR_INVALIDPARAM))

    def on():
        return rng.choice((1, 1, 1, 1, 0))

    def side():
        return rng.choice((0, 1, 0x21, 0x40, 0x80, 0x81, 0x100, 0x101,
                           rng.getrandbits(12) - 0x800))

    kind = rng.choice((1, 1, 2, 2, 3, 0, 4, 4))
    w, h = side(), side()
    if size_class(w, h) == 3:
        w = 0x40                        # the class-3 record aliases the lock table
    pair_class = rng.choice((0, 0, 0, 1, 2))
    pair_key = rng.choice((0, 0, 1, 1, 2, 3, MAX_HANDLE)) if pair_class \
        else rng.choice((0, 0, 0, 1, 2))
    stride = rng.choice((0, 1, 8, 0x40, 0x400))
    if kind == 3 and not stride:
        stride = 8                      # a zero stride writes below the fill buffer
    return case_of(
        kind=kind,
        w=w, h=h,
        ox=rng.choice((0, 3, -4, rng.getrandbits(8))),
        f4=rng.getrandbits(10), f5=stride,
        f6=rng.getrandbits(10),
        count=rng.choice((0, 1, 2, 0x40, NEEDED - 1, NEEDED,
                          rng.getrandbits(16))),
        tex=rng.choice((1, 1, 1, 1, 0)),
        key=rng.getrandbits(32), fill=rng.getrandbits(8),
        pair_class=pair_class, pair_key=pair_key,
        new_handle=rng.choice((1, 2, 3, 4, 0, MAX_HANDLE)),
        capacity=rng.choice((0, 1, 4, 8)),
        entry_key=rng.choice((0x1234, 0x4321, rng.getrandbits(32))),
        entry_valid=on(), entry_surface=on(),
        scratch_on=on(), fill_on=on(), manager_on=on(), lock_on=on(),
        hr_cached=hr(), hr_device=hr(), hr_manager=hr(), hr_locked=hr(),
        hr_surface=hr(),
        state=rng.choice((8, 8, 8, 0, 4)),
        block_10=rng.getrandbits(32), block_24=rng.getrandbits(32),
        blend=rng.choice((None, None, 0, 1)),
    )


def cases(seed, count):
    fixed = fixed_cases()
    rng = random.Random(seed)
    return fixed + [random_case(rng) for _ in range(max(count - len(fixed), 0))]


MUTATIONS = (
    "texture_fatal_missing",
    "kind_four_pair",
    "class_threshold_32",
    "class_threshold_signed",
    "class_other_side",
    "class_answer_zero",
    "record_size_wrong",
    "cached_key_test",
    "cached_kind_test",
    "cached_slot_offset",
    "cached_tag_wrong",
    "alloc_skipped",
    "handle_zero_test",
    "handle_range_test",
    "slot_valid_test",
    "slot_surface_test",
    "entry_pair_store",
    "scratch_fatal_missing",
    "count_bound_test",
    "zero_count_wrong",
    "blit_anchor_index3",
    "blit_last_arg",
    "blit_middle_args",
    "palette_body_skipped",
    "palette_zero_byte",
    "palette_table_offset",
    "fill_body_skipped",
    "fill_neighbour_set",
    "fill_buffer_store",
    "manager_fatal_missing",
    "lock_fatal_missing",
    "block_offset_wrong",
    "state_test_wrong",
    "rect_arg_count",
    "rect_block_field",
    "blend_branch_inverted",
    "blend_arg_wrong",
    "release_skipped",
    "result_not_one",
)


class Terminated(Exception):
    """The fatal block's exit(-1)."""


class Budget(SystemExit):
    """The guest ran out of instruction budget before its return stub."""


class Model:
    """What the disassembly says happens, written against the same fake objects
    the rig hands the real code."""

    def __init__(self, case, places, mask, flags=frozenset()):
        self.c = case
        self.p = places
        self.mask = mask
        self.f = flags
        self.trace = []
        self.eax = None
        self.scratch = bytearray(places["scratch_bytes"])
        self.fill = bytearray(places["fill_bytes"])
        self.entries = bytearray(places["entry_bytes"])

    def mut(self, name):
        return name in self.f

    def add(self, entry):
        self.trace.append(entry)

    def note(self, tag, code):
        if code:
            self.add(("note", tag, code))

    def fatal(self, line):
        self.add(("assert", line))
        self.add(("report", 0x6CC837, ASSERT_VALUE, line))
        self.add(("exit", -1))
        raise Terminated()

    def vcall(self, who, slot, args, code):
        self.add(("vcall", who, slot, tuple(args)))
        tag = TAG_OF.get((who, slot))
        if tag:                              # the slot 0x14 result goes unread
            self.note(tag, code)

    def class_of(self):
        c = self.c
        w, h = word32(c["w"]), word32(c["h"])
        if not self.mut("class_threshold_signed"):
            w, h = signed(w), signed(h)
        limit = 0x40 if self.mut("class_threshold_32") else 0x20
        if w <= limit and h <= limit:
            return 3
        if w <= 0x80 and h <= 0x80:
            return 2
        if w <= 0x100 and h <= 0x100:
            return 1
        if self.mut("class_other_side"):
            return 1
        return None

    def field(self, handle, offset):
        """A dword of the entry as the rig installed it."""
        start = handle * ENTRY_SIZE - ENTRY_SIZE + offset
        return int.from_bytes(self.entries[start:start + 4], "little")

    def store(self, handle, offset, value):
        start = handle * ENTRY_SIZE - ENTRY_SIZE + offset
        self.entries[start:start + 4] = word32(value).to_bytes(4, "little")

    def lock_of(self, kind, manager):
        """*(0x970f18 + 4 * class): the class-3 word is the manager table's
        first entry."""
        if kind == 3:
            return manager
        return self.p["lock"] if self.c["lock_on"] else 0

    def run(self):
        c, p = self.c, self.p
        if not c["tex"]:
            if not self.mut("texture_fatal_missing"):
                self.fatal(LINE_TEXTURE)
            return
        self.add(("table", p["tex"]))

        index = c["kind"]
        if c["kind"] == 4 and not self.mut("kind_four_pair"):
            index = 1
        kind = c["pair_class"]
        if not kind:
            found = self.class_of()
            if found is None:
                if self.mut("class_answer_zero"):
                    found = 1
                else:
                    self.eax = 0
                    return
            kind = found
        size = 32 if self.mut("record_size_wrong") else RECORD_SIZE
        record = G_RECORD + size * kind
        capacity = c["capacity"]
        handle = c["pair_key"]

        if handle:
            hit = self.field(handle, 0x0C) == word32(c["key"])
            if self.mut("cached_key_test"):
                hit = not hit
            if hit or c["kind"] == 4 and not self.mut("cached_kind_test"):
                self.add(("lock", record, handle))
                offset = 0x10 if self.mut("cached_slot_offset") else 0x14
                surface = self.field(handle, offset)
                self.vcall(DEVICE, 0x98, (p[DEVICE], 0, surface), c["hr_cached"])
                if self.mut("cached_tag_wrong"):
                    self.note(TAG_LOCKED, c["hr_cached"])
                self.eax = 2 if self.mut("result_not_one") else 1
                return

        if not handle and not self.mut("alloc_skipped"):
            self.add(("alloc", record))
            handle = c["new_handle"]
        manager = p["manager"] if c["manager_on"] else 0
        lock = self.lock_of(kind, manager)

        low = signed(word32(handle - 1))
        if low < 0 and not self.mut("handle_zero_test"):
            self.fatal(LINE_HANDLE)
        if low >= signed(capacity) and not self.mut("handle_range_test"):
            self.fatal(LINE_RANGE)
        if not self.mut("entry_pair_store"):
            self.store(handle, 0x04, p["table"])
            self.store(handle, 0x08, index)
        self.store(handle, 0x0C, c["key"])
        if not self.field(handle, 0x10) and not self.mut("slot_valid_test"):
            self.fatal(LINE_SLOT)
        if not c["entry_surface"] and not self.mut("slot_surface_test"):
            self.fatal(LINE_ENTRY)
        scratch = p["scratch"] if c["scratch_on"] else 0
        if not scratch and not self.mut("scratch_fatal_missing"):
            self.fatal(LINE_SCRATCH)
        if signed(c["count"]) > NEEDED and not self.mut("count_bound_test"):
            self.fatal(LINE_COUNT)
        self.add(("zero", scratch, 0, c["count"]))
        self.scratch[0:c["count"]] = b"\x00" * c["count"]
        self.buffer = scratch          # [ebp-8]: the index-3 body swaps in the fill

        body = word32(index - 1)
        if body <= 3:
            self.blit(body)
        if not manager and not self.mut("manager_fatal_missing"):
            self.fatal(LINE_MANAGER)
        if not lock and not self.mut("lock_fatal_missing"):
            self.fatal(LINE_LOCK)

        block_at = BLOCK - 4 if self.mut("block_offset_wrong") else BLOCK
        span = BLOCK_SIZE - 4 if self.mut("zero_count_wrong") else BLOCK_SIZE
        self.add(("zero", block_at + 4, 0, span))
        self.vcall(MANAGER, 0x64, (p[MANAGER], 0, block_at, 0x21, 0),
                   c["hr_manager"])
        state = c["state"]
        if not state & 8 and not self.mut("state_test_wrong"):
            self.fatal(LINE_STATE)
        field = 0x20 if self.mut("rect_block_field") else 0x24
        stride = word32(c["block_24"]) if field == 0x24 else 0   # the stub fills +0x24
        width = word32(c["f5"])
        self.add(("rect", self.buffer, stride, width, width,
                 word32(c["f6"]), word32(signed(word32(c["block_10"])) >> 1),
                 word32(c["f6"])) if not self.mut("rect_arg_count") else
                ("rect", self.buffer, stride, width, width,
                 word32(c["f6"])))
        self.vcall(MANAGER, 0x80, (p[MANAGER], 0), c["hr_locked"])

        blend = c["blend"]
        if blend is None:
            blend = int((self.mask & p["blend_on"]) != 0)
        if self.mut("blend_branch_inverted"):
            blend = not blend
        if blend:
            self.add(("blend", self.field(handle, 0x10), manager,
                      word32(c["f6"])))
        elif not self.mut("blend_arg_wrong"):
            surface = p["surface"] if c["entry_surface"] else 0
            self.vcall(SURFACE, 0x14, (surface, lock), c["hr_surface"])
        if not self.mut("release_skipped"):
            surface = p["surface"] if c["entry_surface"] else 0
            self.vcall(DEVICE, 0x98, (p[DEVICE], 0, surface), c["hr_device"])
        self.eax = 2 if self.mut("result_not_one") else 1

    def blit(self, body):
        c = self.c
        if body == 2:
            anchor = word32(1 - c["ox"])
            rows = word32(c["f6"] - c["f4"] - 2)
            if self.mut("blit_anchor_index3"):
                anchor = word32(-c["ox"])
            last = 0
            if self.mut("blit_last_arg"):
                last = c["key"]
        else:
            anchor = word32(-c["ox"])
            rows = word32(c["f6"] - c["f4"] - 1)
            last = c["key"]
            if self.mut("blit_last_arg"):
                last = 0
        middle = (word32(c["f6"]), word32(c["f5"]), 0, 0)
        if self.mut("blit_middle_args"):
            middle = (word32(c["f5"]), word32(c["f6"]), 0, 0)
        self.add(("blit", self.p["cel"], anchor, rows, 0, 0, self.p["scratch"],
                 *middle, last))
        span = min(max(c["count"], 0), len(self.p["scratch_bytes"]))
        self.scratch[0:span] = self.p["scratch_bytes"][:span]
        if body == 1:
            self.palette()
        if body == 2:
            self.spread()

    def palette(self):
        c = self.c
        if self.mut("palette_body_skipped"):
            return
        step = 1 if self.mut("palette_table_offset") else 0
        for i in range(c["count"]):
            byte = self.scratch[i]
            if byte or self.mut("palette_zero_byte"):
                self.scratch[i] = remap_byte((byte + step) & 0xFF)

    def spread(self):
        """The index-3 body: zero the fill buffer, then write the fill byte into
        the four neighbours of every marked cell."""
        c = self.c
        if self.mut("fill_body_skipped"):
            return
        buffer = self.p["fill"] if c["fill_on"] else 0
        if not buffer:
            self.fatal(LINE_FILL)
        if signed(c["count"]) > NEEDED:      # 0x172 already refused a bigger count
            self.fatal(LINE_FILLCOUNT)
        self.add(("zero", buffer, 0, c["count"]))
        self.fill[0:c["count"]] = b"\x00" * c["count"]
        self.buffer = buffer
        width = word32(c["f5"])
        span = signed(word32(c["count"] - 2 * width))
        for i in range(max(span, 0)):
            if self.scratch[width + i]:
                at = width + i
                moves = (at - width, at - 1, at + 1, at + width)
                if self.mut("fill_neighbour_set"):
                    moves = (at - width, at - 1, at + 1)
                for start in moves:
                    self.fill[start] = c["fill"]
        if self.mut("fill_buffer_store"):
            self.fill = bytearray(self.p["scratch_bytes"])

    def digests(self):
        return (hashlib.sha256(bytes(self.scratch)).hexdigest(),
                hashlib.sha256(bytes(self.fill)).hexdigest(),
                hashlib.sha256(bytes(self.entries)).hexdigest())


class Rig:
    """The emulator, the fake objects and their tables, and the scripted
    answers the stubs hand out."""

    def __init__(self, machine):
        self.m = machine
        self.case = None
        self.trace = []
        self.places = {}
        self.mask = machine.r32(BLEND_MASK)
        self.remap = machine.alloc(0x100)
        machine.mu.mem_write(self.remap,
                             bytes(remap_byte(i) for i in range(0x100)))
        self.palette = machine.alloc(0x200)
        machine.w32(self.palette + 0x118, self.remap)
        self.device = self.object(DEVICE)
        self.manager = self.object(MANAGER)
        self.surface = self.object(SURFACE)
        self.block = machine.alloc(0x90)
        self.scratch = machine.alloc(NEEDED + 0x200)
        self.fill = machine.alloc(NEEDED + 0x200)
        self.scratch_bytes = bytes((i * 13 + 5) & 0xFF
                                   for i in range(NEEDED + 0x200))
        self.fill_bytes = b"\xA5" * (NEEDED + 0x200)

    def object(self, name):
        """A fake COM object: a vtable of stub slots above the highest slot the
        function calls on it."""
        top = max(slot for who, slot in SLOTS if who == name)
        table = self.m.alloc(4 * (top // 4 + 1))
        body = self.m.alloc(8)
        self.m.w32(body, table)
        for who, slot in SLOTS:
            if who == name:
                self.m.w32(table + slot, self.slot(who, slot))
        return body

    def slot(self, who, slot):
        words = SLOTS[(who, slot)]

        def handler(e):
            self.trace.append(("vcall", who, slot,
                               tuple(self.frame(e.arg(i)) for i in range(words))))
            if (who, slot) == (MANAGER, 0x64):
                self.manager_block(e.arg(2))
            return self.result(who, slot)

        address = self.m.alloc(8)
        self.m.hook(address, handler, words)
        return emu.STUB + 16 * len(self.m.slots)      # the slot the hook just made

    def manager_block(self, block):
        """What the manager's slot 0x64 leaves behind for the tail."""
        c = self.case
        self.m.w32(block + 4, word32(c["state"]))
        self.m.w32(block + 0x10, word32(c["block_10"]))
        self.m.w32(block + 0x24, word32(c["block_24"]))

    def result(self, who, slot):
        c = self.case
        if (who, slot) == (DEVICE, 0x98) and any(t[0] == "lock" for t in self.trace):
            return c["hr_cached"]        # the cached path reaches the tail itself
        return {(DEVICE, 0x98): c["hr_device"],
                (MANAGER, 0x64): c["hr_manager"],
                (MANAGER, 0x80): c["hr_locked"],
                (SURFACE, 0x14): c["hr_surface"]}[(who, slot)]

    def frame(self, value):
        """A pointer into the frame as its offset from EBP, so the trace keeps
        the slot the function used and drops the run's stack base."""
        if emu.STACK <= value < emu.STACK + emu.STACK_SIZE:
            return value - self.m.mu.reg_read(UC_X86_REG_EBP)
        return value

    def build(self, case):
        """Lay out one case: the fake objects, the globals and the buffers."""
        m, c = self.m, case
        self.trace = []
        self.case = c
        places = {"names": {}, "mem": m}
        self.places = places
        for name, address in (("desc", m.alloc(0x20)), ("cel", m.alloc(0x40)),
                              ("tex", m.alloc(0x20)), ("table", m.alloc(0x40)),
                              ("device", self.device), ("manager", self.manager),
                              ("surface", self.surface), ("block", self.block),
                              ("scratch", self.scratch), ("fill", self.fill),
                              ("palette", self.palette), ("lock", self.device)):
            places[name] = address
            places["names"][address] = name
        m.mu.mem_write(places["desc"], b"\x00" * 0x20)
        m.w32(places["desc"], places["cel"])
        for offset, field in ((0x04, "w"), (0x08, "h"), (0x0C, "ox"),
                              (0x10, "f4"), (0x14, "f5"), (0x18, "f6"),
                              (0x1C, "count")):
            m.w32(places["desc"] + offset, word32(c[field]))
        m.mu.mem_write(places["cel"], b"\x00" * 0x40)
        m.w32(places["cel"] + 0x3C, places["tex"] if c["tex"] else 0)

        places["entries"] = entries = m.alloc(ENTRIES)
        places["names"][entries] = "entries"
        m.mu.mem_write(places["table"], b"\x00" * 0x40)
        chosen = 1 if c["kind"] == 4 else c["kind"]         # the pair the kind reads
        for index in range(4):                # four {class, key} pairs, +0x18 included
            if index == chosen:
                pair_class, pair_key = c["pair_class"], c["pair_key"]
            else:                             # other pairs must not look like the chosen one
                pair_class, pair_key = (c["pair_class"] ^ 0x5A) & 0xFF, (c["pair_key"] ^ 0xA5A5A5A5)
            m.w32(places["table"] + index * 8, word32(pair_class))
            m.w32(places["table"] + index * 8 + 4, word32(pair_key))
        for handle in range(1, MAX_HANDLE + 1):
            entry = entries + handle * ENTRY_SIZE - ENTRY_SIZE
            m.w32(entry + 0x0C, word32(c["entry_key"]))
            m.w32(entry + 0x10, word32(c["entry_valid"]))
            m.w32(entry + 0x14, self.surface if c["entry_surface"] else 0)
        places["entry_bytes"] = m.read(entries, ENTRIES)

        for kind in range(4):
            m.w32(G_RECORD + RECORD_SIZE * kind, word32(c["capacity"]))
            if kind != 3:
                m.w32(G_RECORD + RECORD_SIZE * kind + 0x18, entries)
        for kind in range(4):
            m.w32(G_LOCK + 4 * kind,
                  word32(self.places["lock"] if c["lock_on"] else 0))
        for kind in range(4):
            m.w32(G_MANAGER + 4 * kind,
                  word32(self.places["manager"] if c["manager_on"] else 0))
        m.mu.mem_write(self.scratch, self.scratch_bytes)
        m.mu.mem_write(self.fill, self.fill_bytes)
        m.w32(G_SCRATCH, self.scratch if c["scratch_on"] else 0)
        m.w32(G_FILL, self.fill if c["fill_on"] else 0)
        m.w32(G_DEVICE, self.device)
        m.w32(G_PALETTE, self.palette)
        blend = self.mask if c["blend"] is None else (self.mask if c["blend"] else 0)
        m.w32(G_BLEND_ON, blend)
        places["blend_on"] = blend
        places["lock"] = self.places["lock"] if c["lock_on"] else 0
        places["scratch_bytes"] = self.scratch_bytes
        places["fill_bytes"] = self.fill_bytes

    def install(self):
        m = self.m
        m.hook(ASSERT, lambda e: self.assert_line(e), 0)
        m.hook(REPORT, lambda e: self.report(e), 0)
        m.hook(EXIT, lambda e: self.exit(e), 1)
        m.hook(ZERO, lambda e: self.zero(e), 0)      # the caller adds ESP, 0xc itself
        m.hook(BLIT, lambda e: self.blit(e), 11)
        m.hook(TABLE, lambda e: self.table(e), 1)
        m.hook(LOCK, lambda e: self.lock(e), 0)
        m.hook(ALLOC, lambda e: self.alloc(e), 0)
        m.hook(RECT, lambda e: self.rect(e), 4)
        m.hook(NOTE, lambda e: self.report_note(e), 0)
        m.hook(BLEND, lambda e: self.blend(e), 1)
        m.hook(RESULT, lambda e: self.report_note(e), 0)

    def assert_line(self, e):
        self.trace.append(("assert", e.arg(0)))
        return ASSERT_VALUE

    def report(self, e):
        self.trace.append(("report", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def exit(self, e):
        self.trace.append(("exit", signed(e.arg(0))))
        raise Terminated()

    def zero(self, e):
        dest, value, count = e.arg(0), e.arg(1), e.arg(2)
        self.trace.append(("zero", self.frame(dest), value, count))
        e.mu.mem_write(dest, bytes([value & 0xFF]) * count)
        return dest

    def blit(self, e):
        self.trace.append(("blit",) + tuple(e.arg(i) for i in range(11)))
        span = min(max(self.case["count"], 0), len(self.scratch_bytes))
        e.mu.mem_write(e.arg(5), self.scratch_bytes[:span])   # the pixels it leaves
        return 0

    def table(self, e):
        self.trace.append(("table", e.arg(0)))
        return self.places["table"]

    def lock(self, e):
        self.trace.append(("lock", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def alloc(self, e):
        self.trace.append(("alloc", e.mu.reg_read(UC_X86_REG_ECX)))
        return self.case["new_handle"]

    def rect(self, e):
        self.trace.append(("rect", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX),
                           e.mu.reg_read(UC_X86_REG_EAX),
                           e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    def blend(self, e):
        self.trace.append(("blend", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return 0

    def report_note(self, e):
        self.trace.append(("note", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def run(self, case):
        self.build(case)
        eax = self.m.call(FUNC, case["key"], case["fill"],
                          ecx=self.places["desc"], regs={"eax": case["kind"]},
                          limit=LIMIT)
        if self.m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise Budget("the call ran out of budget before its return stub")
        return (tuple(self.trace), eax, self.snapshot())

    def snapshot(self):
        return tuple(hashlib.sha256(self.m.read(a, n)).hexdigest()
                     for a, n in ((self.scratch, NEEDED + 0x200),
                                  (self.fill, NEEDED + 0x200),
                                  (self.places["entries"], ENTRIES)))


def difference(got, want):
    g_trace, g_eax, g_state = got
    w_trace, w_eax, w_state = want
    if len(g_trace) != len(w_trace):
        return (f"call count differs: got {len(g_trace)} "
                f"({[t[0] for t in g_trace]}), want {len(w_trace)} "
                f"({[t[0] for t in w_trace]})")
    for number, (g, w) in enumerate(zip(g_trace, w_trace, strict=True)):
        if g != w:
            return f"call {number} differs: got {g!r}, want {w!r}"
    if g_eax != w_eax:
        return f"eax: got {g_eax!r}, want {w_eax!r}"
    for name, g, w in zip(("scratch", "fill", "entries"), g_state, w_state, strict=True):
        if g != w:
            return f"the {name} buffer differs"
    return None


def check(exe, seed, count, flags=frozenset()):
    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()
    for number, case in enumerate(cases(seed, count)):
        try:
            got = rig.run(case)
        except Terminated:
            got = (tuple(rig.trace), None, rig.snapshot())
        model = Model(case, rig.places, rig.mask, flags)
        try:
            model.run()
        except Terminated:
            pass
        found = difference(got, (model.trace, model.eax, model.digests()))
        if found:
            return f"case {number}: {found}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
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
    fixed = len(fixed_cases())
    found = check(exe, args.seed, args.count)
    if found:
        raise SystemExit(f"FAIL {found}")
    print(f"ok: {max(args.count, fixed)} cases of FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed)")
    if args.mutation_check:
        for flag in MUTATIONS:
            caught = check(exe, args.seed, args.count, frozenset((flag,)))
            if not caught:
                raise SystemExit(f"FAIL mutation {flag} not caught")
            print(f"caught FUN_{FUNC:08x}.{flag}: {caught[:140]}")


if __name__ == "__main__":
    main()