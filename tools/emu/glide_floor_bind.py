# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0050fad0 (glide_floor_bind) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python glide_floor_bind.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0050fad0

The floor bind of glFloorCache.cpp, the twin of the subtile's FUN_0050fbd0.
video-drivers.md:495 describes it: the tile's block records are read first, a
negative floor id is fatal (0xd8), a zero id decodes the pixels and takes a slot
(fatal 0xe5 or 0xe6), the tile becomes the node's owner and Glide downloads the
mip-map; otherwise the slot is only marked used. Read from the disassembly
(248 bytes, 0x50fad0..0x50fbc8) and run by this oracle.
Re-check with `"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript
Disasm 0x50fad0 0x50fbc8`.

Thiscall: ECX the floor or roof tile, no stack word, a plain `RET`; EAX is 1 once
the bind ran and 0 when the tile has no block records.

    PUSH ESI ; PUSH EDI ; XOR EDI,EDI ; PUSH EDI ; MOV ESI,ECX
    PUSH 1 ; PUSH ESI ; CALL 0x5fdea0                 ; the tile's block records, RET 0xc
    TEST EAX,EAX ; JZ done                            ; no records: answer 0
    MOVZX EAX,word ptr [ESI+0x42] ; TEST AX,AX ; JGE ok
      PUSH 0xd8 ; JMP report                          ; a negative id is fatal
    ok: JNZ reuse                                     ; a nonzero id skips the decode
      MOV EAX,[0x880c00] ; PUSH EAX ; PUSH ESI ; CALL 0x50f980   ; decode, RET 8
      MOV ECX,0x87eb68 ; CALL 0x50f820                ; take a slot; EAX the id
      MOV word ptr [ESI+0x42],AX
      MOVSX EAX,AX ; LEA ECX,[EAX-1] ; TEST ECX,ECX ; JGE bound
        PUSH 0xe5 ; JMP report                        ; the slot getter answered 0
      bound: CMP ECX,[0x87eb6c] ; JL store
        PUSH 0xe6 ; JMP report                        ; past the cache's count
      store: MOV EDX,[0x87eb84] ; LEA ECX,[EAX+EAX*4]
        MOV [EDX+ECX*4-0xc],ESI                       ; the tile becomes the node's owner
        MOVSX EAX,word ptr [ESI+0x42] ; MOV ECX,[0x87eb84]
        MOV EDX,[0x880bf8] ; PUSH 0x72f6bc ; LEA EAX,[EAX+EAX*4]
        MOV ESI,[ECX+EAX*4-0x10]                      ; the node's address
        PUSH 3 ; PUSH ESI ; PUSH EDX ; CALL [0x87eab8] ; grTexDownloadMipMap
        JMP source
    reuse: MOVSX EDX,AX ; MOV ECX,0x87eb68 ; CALL 0x50f670        ; mark the slot used
      MOVSX EAX,word ptr [ESI+0x42] ; MOV ECX,[0x87eb84]
      LEA EAX,[EAX+EAX*4] ; MOV ESI,[ECX+EAX*4-0x10]
    source: MOV EDX,[0x880bf8] ; PUSH 0x72f6bc ; PUSH 3 ; PUSH ESI ; PUSH EDX
      CALL [0x87eb98]                                 ; grTexSource
      MOV ECX,[0x880bf8] ; CALL 0x509460              ; the tex-combine state setter
      MOV EDI,1
    done: MOV EAX,EDI ; POP EDI ; POP ESI ; RET

The one caller (XrefsTo, measured 2026-12-27) is FUN_0050d6a0 at 0x50d6a6, the
floor or roof tile upload glide_floor_tile (video-drivers.md:436) reads.

## The oracle

The two Glide pointers at 0x87eab8 and 0x87eb98 get fake slots, the five local
helpers are hooked and the diagnostic trio is hooked so a fatal case can be
compared. Each case plants a tile id, a cache count, the slot getter's answer and
three distinct globals, then compares the call log, the tile's written word, the
owner word the bind stores and the registers against a model of the branches. The
node array is a ramp across the mapped heap, so a wrong index or stride changes
the word the Glide calls are logged with. Fixed cases cover a tile with no block
records, a negative id and the most negative one, a zero id whose slot comes back
0 or past the count, a zero id that binds and one that binds the last slot, a
nonzero id, the first id, the last id, an id past the count, an empty cache, an
id word that wraps past 0x8000 and an id of 0x7fff; random padding brings the
total to 60. Planted defects cover the records answer and its two arguments, the
sign test, the three fatal codes, the decode call and its buffer, the slot
getter's header, both slot tests, the id word's store and its offset, the owner
store's offset and its presence, the download's table, level count and presence,
the mark-used call and its header, the source call and its texture, the tail's
state and its presence, the node stride and the returned answer. No counterpart
in d2d: glFloorCache's Glide layer is not ported.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x50FAD0
NAME = "glide_floor_bind"

TILE_ID = 0x42                 # the tile's floor slot id word
TILE_SIZE = 0x60               # the rig's tile record
NODE_STRIDE = 0x14             # the cache's node size
CACHE_HEADER = 0x87EB68        # the floor cache header
CACHE_COUNT = 0x87EB6C         # header + 4, the cache's slot count
NODE_TABLE = 0x87EB84          # header + 0x1c, the node array
FLOOR_BUFFER = 0x880C00        # the 0x8000-byte floor decode buffer
SUBTILE_BUFFER = 0x880BFC      # the subtile's buffer, what a wrong word would read
TEXTURE = 0x880BF8             # the texture word both Glide calls take
DOWNLOAD_SLOT = 0x87EAB8       # grTexDownloadMipMap (video-drivers.md:318)
SOURCE_SLOT = 0x87EB98         # grTexSource (video-drivers.md:329)
MIP_TABLE = 0x72F6BC           # the floor's mip-map table
EMPTY_STRING = 0x6CC837        # the empty format string the report takes

BLOCK_RECORDS = 0x5FDEA0       # FUN_005fdea0, the tile's block records (RET 0xc)
DECODE = 0x50F980              # FUN_0050f980, the floor pixel decode (RET 8)
TAKE_SLOT = 0x50F820           # FUN_0050f820, take a free floor slot
MARK_USED = 0x50F670           # FUN_0050f670, move a slot to the used tail
COMBINE = 0x509460             # FUN_00509460, the tex-combine state setter
ASSERT_ADDRESS = 0x408090      # FUN_00408090, answers the caller's address
REPORT = 0x408A60              # FUN_00408a60, the internal-error report
EXIT_NOW = 0x681E09            # FUN_00681e09, the CRT exit

REASON_NEGATIVE = 0xD8
REASON_NO_SLOT = 0xE5
REASON_PAST_COUNT = 0xE6
FATAL_RETURN = 0xF00DBEEF      # what the exit hook hands back
ASSERT_ANSWER = 0xCAFEBABE     # what the caller-address hook hands back

MASK = 0xFFFFFFFF
CALL_LIMIT = 20000

TILE_FILL = 0xC7C70000         # the word the rig's tile starts with
NODE_FILL = 0x5A5A0000         # the word the rig's node region starts with
NODE_STEP = 7                  # how much each dword of that region adds
NODE_REGION = 0x400000         # the rig's node region size
NODE_BIAS = 0x100000           # where the node table sits inside that region
OWNER_OFFSET = 4               # the node's owner word, four bytes past its address
ESI_KEEP = 0xDEADBEEF          # the incoming ESI the epilogue must restore
EDI_KEEP = 0xFEEDFACE          # the incoming EDI the epilogue must restore

MUTATIONS = ("records_answer_ignored", "records_flag_wrong",
             "records_third_wrong", "sign_test_dropped", "sign_test_inverted",
             "negative_code_wrong", "decode_dropped", "decode_buffer_wrong",
             "take_header_wrong", "no_slot_code_wrong",
             "past_count_code_wrong", "past_count_test_inverted",
             "id_word_store_dropped", "id_word_offset_wrong",
             "owner_offset_wrong", "owner_store_dropped",
             "download_table_wrong", "download_levels_wrong",
             "download_dropped", "mark_used_dropped", "mark_used_header_wrong",
             "source_dropped", "source_texture_wrong", "combine_state_wrong",
             "combine_dropped", "node_stride_wrong", "answer_zero")

mutation = None
GAME_EXE = None
RIG = None                       # the rig the model reads the tile's address from


class CaseFailure(Exception):
    pass


def fixed_specs():
    """The cases that pin each branch and both sides of each comparison."""
    cases = [
        # no block records: the bind answers 0 without touching the tile
        {"tag": "no block records", "blocks": 0, "id": 3, "count": 4,
         "slot": 1, "texture": 0x11110000, "floor": 0x22220000,
         "subtile": 0x33330000},
        {"tag": "no block records, a negative id", "blocks": 0, "id": -1,
         "count": 4, "slot": 1, "texture": 0x11110100, "floor": 0x22220100,
         "subtile": 0x33330100},
        # a negative id is fatal before anything else runs
        {"tag": "a negative id", "blocks": 1, "id": -1, "count": 4, "slot": 1,
         "texture": 0x11110200, "floor": 0x22220200, "subtile": 0x33330200},
        {"tag": "the most negative id", "blocks": 1, "id": -0x8000,
         "count": 4, "slot": 1, "texture": 0x11110300, "floor": 0x22220300,
         "subtile": 0x33330300},
        # a zero id decodes; the slot getter answers 0 and the bind raises 0xe5
        {"tag": "a zero id with no slot", "blocks": 1, "id": 0, "count": 4,
         "slot": 0, "texture": 0x11110400, "floor": 0x22220400,
         "subtile": 0x33330400},
        # the slot comes back past the count and the bind raises 0xe6
        {"tag": "a zero id past the count", "blocks": 1, "id": 0, "count": 4,
         "slot": 5, "texture": 0x11110500, "floor": 0x22220500,
         "subtile": 0x33330500},
        {"tag": "a zero id one past the count", "blocks": 1, "id": 0,
         "count": 4, "slot": 0x8000, "texture": 0x11110600,
         "floor": 0x22220600, "subtile": 0x33330600},
        # a zero id that binds: the owner store and the download run
        {"tag": "a zero id that binds", "blocks": 1, "id": 0, "count": 4,
         "slot": 1, "texture": 0x11110700, "floor": 0x22220700,
         "subtile": 0x33330700},
        {"tag": "a zero id binding the last slot", "blocks": 1, "id": 0,
         "count": 4, "slot": 4, "texture": 0x11110800, "floor": 0x22220800,
         "subtile": 0x33330800},
        # a nonzero id only marks its slot used
        {"tag": "a nonzero id", "blocks": 1, "id": 2, "count": 4, "slot": 0,
         "texture": 0x11110900, "floor": 0x22220900, "subtile": 0x33330900},
        {"tag": "the first id", "blocks": 1, "id": 1, "count": 4, "slot": 0,
         "texture": 0x11110A00, "floor": 0x22220A00, "subtile": 0x33330A00},
        {"tag": "the last id", "blocks": 1, "id": 4, "count": 4, "slot": 0,
         "texture": 0x11110B00, "floor": 0x22220B00, "subtile": 0x33330B00},
        {"tag": "an id past the count", "blocks": 1, "id": 9, "count": 4,
         "slot": 0, "texture": 0x11110C00, "floor": 0x22220C00,
         "subtile": 0x33330C00},
        # an empty cache: a zero id binds slot 1 of a count-0 cache
        {"tag": "an empty cache", "blocks": 1, "id": 0, "count": 0, "slot": 1,
         "texture": 0x11110D00, "floor": 0x22220D00, "subtile": 0x33330D00},
        # the id word wraps past 0x8000 and reads as negative
        {"tag": "a wrapped id", "blocks": 1, "id": 0x8000, "count": 4,
         "slot": 1, "texture": 0x11110E00, "floor": 0x22220E00,
         "subtile": 0x33330E00},
        {"tag": "an id of 0x7fff", "blocks": 1, "id": 0x7FFF, "count": 3,
         "slot": 0, "texture": 0x11110F00, "floor": 0x22220F00,
         "subtile": 0x33330F00},
    ]
    return cases


def random_spec(rng):
    """Random ids around zero and the count, random slot answers."""
    return {
        "tag": "random",
        "blocks": rng.choice([0, 1, 1, 1]),
        "id": rng.choice([0, 1, -1, 0x7FFF, 0x8000, rng.getrandbits(16)]),
        "count": rng.choice([0, 1, 4, rng.randrange(8)]),
        "slot": rng.choice([0, 1, 4, rng.randrange(8), rng.getrandbits(16)]),
        "texture": rng.getrandbits(32),
        "floor": rng.getrandbits(32),
        "subtile": rng.getrandbits(32),
    }


def planted(spec):
    """The three globals the body loads, each with its own value."""
    return ((TEXTURE, spec["texture"]), (FLOOR_BUFFER, spec["floor"]),
            (SUBTILE_BUFFER, spec["subtile"]), (CACHE_COUNT, spec["count"]))


def sign16(value):
    """MOVSX EAX,word ptr [...] / MOVSX EDX,AX: the low half of a word, signed."""
    value &= 0xFFFF
    return value - 0x10000 if value >= 0x8000 else value


def node_value(index):
    """The dword the rig's node region holds at this index."""
    return (NODE_FILL + index * NODE_STEP) & MASK

TILE_FILL_BYTES = b"".join(((TILE_FILL + index * 0x101) & MASK).to_bytes(4, "little")
                           for index in range(TILE_SIZE // 4))
NODE_RAMP = b"".join(node_value(index).to_bytes(4, "little")
                     for index in range(NODE_REGION // 4))


def node_read(id_word, stride=NODE_STRIDE):
    """What the node array holds at this id, the value the Glide calls take.

    The body reads [table + id*stride - 0x10] after sign-extending the id, so
    the address is table + id*stride - 0x10 and the value is whatever the rig's
    node region holds there.
    """
    return node_value((NODE_BIAS + sign16(id_word) * stride - 0x10) // 4)


def owner_index(id_word, offset=OWNER_OFFSET, stride=NODE_STRIDE):
    """Which dword of the node region the bind stores the tile into."""
    return (NODE_BIAS + sign16(id_word) * stride - 0x10 + offset) // 4


class Result:
    """What the model expects one case to leave behind."""

    def __init__(self, eax, calls, tile_writes, owner):
        self.eax = eax
        self.calls = list(calls)
        self.tile_writes = tile_writes
        self.owner = owner


def model(spec):
    """The calls the branches make, in order, and what the run leaves behind.

    The exit hook answers instead of leaving the process, so a fatal case falls
    through to the JNZ at 0x50fb0f and runs the reuse arm with EAX the exit
    hook's answer; the model follows that fall-through. The node read reloads
    the tile's id word, which the bind arm overwrites with the slot it took, so
    each branch tracks its own value for that read.
    """
    calls = []
    raw = spec["id"] & 0xFFFF                  # MOVZX EAX,word ptr [ESI+0x42]
    writes = {TILE_ID: raw}
    stride = 0x18 if mutation == "node_stride_wrong" else NODE_STRIDE

    def trio(reason):
        calls.append(("assert", reason))
        calls.append(("report", EMPTY_STRING, ASSERT_ANSWER, reason))
        calls.append(("exit", (-1) & MASK))

    def mark(id_word):
        header = CACHE_HEADER + 0x1C if mutation == "mark_used_header_wrong" \
            else CACHE_HEADER
        if mutation != "mark_used_dropped":
            calls.append(("mark", header, sign16(id_word) & MASK))

    def source(id_word, texture):
        # 0x50fb9e reloads the texture word for grTexSource; a wrong word here
        # would hand the call the subtile buffer instead
        if mutation == "source_texture_wrong":
            texture = spec["subtile"]
        if mutation != "source_dropped":
            calls.append(("source", texture, node_read(id_word, stride), 3,
                          MIP_TABLE))

    def combine():
        # the tail takes the texture word again as the tex-combine state
        state = spec["floor"] if mutation == "combine_state_wrong" \
            else spec["texture"]
        if mutation != "combine_dropped":
            calls.append(("combine", state))

    flag = 2 if mutation == "records_flag_wrong" else 1
    third = 1 if mutation == "records_third_wrong" else 0
    calls.append(("records", RIG.tile, flag, third))
    blocks = 1 if mutation == "records_answer_ignored" else spec["blocks"]
    if blocks == 0:
        return Result(0, calls, writes, None)

    signed = sign16(raw)
    if mutation == "sign_test_dropped":
        negative = False
    elif mutation == "sign_test_inverted":
        negative = signed >= 0
    else:
        negative = signed < 0
    if negative:
        trio(REASON_NO_SLOT if mutation == "negative_code_wrong"
             else REASON_NEGATIVE)
        # the fall-through marks the exit hook's answer's low half used, then
        # reads the node of the tile's own untouched id word
        mark(FATAL_RETURN & 0xFFFF)
        source(raw, spec["texture"])
        combine()
        return Result(1, calls, writes, None)

    if raw == 0:
        # 0x50fb11 loads the decode's destination from the floor buffer word;
        # the model reads it from the spec so a wrong word shows up
        buffer = spec["subtile"] if mutation == "decode_buffer_wrong" \
            else spec["floor"]
        if mutation != "decode_dropped":
            calls.append(("decode", RIG.tile, buffer))
        header = CACHE_HEADER + 0x1C if mutation == "take_header_wrong" \
            else CACHE_HEADER
        calls.append(("take", header))
        slot = spec["slot"]
        stored = raw if mutation == "id_word_store_dropped" else slot & MASK
        offset = 0x44 if mutation == "id_word_offset_wrong" else TILE_ID
        writes = {offset: stored}
        signed_slot = sign16(stored)
        if signed_slot - 1 < 0:
            trio(REASON_PAST_COUNT if mutation == "no_slot_code_wrong"
                 else REASON_NO_SLOT)
            mark(FATAL_RETURN & 0xFFFF)
            source(stored, spec["texture"])
            combine()
            return Result(1, calls, writes, None)
        count = spec["count"]
        over = (signed_slot - 1) >= count
        if mutation == "past_count_test_inverted":
            over = not over
        if over:
            trio(REASON_NEGATIVE if mutation == "past_count_code_wrong"
                 else REASON_PAST_COUNT)
            mark(FATAL_RETURN & 0xFFFF)
            source(stored, spec["texture"])
            combine()
            return Result(1, calls, writes, None)
        if mutation != "owner_store_dropped":
            owner = owner_index(stored, 8 if mutation == "owner_offset_wrong"
                                else OWNER_OFFSET, stride)
        else:
            owner = None
        table = 0x72F6A8 if mutation == "download_table_wrong" else MIP_TABLE
        levels = 4 if mutation == "download_levels_wrong" else 3
        if mutation != "download_dropped":
            calls.append(("download", spec["texture"], node_read(stored, stride),
                          levels, table))
        source(stored, spec["texture"])
        combine()
        return Result(1, calls, writes, owner)

    mark(raw)
    source(raw, spec["texture"])
    combine()
    return Result(1, calls, writes, None)




class Rig:
    """One emulator with the helpers hooked and the two Glide pointers faked."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.spec = None
        self.tile = machine.alloc(TILE_SIZE)
        # the node array sits inside the mapped heap, so a negative index from a
        # sign-extended id still reads mapped memory
        self.nodes = machine.alloc(NODE_REGION)
        self.floor = machine.alloc(0x40)
        self.subtile = machine.alloc(0x40)
        machine.w32(NODE_TABLE, self.nodes + NODE_BIAS)
        machine.w32(FLOOR_BUFFER, self.floor)
        machine.w32(SUBTILE_BUFFER, self.subtile)
        machine.hook(BLOCK_RECORDS, self.on_records, 3)
        machine.hook(DECODE, self.on_decode, 2)
        machine.hook(TAKE_SLOT, self.on_take, 0)
        machine.hook(MARK_USED, self.on_mark, 0)
        machine.hook(COMBINE, self.on_combine, 0)
        machine.hook(ASSERT_ADDRESS, self.on_assert, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT_NOW, self.on_exit, 1)
        self.fake(DOWNLOAD_SLOT, "grTexDownloadMipMap", 4, self.on_download)
        self.fake(SOURCE_SLOT, "grTexSource", 4, self.on_source)

    def fake(self, slot, name, nstack, handler):
        """Point a Glide function pointer at a stub of this rig's.

        A `CALL dword ptr [slot]` reads the slot's own dword, so the stub's
        address goes into the slot; a JMP over the slot would leave the call
        reading the JMP's bytes as its target.
        """
        address = emu.STUB + 16 * (len(self.machine.slots) + 1)
        self.machine.slots[address] = (name, lambda e: (handler(e), nstack))
        self.machine.w32(slot, address)

    def reset(self, spec):
        self.events = []
        self.spec = spec
        for address, value in planted(spec):
            self.machine.w32(address, value & MASK)
        self.machine.mu.mem_write(self.tile, TILE_FILL_BYTES)
        self.machine.w32(self.tile + TILE_ID, spec["id"] & 0xFFFF)
        self.tile_before = bytes(self.machine.read(self.tile, TILE_SIZE))
        # a ramp across the region, so a wrong index or stride shows up in the
        # value the Glide calls are logged with
        self.machine.mu.mem_write(self.nodes, NODE_RAMP)

    def on_records(self, machine):
        self.events.append(("records", machine.arg(0), machine.arg(1),
                            machine.arg(2)))
        return self.spec["blocks"] & MASK

    def on_decode(self, machine):
        self.events.append(("decode", machine.arg(0), machine.arg(1)))
        return 0

    def on_take(self, machine):
        self.events.append(("take", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.spec["slot"] & MASK

    def on_mark(self, machine):
        self.events.append(("mark", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX) & MASK))
        return 0

    def on_assert(self, machine):
        self.events.append(("assert", machine.arg(0)))
        return ASSERT_ANSWER

    def on_report(self, machine):
        self.events.append(("report", machine.arg(0), machine.arg(1),
                            machine.arg(2)))
        return 0

    def on_exit(self, machine):
        self.events.append(("exit", machine.arg(0)))
        return FATAL_RETURN

    def on_download(self, machine):
        self.events.append(("download", machine.arg(0), machine.arg(1),
                            machine.arg(2), machine.arg(3)))
        return 0

    def on_source(self, machine):
        self.events.append(("source", machine.arg(0), machine.arg(1),
                            machine.arg(2), machine.arg(3)))
        return 0

    def on_combine(self, machine):
        self.events.append(("combine", machine.mu.reg_read(UC_X86_REG_ECX)))
        return 0


def check_one(machine, rig, spec):
    """Run one case and compare the call log, the words and the registers."""
    global RIG
    RIG = rig
    rig.reset(spec)
    try:
        machine.call(FUNC, ecx=rig.tile, limit=CALL_LIMIT,
                     regs={"esi": ESI_KEEP, "edi": EDI_KEEP})
    except Exception as err:  # noqa: BLE001 - any fault of the run is a difference
        raise CaseFailure(
            f"the run faulted at {machine.mu.reg_read(UC_X86_REG_EIP):#x} "
            f"({err}); the model expected no fault") from None
    want = model(spec)
    diffs = []
    if rig.events != want.calls:
        diffs.append(f"the calls were {rig.events}, the model wants {want.calls}")
    mu = machine.mu
    # the tile keeps its fill everywhere but the word the bind writes
    tile = bytes(machine.read(rig.tile, TILE_SIZE))
    expected = bytearray(rig.tile_before)
    for offset, value in want.tile_writes.items():
        expected[offset:offset + 2] = (value & 0xFFFF).to_bytes(2, "little")
    if tile != bytes(expected):
        for index in range(TILE_SIZE):
            if tile[index] != expected[index]:
                diffs.append(f"the tile byte at +{index:#x} left at "
                             f"{tile[index]:#x}, the model wants "
                             f"{expected[index]:#x}")
                break
    # the bind arm stores the tile as the node's owner; the other arms have no
    # node to write
    if want.owner is None:
        left = bytes(machine.read(rig.nodes, NODE_REGION))
        if left != NODE_RAMP:
            index = next(i for i in range(0, NODE_REGION, 4)
                         if left[i:i + 4] != NODE_RAMP[i:i + 4])
            diffs.append(f"the node region changed at index {index // 4}, the "
                         f"model wants no store")
    else:
        slot = rig.nodes + want.owner * 4
        if machine.r32(slot) != rig.tile:
            diffs.append(f"the node's owner word left at {machine.r32(slot):#x}, "
                         f"the model wants the tile at {rig.tile:#x}")
    # the epilogue pops ESI and EDI, so both come back as they arrived, and the
    # function touches neither EBX nor EBP
    for name, register, keep in (("ESI", UC_X86_REG_ESI, ESI_KEEP),
                                 ("EDI", UC_X86_REG_EDI, EDI_KEEP)):
        got = mu.reg_read(register)
        if got != keep:
            diffs.append(f"{name} came back as {got:#x}, the model wants {keep:#x}")
    for name, register in (("EBX", UC_X86_REG_EBX), ("EBP", UC_X86_REG_EBP)):
        if mu.reg_read(register) != 0:
            diffs.append(f"{name} came back as {mu.reg_read(register):#x}")
    # the function ends on its plain RET, which leaves ESP four above the entry
    want_esp = emu.STACK + emu.STACK_SIZE - 0x1000
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != want_esp:
        diffs.append(f"ESP left at {esp:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    # EAX is 1 once the bind ran and 0 when the tile has no block records
    if mu.reg_read(UC_X86_REG_EAX) != (0 if mutation == "answer_zero"
                                       else want.eax):
        diffs.append(f"EAX came back as {mu.reg_read(UC_X86_REG_EAX):#x}, the "
                     f"model wants {want.eax:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))
    return len(rig.events)


def check(machine, count, rig=None):
    """Run the fixed specs and random padding up to count on one rig."""
    global mutation
    rig = rig or Rig(machine)
    specs = fixed_specs()
    rng = random.Random(20261227)
    while len(specs) < count:
        specs.append(random_spec(rng))
    for spec in specs:
        check_one(machine, rig, spec)
    return len(specs)


def mutants(machine, count):
    """Run the planted defects one at a time; each must be caught.

    The emulator the base run used serves the whole sweep: the rig's hooks are
    written into the code once, and a second machine would exhaust unicorn's
    dynamic translator buffer under the oracle's memory cap.
    """
    global mutation
    rig = Rig(machine)
    for name in MUTATIONS:
        mutation = name
        try:
            check(machine, count, rig)
        except CaseFailure as err:
            print(f"caught: {name} ({err})"[:190], flush=True)
        else:
            raise SystemExit(f"NOT CAUGHT: {name}")
    mutation = None
    print("mutants ok")


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then each defect)."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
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
    count = max(args.count, len(fixed_specs()))
    global GAME_EXE
    GAME_EXE = exe
    machine = emu.Emu(str(exe))
    print(f"ok: {check(machine, count)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        mutants(machine, count)


if __name__ == "__main__":
    main()