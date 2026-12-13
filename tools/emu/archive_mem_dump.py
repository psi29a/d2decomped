# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0045bf00 (archive_mem_dump) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python archive_mem_dump.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0045bf00

FUN_0045bf00 writes the D2Mem.txt memory report. It opens the file through
CreateFileA, prints a banner, enumerates the heap records one at a time with
FUN_004124b0, keeps them in a three-word threaded list on its own frame, prints
one line per record plus the totals, then walks the block iterator FUN_004122f0
over the caller's range and prints one line per block whose payload holds the
four marker dwords 0x4c4f4144 0x4655434b 0x54484953 0x4e4f5720, and closes the
file. The returned word is the tail word of that frame list after the drain.

The record is 0x130 bytes: SMemAlloc(0x130, 0x711480, -2, 8) hands one out, the
enumerated 0x128-byte template is copied over record+8 by a MOVSD.REP of 0x4a
dwords, and the two link fields at +0 and +4 are cleared first. The frame keeps
three list words — the bias at EBP-0xc (it stays 0), the anchor at EBP-0x8 (it
starts as its own address) and the tail at EBP-0x4 (it starts as ~anchor) — plus
the file handle at EBP-0x14, the running sums, and in the second half the block
cursor at EBP-0x1c and the 0x1c-byte block info struct at EBP-0x48 whose +0 is
preset to 0x1c.

Insertion orders the records by the +0x12c size read unsigned: while the tail
size is at or above the new key the walk steps through +4 over nodes whose size
is strictly higher and FUN_0045bbe0 (node_splice_2) splices the record in behind
the node it stopped on, otherwise the record goes behind the tail with the
frame's own bias arithmetic. FUN_0045bd00 (node_chain_detach_2) drains the list
at the end and the two stores after it put the anchor and the tail words back
where they started, so the return value is ~(EBP-8).

Collaborators are hooked as black boxes: CreateFileA and CloseHandle through
their import stubs, the report writer FUN_0045b960 with nstack 0 (its callers
pop the pushes), FUN_004124b0 with nstack 3, SMemAlloc with nstack 4,
FUN_00412710 with nstack 2 and FUN_004122f0 with nstack 4. The oracle compares
the write log, the collaborator call logs, the bytes SMemAlloc handed out and
the returned word. `--mutation-check` plants one defect at a time; a mutant that
would spin forever diverges through the step cap or the instruction limit
instead of hanging.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x45BF00
NAME = "archive_mem_dump"
CALL_LIMIT = 200_000
M32 = 0xFFFFFFFF
STEP_CAP = 512              # a chain walk past this many rounds is a defect

# The frame of FUN_0045bf00 itself. emu.call leaves ESP at STACK + STACK_SIZE -
# 0x1000 with the return word on top, so PUSH EBP puts EBP at
# STACK + STACK_SIZE - 0x1008 and the list words sit at EBP-0xc, EBP-0x8, EBP-0x4.
FRAME = emu.STACK + emu.STACK_SIZE - 0x1008
WORD_BIAS = FRAME - 0xC     # EBP-0xc: the bias word, it stays 0
WORD_ANCHOR = FRAME - 0x8   # EBP-0x8: it starts as its own address
WORD_TAIL = FRAME - 0x4     # EBP-0x4: it starts as ~anchor
WORD_STREAM = FRAME - 0x18  # EBP-0x18: the heap slot, later the block stream
WORD_HANDLE = FRAME - 0x14
WORD_BLOCKS = FRAME - 0x10  # EBP-0x10: the region sum, later the block count
WORD_CURSOR = FRAME - 0x1C
WORD_COMMITTED = FRAME - 0x20
WORD_HEAPS = FRAME - 0x24
WORD_MAX = FRAME - 0x28
WORD_RESERVED = FRAME - 0x2C
WORD_INFO8 = FRAME - 0x40   # the block info struct at EBP-0x48: +0x8, +0xc, +0x10
WORD_INFOC = FRAME - 0x3C
WORD_INFO10 = FRAME - 0x38

# the record and the template it is copied from
RECORD = 0x130
TAG = 0x128
R_LINK_P = 0x0
R_LINK_N = 0x4
R_ID = 0xC
R_NAME = 0x10
R_NAME_SIZE = 0x104
R_LINE = 0x114
R_REGIONS = 0x118
R_COMMITTED = 0x11C
R_RESERVED = 0x120
R_MAX = 0x124
R_BLOCKS = 0x128
R_SIZE = 0x12C
T_LINE = 0x10C              # template + 0 lands on record + 8
T_REGIONS = 0x110
T_COMMITTED = 0x114
T_RESERVED = 0x118
T_MAX = 0x11C
T_BLOCKS = 0x120
T_SIZE = 0x124

# collaborators
WRITE_FMT = 0x45B960        # (handle, fmt, ...) cdecl, the callers pop
HEAP_NEXT = 0x4124B0        # (index, slot, template) ret 0xc
SMEM_ALLOC = 0x413020       # SMemAlloc(size, file, line, flags) ret 0x10
BLOCK_OPEN = 0x412710       # (file, line) ret 8
BLOCK_NEXT = 0x4122F0       # (stream, stop, cursor, info) ret 0x10
SPLICE = 0x45BBE0           # node_splice_2, runs for real
DETACH = 0x45BD00           # node_chain_detach_2, runs for real
IAT_CREATE = "CreateFileA"
IAT_CLOSE = "CloseHandle"

HANDLE_FILE = "D2Mem.txt"
OPEN_ARGS = (0x40000000, 0, 0, 2, 0x80, 0)
ALLOC_ARGS = (RECORD, 0x711480, 0xFFFFFFFE, 8)
BLOCK_FILE = "SOURCE\\D2HELL\\Src\\Archive.cpp"
BLOCK_LINE = 0xF5
MARKER = (0x4C4F4144, 0x4655434B, 0x54484953, 0x4E4F5720)
MIN_BLOCK = 0x220
FAKE_HANDLE = 0x0000BEEF
FAKE_STREAM = 0x51510000
CLOSE_RET = 1
IMAGE_PAD = 0x20

STRINGS = {
    0x6D69D4: HANDLE_FILE,
    0x6D69C0: "D2 MEMORY CHECK\n",
    0x6D698C: "================================================\n\n",
    0x6D6938: "      SIZE|    BLOCKS|  RESERVED| COMMITTED|       MAX|   REGIONS|FILENAME:LINE\n",
    0x6D6910: "%10d|%10d|%10d|%10d|%10d|%10d|%s:%d\n",
    0x6D68F8: "NUM HEAPS:       %10d\n",
    0x6D68E0: "TOTAL MEMORY:    %10d\n",
    0x6D68C8: "TOTAL BLOCKS:    %10d\n",
    0x6D68B0: "TOTAL RESERVED:  %10d\n",
    0x6D6898: "TOTAL COMMITTED: %10d\n",
    0x6D6880: "TOTAL MAX:       %10d\n",
    0x6D6864: "TOTAL REGIONS:   %10d\n\n\n\n\n",
    0x6D6830: "TOTAL MEMORY: %8d\n",
    0x6D681C: "TOTAL ALLOC:  %8d\n",
    0x6D6804: "TOTAL BLOCKS: %8d\n\n\n\n",
    0x6D67F0: "%8d\t%50s\t(%s:%d)\n",
}


def wrap32(value):
    return value & M32


def signed(value):
    value &= M32
    return value - 0x100000000 if value >= 0x80000000 else value


def load_strings(exe):
    """The report literals straight out of the image, so the oracle cannot drift
    from game.exe."""
    data = Path(exe).read_bytes()
    out = {}
    for addr, text in STRINGS.items():
        off = addr - 0x400000
        end = data.index(b"\0", off)
        got = data[off:end].decode("latin-1")
        if got != text:
            raise AssertionError(f"string at {addr:#x}: {got!r} != {text!r}")
        out[addr] = got
    return out


CONV_SKIP = "0#-+ ."


def conversions(fmt):
    """The conversion characters of a printf format, in order."""
    out = []
    i = 0
    while i < len(fmt):
        if fmt[i] != "%":
            i += 1
            continue
        i += 1
        while i < len(fmt) and fmt[i] in CONV_SKIP:
            i += 1
        while i < len(fmt) and fmt[i].isdigit():
            i += 1
        if i < len(fmt) and fmt[i] == ".":
            i += 1
            while i < len(fmt) and fmt[i].isdigit():
                i += 1
        if i >= len(fmt):
            break
        ch = fmt[i]
        i += 1
        if ch == "%":
            out.append("%")
        elif ch not in "lhztnL":
            out.append(ch)
    return out


class Mirror:
    """The memory the function can touch: its frame words, the SMemAlloc arena
    and the block image. Every read and write of the model goes through here so
    the model and the emulator share one layout."""

    def __init__(self, arena, arena_base, image, image_base):
        self.arena = arena
        self.arena_base = arena_base
        self.image = image
        self.image_base = image_base
        self.frame = {
            WORD_BIAS: 0,
            WORD_ANCHOR: WORD_ANCHOR,
            WORD_TAIL: wrap32(~WORD_ANCHOR),
            WORD_HANDLE: 0,
            WORD_STREAM: 0,
            WORD_BLOCKS: 0,
            WORD_CURSOR: 0,
            WORD_COMMITTED: 0,
            WORD_HEAPS: 0,
            WORD_MAX: 0,
            WORD_RESERVED: 0,
            WORD_INFO8: 0,
            WORD_INFOC: 0,
            WORD_INFO10: 0,
        }

    def r32(self, addr):
        if addr in self.frame:
            return self.frame[addr]
        index = addr - self.arena_base
        if 0 <= index <= len(self.arena) - 4:
            return struct.unpack_from("<I", self.arena, index)[0]
        if self.image_base <= addr <= self.image_base + len(self.image) - 4:
            return struct.unpack_from("<I", self.image, addr - self.image_base)[0]
        raise AssertionError(f"read outside the mirrored memory: {addr:#x}")

    def w32(self, addr, value):
        if addr in self.frame:
            self.frame[addr] = wrap32(value)
            return
        index = addr - self.arena_base
        if 0 <= index <= len(self.arena) - 4:
            struct.pack_into("<I", self.arena, index, wrap32(value))
            return
        raise AssertionError(f"write outside the mirrored memory: {addr:#x}")

    def byte(self, addr):
        index = addr - self.arena_base
        if 0 <= index < len(self.arena):
            return self.arena[index]
        if self.image_base <= addr < self.image_base + len(self.image):
            return self.image[addr - self.image_base]
        raise AssertionError(f"byte outside the mirrored memory: {addr:#x}")

    def cstr(self, addr):
        out = bytearray()
        while True:
            ch = self.byte(addr + len(out))
            if not ch:
                return bytes(out).decode("latin-1")
            out.append(ch)
            if len(out) > 4096:
                raise AssertionError("a string ran past 4096 bytes")


def splice(mem, node, w, m, u):
    """FUN_0045bbe0 node_splice_2, transcribed: phase A detaches V, phase B
    splices V in behind U for m == 1 or in front of U otherwise."""
    v = w if w else wrap32(node + 4)
    if mem.r32(v):
        a = mem.r32(v)
        b = mem.r32(v + 4)
        target = wrap32(~b) if signed(b) < 0 else wrap32(v + b - mem.r32(a + 4))
        mem.w32(target, a)
        a = mem.r32(v)
        b = mem.r32(v + 4)
        mem.w32(a + 4, b)
        mem.w32(v, 0)
        mem.w32(v + 4, 0)
    anchor = u if u else wrap32(node + 4)
    if m == 1:
        mem.w32(v, anchor)
        mem.w32(v + 4, mem.r32(anchor + 4))
        bias = mem.r32(node)
        slot = mem.r32(anchor + 4)
        if signed(slot) < 0:
            mem.w32(wrap32(~slot), v)
        else:
            if signed(bias) < 0:
                bias = wrap32(anchor - mem.r32(mem.r32(anchor) + 4))
            mem.w32(wrap32(slot + bias), v)
        mem.w32(anchor + 4, w)
    else:
        c = mem.r32(anchor)
        mem.w32(v, c)
        mem.w32(v + 4, mem.r32(c + 4))
        mem.w32(c + 4, w)
        mem.w32(anchor, v)
    return v


def detach(mem):
    """FUN_0045bd00 node_chain_detach_2, transcribed. The round re-reads the head
    slot and a null prev link leaves it untouched, so the round count is capped."""
    for _ in range(STEP_CAP):
        a = mem.r32(WORD_TAIL)
        if signed(a) <= 0:
            return
        p = mem.r32(a)
        if p == 0:
            continue
        nx = mem.r32(a + 4)
        target = wrap32(~nx) if signed(nx) < 0 else wrap32(a + nx - mem.r32(p + 4))
        mem.w32(target, p)
        p = mem.r32(a)
        nx = mem.r32(a + 4)
        mem.w32(p + 4, nx)
        mem.w32(a, 0)
        mem.w32(a + 4, 0)
    raise AssertionError("the detach walk ran past the step cap")


def fill_template(tmpl, heap):
    """The 0x128-byte template FUN_004124b0 hands back, laid out the way the
    record reads it once the copy lands on record+8."""
    struct.pack_into("<I", tmpl, 4, heap["id"] & M32)
    name = heap["name"].encode("latin-1")[:R_NAME_SIZE - 1]
    tmpl[0x8:0x8 + R_NAME_SIZE] = name + b"\0" * (R_NAME_SIZE - len(name))
    for off, key in ((T_LINE, "line"), (T_REGIONS, "regions"), (T_COMMITTED, "committed"),
                     (T_RESERVED, "reserved"), (T_MAX, "max"), (T_BLOCKS, "blocks"),
                     (T_SIZE, "size")):
        struct.pack_into("<I", tmpl, off, heap[key] & M32)


def heap(hid, size, name=None, line=None, regions=None, committed=None,
         reserved=None, max_=None, blocks=None):
    return {"id": hid, "name": name or f"heap{hid}.lib", "line": hid + 0x100,
            "regions": hid if regions is None else regions,
            "committed": size if committed is None else committed,
            "reserved": size * 2 if reserved is None else reserved,
            "max": size * 3 if max_ is None else max_,
            "blocks": hid if blocks is None else blocks, "size": size}


def block(off, marker_at, size, line=7, alloc=0x100, name=b"Block.cpp",
          tag=b"Src\\Archive.cpp", f8=1, fc=2):
    return {"off": off, "marker_at": marker_at, "size": size, "line": line,
            "alloc": alloc, "name": name, "tag": tag, "f8": f8, "fc": fc}


def build_image(spec):
    """One image holding every block the iterator will hand out: the marker, the
    two numbers the block line prints and the two strings it prints."""
    span = 0x200
    for b in spec["blocks"]:
        at = b["off"] + b["marker_at"]
        span = max(span, b["off"] + b["size"] + 0x10, at + 0x130 + len(b["tag"]) + 8)
    image = bytearray(span)
    for b in spec["blocks"]:
        at = b["off"] + b["marker_at"]
        struct.pack_into("<4I", image, at, *MARKER)
        struct.pack_into("<I", image, at + 0x10, b["line"] & M32)
        struct.pack_into("<I", image, at + 0x14, b["alloc"] & M32)
        image[at + 0x18:at + 0x18 + len(b["name"]) + 1] = b["name"] + b"\0"
        at2 = at + 0x11C
        image[at2:at2 + len(b["tag"]) + 1] = b["tag"] + b"\0"
    return bytes(image)


def model(spec, mutation=None, arena_base=0, image_base=0, arena=None, image=None, strings=None):
    """Transcribe the function: the write log, the collaborator calls, the arena
    bytes and the returned word."""
    strings = strings or STRINGS
    heaps = spec["heaps"]
    blocks = spec["blocks"]
    mem = Mirror(arena, arena_base, image, image_base)
    out = {"created": None, "writes": [], "allocs": [], "heaps": [], "open": [],
           "blocks": [], "close": None, "arena": b"", "eax": 0}

    def write(addr, *args):
        out["writes"].append((FAKE_HANDLE, strings[addr], tuple(args)))

    # ---- the file and the two banners
    out["created"] = [(HANDLE_FILE,) + OPEN_ARGS]
    mem.frame[WORD_HANDLE] = FAKE_HANDLE
    write(0x6D69C0)
    write(0x6D698C)

    # ---- loop A: enumerate one record, allocate it, thread it in
    tmpl = bytearray(0x128)
    index = 0
    taken = 0
    while True:
        if taken < len(heaps):
            fill_template(tmpl, heaps[taken])
            struct.pack_into("<I", tmpl, 0, TAG)
            if mutation == "tag_reset_late":
                struct.pack_into("<I", tmpl, 0, 0)
            slot = heaps[taken]["id"] & M32
            produced = 1
        else:
            slot = 0
            produced = 0
        out["heaps"].append((index, WORD_STREAM, TAG))
        index = slot
        taken += 1
        if not produced:
            break

        args = ALLOC_ARGS
        if mutation == "alloc_size_off":
            args = (RECORD + 0x10,) + ALLOC_ARGS[1:]
        elif mutation == "alloc_flag_zero":
            args = ALLOC_ARGS[:3] + (0,)
        out["allocs"].append(args)
        node = arena_base + (taken - 1) * RECORD
        struct.pack_into("<I", arena, node - arena_base, 0)
        struct.pack_into("<I", arena, node - arena_base + 4, 0)
        if mutation == "node_link_kept":
            # the emulator then takes the unlink branch at 0x45bfcc on a link
            # that points outside the image, so that run faults
            struct.pack_into("<I", arena, node - arena_base, wrap32(~WORD_ANCHOR))
        if mutation != "node_copy_skip":
            span = 0x120 if mutation == "node_copy_len" else 0x128
            arena[node - arena_base + 8:node - arena_base + 8 + span] = tmpl[:span]

        tail = mem.r32(WORD_TAIL)
        if signed(tail) > 0:
            key = struct.unpack_from("<I", tmpl, T_SIZE)[0]
            if mutation == "key_from_id":
                key = struct.unpack_from("<I", tmpl, 4)[0]
            head = mem.r32(tail + R_SIZE)
            if mutation == "key_cmp_strict":
                take_search = head > key
            else:
                take_search = head >= key
            if take_search:
                spot = tail
                for _ in range(STEP_CAP):
                    nxt = mem.r32(spot + R_LINK_N)
                    if signed(nxt) <= 0:
                        break
                    step = mem.r32(nxt + R_SIZE)
                    stop = step < key if mutation == "search_bound_lt" else step <= key
                    if stop:
                        break
                    spot = nxt
                else:
                    raise AssertionError("the search walk ran past the step cap")
                if mutation == "splice_anchor_tail":
                    splice(mem, WORD_BIAS, node, 1, tail)
                elif mutation == "splice_mode_two":
                    splice(mem, WORD_BIAS, node, 2, spot)
                else:
                    splice(mem, WORD_BIAS, node, 1, spot)
                continue

        # behind the tail, with the frame's own bias arithmetic
        mem.w32(node + R_LINK_P, WORD_ANCHOR)
        if mutation != "link_next_skip":
            mem.w32(node + R_LINK_N, tail)
        if signed(tail) < 0:
            target = wrap32(~tail)
        else:
            bias = mem.r32(WORD_BIAS)
            if mutation == "tail_bias_anchor" or signed(bias) < 0:
                bias = wrap32(WORD_ANCHOR - mem.r32(mem.r32(WORD_ANCHOR) + 4))
            target = wrap32(tail + bias)
        if mutation != "tail_store_skip":
            mem.w32(target, node)
        if mutation != "tail_word_skip":
            mem.w32(WORD_TAIL, node)

    # ---- loop B: one line per record, walked from the tail through +4
    write(0x6D6938)
    node = mem.r32(WORD_TAIL)
    if signed(node) <= 0:
        node = 0
    sums = {"size": 0, "blocks": 0, "reserved": 0, "committed": 0, "max": 0, "regions": 0}
    rounds = 0
    while node:
        rounds += 1
        if rounds > STEP_CAP:
            raise AssertionError("the record walk ran past the step cap")
        fields = {k: mem.r32(node + off) for k, off in
                  (("size", R_SIZE), ("blocks", R_BLOCKS), ("reserved", R_RESERVED),
                   ("committed", R_COMMITTED), ("max", R_MAX), ("regions", R_REGIONS))}
        if mutation == "column_swap":
            fields["reserved"], fields["committed"] = fields["committed"], fields["reserved"]
        name = mem.cstr(node + R_NAME)
        line = signed(mem.r32(node + R_LINE))
        out["writes"].append((FAKE_HANDLE, strings[0x6D6910],
                              (signed(fields["size"]), signed(fields["blocks"]),
                               signed(fields["reserved"]), signed(fields["committed"]),
                               signed(fields["max"]), signed(fields["regions"]),
                               name, line)))
        for key in sums:
            if mutation == f"sum_skip_{key}":
                continue
            sums[key] = wrap32(sums[key] + fields[key])
        node = mem.r32(node + R_LINK_N)
        if signed(node) <= 0:
            node = 0

    write(0x6D698C)
    count = 0 if mutation == "heaps_count_skip" else rounds
    write(0x6D68F8, signed(count))
    totals = ((0x6D68E0, "size"), (0x6D68C8, "blocks"), (0x6D68B0, "reserved"),
              (0x6D6898, "committed"), (0x6D6880, "max"), (0x6D6864, "regions"))
    if mutation == "totals_reversed":
        totals = tuple(reversed(totals))
    for addr, key in totals:
        write(addr, signed(sums[key]))
    write(0x6D698C)

    # ---- loop D: the block iterator over the caller's range
    out["open"].append((BLOCK_FILE, BLOCK_LINE))
    stream = FAKE_STREAM
    cursor = 0
    stop = 0
    count = 0
    alloc_total = 0
    size_total = 0
    taken = 0
    while True:
        if taken < len(blocks):
            b = blocks[taken]
            cursor = wrap32(image_base + b["off"])
            fields = (b["f8"] & M32, b["fc"] & M32, b["size"] & M32)
            produced = 1
        else:
            cursor = 0
            fields = (0, 0, 0)
            produced = 0
        out["blocks"].append((stream, stop, cursor) + fields)
        stop = 0 if mutation == "block_stop_zero" else cursor
        taken += 1
        if not produced:
            break

        f8, fc, size = fields
        gate = size > MIN_BLOCK and fc != 0 and f8 != 0
        if mutation == "gate_size_ge":
            gate = size >= MIN_BLOCK and fc != 0 and f8 != 0
        elif mutation == "gate_field_skip":
            gate = size > MIN_BLOCK
        if gate:
            end = wrap32(cursor + size)
            scanning = cursor >= end if mutation == "gate_carry_invert" else cursor < end
            at = cursor
            while scanning and at < end:
                words = tuple(mem.r32(at + 4 * i) for i in range(4))
                hit = words == tuple(reversed(MARKER)) if mutation == "marker_order" \
                    else words == MARKER
                if hit:
                    out["writes"].append((FAKE_HANDLE, strings[0x6D67F0],
                                          (signed(mem.r32(at + 0x14)),
                                           mem.cstr(at + 0x11C), mem.cstr(at + 0x18),
                                           signed(mem.r32(at + 0x10)))))
                    if mutation != "alloc_total_skip":
                        alloc_total = wrap32(alloc_total + mem.r32(at + 0x14))
                    size_total = wrap32(size_total + size)
                    if mutation != "block_count_skip":
                        count += 1
                    break
                at += 4
                if at - cursor > STEP_CAP * 0x100:
                    raise AssertionError("the marker scan ran past the step cap")

    write(0x6D6830, signed(alloc_total))
    write(0x6D681C, signed(size_total))
    write(0x6D6804, signed(count))

    # ---- close, drain the list, put the two words back
    out["close"] = [FAKE_HANDLE]
    if mutation != "detach_skip":
        detach(mem)
    anchor = mem.r32(WORD_ANCHOR)
    if anchor == 0:
        out["eax"] = CLOSE_RET
        out["arena"] = bytes(arena)
        return out
    tail = mem.r32(WORD_TAIL)
    if signed(tail) >= 0:
        bias = wrap32(WORD_ANCHOR - mem.r32(wrap32(anchor) + 4))
        mem.w32(wrap32(tail + bias), anchor)
    else:
        mem.w32(wrap32(~tail), anchor)
    mem.w32(wrap32(anchor) + 4, tail)
    out["arena"] = bytes(arena)
    out["eax"] = tail
    return out


class CaseFailure(Exception):
    pass


class Rig:
    """Hooks the writer, the four iterators and the two imports; records what
    they see. One Rig per Emu, reset per case."""

    def __init__(self, machine):
        self.machine = machine
        self.reset([], [], 0, FAKE_STREAM)
        machine.hook(WRITE_FMT, self.write, 0)
        machine.hook(HEAP_NEXT, self.heap_next, 3)
        machine.hook(SMEM_ALLOC, self.smem_alloc, 4)
        machine.hook(BLOCK_OPEN, self.block_open, 2)
        machine.hook(BLOCK_NEXT, self.block_next, 4)
        for addr, (name, _fn) in list(machine.slots.items()):
            if name == IAT_CREATE:
                machine.slots[addr] = (name, self.create)
            elif name == IAT_CLOSE:
                machine.slots[addr] = (name, self.close_handle)

    def reset(self, heaps, blocks, arena_base, image_base):
        self.heaps = heaps
        self.blocks = blocks
        self.arena_base = arena_base
        self.image_base = image_base
        self.created = []
        self.writes = []
        self.allocs = []
        self.heap_calls = []
        self.open = []
        self.block_calls = []
        self.closed = []
        self.taken = 0
        self.btaken = 0
        self.brk = arena_base

    # ---- the collaborators
    def create(self, machine):
        args = (machine.cstr(machine.arg(0)),) + tuple(machine.arg(i) for i in range(1, 7))
        self.created.append(args)
        return FAKE_HANDLE, 7

    def close_handle(self, machine):
        self.closed.append(machine.arg(0))
        return CLOSE_RET, 1

    def write(self, machine):
        handle = machine.arg(0)
        fmt = machine.cstr(machine.arg(1))
        args = []
        slot = 2
        for ch in conversions(fmt):
            if ch == "%":
                args.append("%")
                continue
            value = machine.arg(slot)
            args.append(machine.cstr(value) if ch == "s" else signed(value))
            slot += 1
        self.writes.append((handle, fmt, tuple(args)))
        return 0

    def heap_next(self, machine):
        index = machine.arg(0)
        slot = machine.arg(1)
        tmpl = machine.arg(2)
        self.heap_calls.append((index, slot, machine.r32(tmpl)))
        if self.taken < len(self.heaps):
            buf = bytearray(0x128)
            fill_template(buf, self.heaps[self.taken])
            struct.pack_into("<I", buf, 0, TAG)
            machine.mu.mem_write(tmpl, bytes(buf))
            machine.w32(slot, self.heaps[self.taken]["id"] & M32)
            self.taken += 1
            return 1
        machine.w32(slot, 0)
        return 0

    def smem_alloc(self, machine):
        self.allocs.append(tuple(machine.arg(i) for i in range(4)))
        ptr = self.brk
        self.brk += RECORD
        return ptr

    def block_open(self, machine):
        self.open.append((machine.cstr(machine.arg(0)), signed(machine.arg(1))))
        return FAKE_STREAM

    def block_next(self, machine):
        args = (machine.arg(0), machine.arg(1), machine.arg(2), machine.arg(3))
        if self.btaken < len(self.blocks):
            b = self.blocks[self.btaken]
            cursor = wrap32(self.image_base + b["off"])
            fields = (b["f8"] & M32, b["fc"] & M32, b["size"] & M32)
            produced = 1
        else:
            cursor = 0
            fields = (0, 0, 0)
            produced = 0
        machine.w32(args[2], cursor)
        machine.w32(args[3] + 0x8, fields[0])
        machine.w32(args[3] + 0xC, fields[1])
        machine.w32(args[3] + 0x10, fields[2])
        self.block_calls.append(args[:2] + (cursor,) + fields)
        self.btaken += 1
        return 1 if produced else 0


def run_case(machine, rig, spec, mutation=None):
    image = build_image(spec)
    arena = machine.alloc(max(len(spec["heaps"]), 1) * RECORD + 0x20)
    image_base = machine.alloc(len(image) + IMAGE_PAD)
    machine.mu.mem_write(image_base, image)
    rig.reset(spec["heaps"], spec["blocks"], arena, image_base)

    try:
        eax = machine.call(FUNC, limit=CALL_LIMIT)
    except (RuntimeError, SystemExit) as e:
        raise CaseFailure(f"the emulator run failed: {e}") from None
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    want_esp = emu.STACK + emu.STACK_SIZE - 0x1000
    if esp != want_esp:
        raise CaseFailure(f"stack dirty after return: {esp:#x}, want {want_esp:#x}")

    got = {"created": rig.created, "writes": rig.writes, "allocs": rig.allocs,
           "heaps": rig.heap_calls, "open": rig.open, "blocks": rig.block_calls,
           "close": rig.closed, "arena": machine.read(arena, len(spec["heaps"]) * RECORD),
           "eax": eax}
    try:
        want = model(spec, mutation, arena_base=arena, image_base=image_base,
                     arena=bytearray(len(spec["heaps"]) * RECORD), image=image)
    except AssertionError as e:
        raise CaseFailure(f"the model diverged: {e}") from None

    for key in ("created", "writes", "allocs", "heaps", "open", "blocks", "close", "arena", "eax"):
        if got[key] != want[key]:
            raise CaseFailure(f"{key} differs:\n  got  {got[key]!r}\n  want {want[key]!r}")


MUTATIONS = [
    "tag_reset_late",
    "alloc_size_off",
    "alloc_flag_zero",
    "node_link_kept",
    "node_copy_len",
    "node_copy_skip",
    "key_from_id",
    "key_cmp_strict",
    "search_bound_lt",
    "splice_mode_two",
    "splice_anchor_tail",
    "link_next_skip",
    "tail_word_skip",
    "tail_bias_anchor",
    "column_swap",
    "sum_skip_size",
    "sum_skip_blocks",
    "heaps_count_skip",
    "totals_reversed",
    "gate_size_ge",
    "gate_field_skip",
    "gate_carry_invert",
    "marker_order",
    "alloc_total_skip",
    "block_count_skip",
    "block_stop_zero",
    "detach_skip",
]


def fixed_cases():
    """Cases whose name says what they cover; a mutant has to fall to one of
    these rather than to a random draw."""
    return [
        ("no records, no blocks", {"heaps": [], "blocks": []}),
        ("one record", {"heaps": [heap(1, 0x400)], "blocks": []}),
        ("records appended at the tail",
         {"heaps": [heap(1, 0x100), heap(2, 0x300), heap(3, 0x400)], "blocks": []}),
        ("records spliced behind the tail",
         {"heaps": [heap(1, 0x400), heap(2, 0x200), heap(3, 0x300)], "blocks": []}),
        ("the search walk steps twice",
         {"heaps": [heap(1, 0x100), heap(2, 0x300), heap(3, 0x400), heap(4, 0x400),
                    heap(5, 0x300), heap(6, 0x200)], "blocks": []}),
        ("one block under the size gate",
         {"heaps": [heap(1, 0x400)], "blocks": [block(0, 0, 0x220)]}),
        ("one block at the size gate",
         {"heaps": [heap(1, 0x400)], "blocks": [block(0, 0, 0x221)]}),
        ("the marker sits inside the block",
         {"heaps": [], "blocks": [block(0, 0x40, 0x300, line=0x11, alloc=0x990)]}),
        ("two blocks, the second skipped",
         {"heaps": [], "blocks": [block(0, 0, 0x300, alloc=0x110),
                                  block(0x400, 0, 0x220, alloc=0x220)]}),
        ("two blocks both matched",
         {"heaps": [], "blocks": [block(0, 0, 0x300, alloc=0x110),
                                  block(0x400, 0x20, 0x400, alloc=0x220)]}),
        ("a block with a null field",
         {"heaps": [], "blocks": [block(0, 0, 0x300, f8=0)]}),
    ]


def random_case(rng):
    heaps = [heap(rng.randrange(1, 9999), rng.choice([0, 1, 0x40, 0x100, 0x400, 0x1000,
                                                      rng.randrange(0, 0x4000)]))
             for _ in range(rng.randrange(0, 9))]
    blocks = []
    off = 0
    for _ in range(rng.randrange(0, 6)):
        size = rng.choice([0, 0x100, 0x220, 0x221, 0x300, rng.randrange(0x221, 0x600)])
        blocks.append(block(off, 4 * rng.randrange(0, 8), size,
                            line=rng.randrange(0, 999), alloc=rng.randrange(0, 0x10000),
                            f8=rng.choice([1, 0]), fc=rng.choice([2, 0])))
        off += max(size, 0x140) + 0x20
    return {"heaps": heaps, "blocks": blocks}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    strings = load_strings(exe)
    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    fixed = fixed_cases()
    specs = [(label, spec) for label, spec in fixed]
    specs += [(f"random {i}", random_case(rng)) for i in range(max(0, args.count - len(fixed)))]

    failures = 0
    for index, (label, spec) in enumerate(specs):
        try:
            run_case(machine, rig, spec)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {index} ({label}): FAIL: {e}")
    if failures:
        raise SystemExit(f"{failures} of {len(specs)} cases failed")
    print(f"{len(specs)} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, (label, spec) in enumerate(specs):
                try:
                    run_case(machine, rig, spec, mutation=mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = index
                    break
            if caught_at is None:
                uncaught.append(mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
            elif caught_at >= len(fixed):
                uncaught.append(mutation)
                print(f"mutant {mutation}: only caught at case {caught_at}, not by a fixed case")
            else:
                print(f"mutant {mutation}: caught by case {caught_at} ({specs[caught_at][0]})")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()