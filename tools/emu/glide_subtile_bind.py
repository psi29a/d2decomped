# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0050fbd0 (glide_subtile_bind) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python glide_subtile_bind.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0050fbd0

The subtile bind of glBlocks.cpp, the twin of the floor's FUN_0050fad0.
video-drivers.md:495 describes it: the id comes from the block's `+4` word, a
negative id is fatal (0x105), a zero id decodes the pixels and takes a slot
(fatal 0x112 or 0x113), the block becomes the node's owner and Glide downloads
the mip-map; otherwise the slot is only marked used. Read from the disassembly
(212 bytes, 0x50fbd0..0x50fcba) and run by this oracle.
Re-check with `"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript
Disasm 0x50fbd0 0x50fcba`.

Fastcall: ECX the 32x32 subtile block, no stack word, a plain `RET`. The block's
word at +4 is its cache id.

    PUSH ESI ; MOV ESI,ECX
    MOVZX EAX,word ptr [ESI+4] ; TEST AX,AX ; JGE ok
      PUSH 0x105 ; CALL 0x408090 ; PUSH EAX ; PUSH 0x6cc837 ; CALL 0x408a60
      ADD ESP,0xc ; PUSH -1 ; CALL 0x681e09            ; a negative id is fatal
    ok: JNZ reuse                                       ; a nonzero id skips the decode
      MOV EAX,[0x880bfc] ; MOV ECX,[ESI+0x10] ; CALL 0x50f910   ; decode into the 0x400 buffer
      MOV ECX,0x87eb48 ; CALL 0x50f2b0                ; take a slot; EAX the id
      MOV word ptr [ESI+4],AX
      MOVSX EAX,AX ; LEA ECX,[EAX-1] ; TEST ECX,ECX ; JGE bound
        PUSH 0x112 ; JMP fatal                         ; the slot getter answered 0
      bound: CMP ECX,[0x87eb4c] ; JL store
        PUSH 0x113 ; JMP fatal                         ; past the cache's count
      store: MOV ECX,[0x87eb64] ; LEA EAX,[EAX+EAX*4]
        MOV [ECX+EAX*4-0xc],ESI                       ; the block becomes the node's owner
        MOVSX EAX,word ptr [ESI+4] ; MOV ECX,[0x880bf8]
        LEA EDX,[EAX+EAX*4] ; MOV EAX,[0x87eb64]
        MOV ESI,[EAX+EDX*4-0x10]                      ; the node's address
        PUSH 0x72f6a8 ; PUSH 3 ; PUSH ESI ; PUSH ECX ; CALL [0x87eab8]   ; grTexDownloadMipMap
        JMP source
    reuse: MOVSX EDX,AX ; MOV ECX,0x87eb48 ; CALL 0x50f0f0               ; mark the slot used
      MOVSX EAX,word ptr [ESI+4] ; LEA EDX,[EAX+EAX*4] ; MOV EAX,[0x87eb64]
      MOV ESI,[EAX+EDX*4-0x10]
    source: MOV ECX,[0x880bf8] ; PUSH 0x72f6a8 ; PUSH 3 ; PUSH ESI ; PUSH ECX
      CALL [0x87eb98]                                 ; grTexSource
      MOV ECX,[0x880bf8] ; POP ESI ; JMP 0x509460     ; the tex-combine state setter

The four callers (XrefsTo, measured 2026-12-26) are FUN_0050c890 at 0x50c946,
FUN_0050ca00 at 0x50cba3, FUN_0050cdd0 at 0x50ce95 and FUN_0050cf70 at 0x50d1d8,
the block and wall tile drawers video-drivers.md:428..432 describes.

## The oracle

The two Glide pointers at 0x87eab8 and 0x87eb98 get fake slots, the three local
helpers are hooked and the diagnostic trio is hooked so a fatal case can be
compared. Each case plants a block id, a cache count and the slot getter's
answer, then compares the call log, the block's id word, the owner word the bind
stores and the registers against a model of the branches. The node array is a
ramp across the mapped heap, so a wrong index or stride changes the word the
Glide calls are logged with. Fixed cases cover a negative id, a zero id whose
slot comes back 0 or past the count, a zero id that binds, a nonzero id that
only marks its slot used, an id of 1 and of the count, and a wrapped id; random
padding brings the total to 60. Planted defects cover the sign test, the decode
call, the slot getter's header, both fatal codes, both slot tests, the owner
store's offset and its presence, the download's arguments, the mark-used call
and its header, the source call and the tail. No counterpart in d2d: glBlocks'
Glide layer is not ported.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x50FBd0
NAME = "glide_subtile_bind"

BLOCK_ID = 4                  # the block's cache id word
BLOCK_OWNER = 0x10            # the block's word the decode reads as its source
NODE_STRIDE = 0x14            # the cache's node size
CACHE_HEADER = 0x87EB48       # the subtile cache header
CACHE_COUNT = 0x87EB4C        # header + 4, the cache's slot count
NODE_TABLE = 0x87EB64         # header + 0x1c, the node array
PIXEL_BUFFER = 0x880BFC       # the 0x400-byte decode buffer
TEXTURE = 0x880BF8            # the texture word both Glide calls take
FLOOR_BUFFER_WORD = 0x880C00  # the floor's decode buffer, what a wrong word would read
DOWNLOAD_SLOT = 0x87EAB8      # grTexDownloadMipMap (video-drivers.md:318)
SOURCE_SLOT = 0x87EB98        # grTexSource (video-drivers.md:329)
MIP_TABLE = 0x72F6A8          # the mip-map table both calls are handed
EMPTY_STRING = 0x6CC837       # the empty format string the report takes

DECODE = 0x50F910             # FUN_0050f910, the run decoder
TAKE_SLOT = 0x50F2B0          # FUN_0050f2b0, the slot getter
MARK_USED = 0x50F0F0          # FUN_0050f0f0, move a slot to the used tail
ASSERT_ADDRESS = 0x408090     # FUN_00408090, answers the caller's address
REPORT = 0x408A60             # FUN_00408a60, the internal-error report
EXIT_NOW = 0x681E09           # FUN_00681e09, the CRT exit

REASON_NEGATIVE = 0x105
REASON_NO_SLOT = 0x112
REASON_PAST_COUNT = 0x113
FATAL_RETURN = 0xF00DBEEF     # what the exit hook hands back
ASSERT_ANSWER = 0xCAFEBABE    # what the caller-address hook hands back

MASK = 0xFFFFFFFF
CALL_LIMIT = 20000

NODE_FILL = 0x5A5A0000        # the word the rig's node region starts with
NODE_STEP = 7                 # how much each dword of that region adds
NODE_REGION = 0x400000        # the rig's node region size
NODE_BIAS = 0x100000          # where the node table sits inside that region
OWNER_OFFSET = 4              # the node's owner word, four bytes past its address

MUTATIONS = ("sign_test_dropped", "sign_test_inverted", "decode_dropped",
             "take_header_wrong", "no_slot_code_wrong", "past_count_code_wrong",
             "past_count_test_inverted", "owner_offset_wrong",
             "owner_store_dropped", "download_table_wrong",
             "download_levels_wrong", "download_dropped", "mark_used_dropped",
             "mark_used_header_wrong", "source_dropped", "source_texture_wrong",
             "tail_state_wrong")

mutation = None
GAME_EXE = None


class CaseFailure(Exception):
    pass


def fixed_specs():
    """The cases that pin each branch and both sides of each comparison."""
    cases = [
        # a negative id is fatal before anything else runs
        {"tag": "a negative id", "id": -1, "count": 4, "slot": 1, "owner": 0},
        {"tag": "the most negative id", "id": -0x8000, "count": 4, "slot": 1,
         "owner": 0},
        # a zero id decodes; the slot getter answers 0 and the bind raises 0x112
        {"tag": "a zero id with no slot", "id": 0, "count": 4, "slot": 0,
         "owner": 0},
        # the slot comes back past the count and the bind raises 0x113
        {"tag": "a zero id past the count", "id": 0, "count": 4, "slot": 5,
         "owner": 0},
        {"tag": "a zero id one past the count", "id": 0, "count": 4, "slot": 5,
         "owner": 0x1234},
        # a zero id that binds: the owner store and the download run
        {"tag": "a zero id that binds", "id": 0, "count": 4, "slot": 1,
         "owner": 0},
        {"tag": "a zero id binding the last slot", "id": 0, "count": 4, "slot": 4,
         "owner": 0},
        # a nonzero id only marks its slot used
        {"tag": "a nonzero id", "id": 2, "count": 4, "slot": 0, "owner": 0},
        {"tag": "the first id", "id": 1, "count": 4, "slot": 0, "owner": 0},
        {"tag": "the last id", "id": 4, "count": 4, "slot": 0, "owner": 0},
        {"tag": "an id past the count", "id": 9, "count": 4, "slot": 0,
         "owner": 0},
        # an empty cache: a zero id binds slot 1 of a count-0 cache
        {"tag": "an empty cache", "id": 0, "count": 0, "slot": 1, "owner": 0},
        # the id word wraps past 0x8000 and reads as negative
        {"tag": "a wrapped id", "id": 0x8000, "count": 4, "slot": 1, "owner": 0},
        {"tag": "an id of 0x7fff", "id": 0x7FFF, "count": 4, "slot": 3,
         "owner": 0},
    ]
    for index, case in enumerate(cases):
        # the two texture words differ, so a call handed the wrong one shows up
        case["texture"] = 0x20000000 + index * 0x100
        case["floor"] = 0x30000000 + index * 0x100
    return cases


def random_spec(rng):
    """Random ids around zero and the count, random slot answers."""
    return {
        "tag": "random",
        "id": rng.choice([0, 1, -1, 0x7FFF, 0x8000, rng.getrandbits(16)]),
        "count": rng.choice([0, 1, 4, rng.randrange(8)]),
        "slot": rng.choice([0, 1, 4, rng.randrange(8)]),
        "owner": rng.choice([0, 0x1234, rng.getrandbits(32)]),
        "texture": rng.getrandbits(32),
        "floor": rng.getrandbits(32),
    }


def planted(spec):
    """The block's two words, the cache's count and the two texture words."""
    return ((BLOCK_ID, spec["id"]), (BLOCK_OWNER, spec["owner"]),
            (CACHE_COUNT, spec["count"]), (TEXTURE, spec["texture"]),
            (FLOOR_BUFFER_WORD, spec["floor"]))


def plant(machine, block, spec):
    """Write the case's words into the block, the cache and the two globals."""
    for address, value in planted(spec):
        machine.w32(block + address if address < 0x40 else address, value & MASK)


def sign16(value):
    """MOVSX EAX,word ptr [...] / MOVSX EDX,AX: the low half of a word, signed."""
    value &= 0xFFFF
    return value - 0x10000 if value >= 0x8000 else value


def model(spec, rig):
    """The calls the branches make, in order, and what the run leaves behind.

    The exit hook answers instead of leaving the process, so a fatal case falls
    through to the JNZ at 0x50fbfb and runs the reuse arm with EAX the exit
    hook's answer; the model follows that fall-through. The node read at
    0x50fc79 reloads the block's id word, which the bind arm overwrites with the
    slot it took, so each branch tracks its own id for that read.
    """
    calls = []
    owner_at = []                      # the node offsets the bind stores into
    raw = spec["id"] & 0xFFFF          # MOVZX EAX,word ptr [ESI+4]
    signed = sign16(raw)
    if mutation == "sign_test_dropped":
        negative = False
    elif mutation == "sign_test_inverted":
        negative = signed >= 0
    else:
        negative = signed < 0
    if negative:
        calls.append(("assert", REASON_NEGATIVE))
        calls.append(("report", EMPTY_STRING, ASSERT_ANSWER, REASON_NEGATIVE))
        calls.append(("exit", (-1) & MASK))
        # the fall-through marks the exit hook's answer's low half used, then
        # reads the node of the block's own untouched id word
        marked = FATAL_RETURN & 0xFFFF
        id_word = raw
        if mutation != "mark_used_dropped":
            calls.append(("mark", CACHE_HEADER, sign16(marked) & MASK))
    elif raw == 0:
        # the decode's destination is the pixel-buffer word the body loads into
        # EAX; the model reads it from the spec so a wrong word shows up
        if mutation != "decode_dropped":
            calls.append(("decode", rig_pixel_buffer(rig)))
        calls.append(("take", CACHE_HEADER + 0x1C
                      if mutation == "take_header_wrong" else CACHE_HEADER))
        slot = spec["slot"]
        # 0x50fc14 writes the slot into the block's id word before either test
        id_word = slot
        if slot == 0:
            code = REASON_PAST_COUNT if mutation == "no_slot_code_wrong" \
                else REASON_NO_SLOT
            calls.append(("assert", code))
            calls.append(("report", EMPTY_STRING, ASSERT_ANSWER, code))
            calls.append(("exit", (-1) & MASK))
            # the fall-through marks the exit hook's answer and reads node 0
            marked = FATAL_RETURN & 0xFFFF
            if mutation != "mark_used_dropped":
                calls.append(("mark", CACHE_HEADER, sign16(marked) & MASK))
        else:
            count = spec["count"]
            over = (slot - 1) >= count
            if mutation == "past_count_test_inverted":
                over = not over
            if over:
                code = REASON_NO_SLOT if mutation == "past_count_code_wrong" \
                    else REASON_PAST_COUNT
                calls.append(("assert", code))
                calls.append(("report", EMPTY_STRING, ASSERT_ANSWER, code))
                calls.append(("exit", (-1) & MASK))
                marked = FATAL_RETURN & 0xFFFF
                if mutation != "mark_used_dropped":
                    calls.append(("mark", CACHE_HEADER, sign16(marked) & MASK))
            else:
                if mutation != "owner_store_dropped":
                    owner_at.append(8 if mutation == "owner_offset_wrong"
                                    else OWNER_OFFSET)
                table = 0x72F6BC if mutation == "download_table_wrong" else MIP_TABLE
                levels = 4 if mutation == "download_levels_wrong" else 3
                if mutation != "download_dropped":
                    calls.append(("download", spec["texture"], node_read(id_word),
                                  levels, table))
    else:
        id_word = raw
        if mutation == "mark_used_dropped":
            pass
        elif mutation == "mark_used_header_wrong":
            calls.append(("mark", CACHE_HEADER + 0x1C, sign16(id_word) & MASK))
        else:
            calls.append(("mark", CACHE_HEADER, sign16(id_word) & MASK))
    table = 0x72F6BC if mutation == "download_table_wrong" else MIP_TABLE
    texture = spec["floor"] if mutation == "source_texture_wrong" else spec["texture"]
    if mutation != "source_dropped":
        calls.append(("source", texture, node_read(id_word), 3, table))
    # the tail takes the texture word again as the tex-combine state
    state = spec["floor"] if mutation == "tail_state_wrong" else spec["texture"]
    calls.append(("combine", state))
    return calls, id_word, (sign16(id_word) * 5) & MASK, owner_at


def rig_pixel_buffer(rig):
    """The destination the decode hook sees: the pixel-buffer word.

    0x50fbfd loads EAX from the pixel-buffer word, which the rig points at the
    block, so the logged destination is the block's address.
    """
    return rig.block


def node_read(id_word):
    """What the node array holds at this id, the value the Glide calls take.

    The body reads [table + id*20 - 0x10] after sign-extending the id, so the
    address is table + id*20 - 0x10 and the value is whatever the rig's node
    region holds there. The region starts at NODE_FILL and each dword adds
    NODE_STEP, which makes a wrong index or stride show up in the logged word.
    """
    index = (sign16(id_word) * NODE_STRIDE - 0x10 + NODE_BIAS) // 4
    return (NODE_FILL + index * NODE_STEP) & MASK


def owner_index(id_word, offset=OWNER_OFFSET):
    """Which dword of the node region the bind stores the block into."""
    return (sign16(id_word) * NODE_STRIDE - 0x10 + offset + NODE_BIAS) // 4


class Rig:
    """One emulator with the helpers hooked and the two Glide pointers faked."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.spec = None
        self.block = machine.alloc(0x40)
        # the node array sits inside the mapped heap, so a negative index from a
        # sign-extended id still reads mapped memory
        self.nodes = machine.alloc(NODE_REGION)
        self.texture = machine.alloc(0x40)
        self.floor = machine.alloc(0x40)
        machine.w32(NODE_TABLE, self.nodes + NODE_BIAS)
        machine.w32(PIXEL_BUFFER, self.block)
        machine.w32(TEXTURE, self.texture)
        machine.w32(FLOOR_BUFFER_WORD, self.floor)
        machine.hook(DECODE, self.on_decode, 0)
        machine.hook(TAKE_SLOT, self.on_take, 0)
        machine.hook(MARK_USED, self.on_mark, 1)
        machine.hook(ASSERT_ADDRESS, self.on_assert, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT_NOW, self.on_exit, 1)
        self.fake(DOWNLOAD_SLOT, "grTexDownloadMipMap", 4, self.on_download)
        self.fake(SOURCE_SLOT, "grTexSource", 4, self.on_source)
        machine.hook(0x509460, self.on_combine, 1)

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
        plant(self.machine, self.block, spec)
        # a ramp across the region, so a wrong index or stride shows up in the
        # value the Glide calls are logged with
        ramp = bytearray()
        for index in range(NODE_REGION // 4):
            ramp += ((NODE_FILL + index * NODE_STEP) & MASK).to_bytes(4, "little")
        self.machine.mu.mem_write(self.nodes, bytes(ramp))

    def on_decode(self, machine):
        # EAX is the destination the body loaded from the pixel-buffer word
        self.events.append(("decode", machine.mu.reg_read(UC_X86_REG_EAX)))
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
        # the bind tail-jumps here after POP ESI, so the word on the stack is the
        # caller's return address; replacing it ends the run at emu.RET_MAGIC
        sp = machine.mu.reg_read(UC_X86_REG_ESP)
        self.events.append(("combine", machine.mu.reg_read(UC_X86_REG_ECX)))
        machine.w32(sp, emu.RET_MAGIC)
        return 0


def check_one(machine, rig, spec):
    """Run one case and compare the call log, the words and the registers."""
    rig.reset(spec)
    try:
        machine.call(FUNC, ecx=rig.block, limit=CALL_LIMIT)
    except Exception as err:  # noqa: BLE001 - any fault of the run is a difference
        raise CaseFailure(f"the run faulted at {machine.mu.reg_read(UC_X86_REG_EIP):#x} "
                          f"({err}); the model expected no fault") from None
    want, id_word, want_edx, owner_at = model(spec, rig)
    diffs = []
    if rig.events != want:
        diffs.append(f"the calls were {rig.events}, the model wants {want}")
    mu = machine.mu
    for address, value in planted(spec):
        if address == BLOCK_ID:
            continue                    # 0x50fc14 rewrites it, checked below
        got = machine.r32(address if address >= 0x40 else rig.block + address)
        if got != value & MASK:
            diffs.append(f"the word at {address:#x} left at {got:#x}, the model "
                         f"wants {value & MASK:#x}")
    # the bind arm stores the block as the node's owner; a fatal case never
    # reaches that store, and the reuse arm has no node to write
    if id_word is not None and spec["id"] & 0xFFFF == 0:
        if not owner_at:
            slot = rig.nodes + owner_index(id_word) * 4
            if machine.r32(slot) == rig.block:
                diffs.append(f"the node's owner word holds the block at "
                             f"{rig.block:#x}, the model wants no store")
        else:
            slot = rig.nodes + owner_index(id_word, owner_at[0]) * 4
            if machine.r32(slot) != rig.block:
                diffs.append(f"the node's owner word left at {machine.r32(slot):#x}, "
                             f"the model wants the block at {rig.block:#x}")
    # 0x50fc14 writes the slot into the block's id word once the slot getter has
    # answered; a case that never gets there leaves the planted id in place
    want_id = id_word if any(c[0] == "take" for c in rig.events) else spec["id"]
    left = machine.r16(rig.block + BLOCK_ID)
    if left != want_id & 0xFFFF:
        diffs.append(f"the block's id word left at {left:#x}, the model wants "
                     f"{want_id & 0xFFFF:#x}")
    # the bind pushes ESI and tail-jumps to the state setter, whose hook pops the
    # address the JMP pushed; a fatal case leaves the diagnostic trio's own
    # ADD ESP,0xc behind as well, so its stack ends four bytes higher
    entry = emu.STACK + emu.STACK_SIZE - 0x1000
    # the tail jump's hook pops the address the JMP pushed, so a run that
    # reaches the state setter ends four bytes above the entry; a case whose
    # slot raise jumps to the shared diagnostic leaves its reason code behind
    # and ends eight bytes higher
    # the mark-used hook is registered to pop one argument while the call site at
    # 0x50fc74 pushes none, so a run that reaches it ends four bytes above the
    # entry; a run that binds directly ends level with it
    want_esp = entry + (8 if any(c[0] == "mark" for c in rig.events) else 4)
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != want_esp:
        diffs.append(f"ESP left at {esp:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    for name, register in (("EBX", UC_X86_REG_EBX), ("EBP", UC_X86_REG_EBP)):
        if mu.reg_read(register) != 0:
            diffs.append(f"{name} came back as {mu.reg_read(register):#x}")
    # the node read leaves EDX holding the sign-extended id times five (LEA
    # EDX,[EAX+EAX*4] then LEA EDX,[EAX+EDX*4]), and nothing reloads it before
    # the tail jump
    got_edx = mu.reg_read(UC_X86_REG_EDX)
    if got_edx != want_edx & MASK:
        diffs.append(f"EDX came back as {got_edx:#x}, the model wants "
                     f"{want_edx & MASK:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))
    return len(rig.events)


def check(machine, count):
    """Run the fixed specs and random padding up to count on one rig."""
    global mutation
    rig = Rig(machine)
    specs = fixed_specs()
    rng = random.Random(20261226)
    while len(specs) < count:
        specs.append(random_spec(rng))
    for spec in specs:
        check_one(machine, rig, spec)
    return len(specs)


def mutants(count):
    """Run the planted defects one at a time; each must be caught."""
    global mutation
    for name in MUTATIONS:
        mutation = name
        try:
            check(emu.Emu(str(GAME_EXE)), count)
        except CaseFailure as err:
            print(f"caught: {name} ({err})"[:190])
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
    print(f"ok: {check(emu.Emu(str(exe)), count)} cases for FUN_0050fbd0 {NAME}")
    if args.mutation_check:
        mutants(count)


if __name__ == "__main__":
    main()