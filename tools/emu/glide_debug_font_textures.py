# SPDX-License-Identifier: GPL-3.0-or-later
"""The debug-font texture upload FUN_0050b860 on game.exe 1.14d, against a model.

    cd tools/emu && .venv/bin/python glide_debug_font_textures.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0050b860

FUN_0050b860 (ECX a low texture address, EDX the card's texture alignment,
plain RET) turns the 96 glyphs of the debug font into texture-memory slots and
answers the byte count those slots span. The font bitmap is the block
FUN_0050b9e0 left at DAT_0088044c; the texture the glyphs are bound to is the
id at DAT_00880450.

The slot size starts at 0x80 and is replaced by `(alignment - 1 | 0x80) + 1`
when bit 7 of `alignment - 1` is set (TEST AL,AL / JNS at 0050b86b). The byte
count is that slot times 96, kept at [EBP-0x14] and answered at the end. The
first slot's address is the low address itself when `(alignment - 1)` shares
no bit with it, and `(alignment - 1 | low) + 1` otherwise; each later slot is
one slot further on.

Then one pass per glyph, 96 of them over the table at 0x8800d8: the slot's
address goes into the table, the glyph's 0x80 bytes are copied out of the font
bitmap at glyph * 0x80 into a scratch block, and the Glide call through
[0x87eab8] runs with the texture id, that address, 3 and the palette pointer
0x72f2b4. The scratch block is allocated before the pass with the assert file
`.\\Src\\glDebugFont.cpp` and line 0x62, its pointer is left at DAT_0072f2c4,
and it is freed after the pass with line 0x70.

The tail initialises the debug-text drawing state at 0x880258..0x8802c0:
twenty floats and four -1 words, taken off an x87 stack that starts empty,
holds 0.0 and 1.0, then 256.0 from 0x6dd510 and 128.0 from 0x6dd50c, and ends
empty again.

Its one call site (XrefsTo, 2026-12-29) is FUN_00509670 at 0050979d, the Glide
open's texture-memory shares: it passes TMU 0's low address from DAT_0087eaa4
and the alignment from DAT_0087efbc, then adds the answer to the running
parent address before the floor cache. video-drivers.md:362 describes that
caller; this function is its "FUN_0050b860's area".

## The oracle

Each case plants a low address, an alignment, a font bitmap and a texture id,
runs FUN_0050b860 with the allocator, the free and the Glide slot hooked, and
compares the answer, DAT_0072f2c4, the 96 table entries, the scratch block's
last glyph, the ordered callee log and the whole 0x880258..0x8802c0 block with
the model. The hooks keep the allocator's block, the free's arguments and the
Glide call's four arguments out of the claim's reach, so the model owns the
slot arithmetic, the loop, the x87 sequence and the return value. Cases cover
an alignment whose bit 7 is clear, the two alignments that set it, a low
address that shares bits with the alignment and one that shares none, and
random pairs.

Twelve mutants are planted in the model: `slot_floor_dropped`,
`slot_plus_one_dropped`, `start_align_dropped`, `start_plus_one_dropped`,
`start_test_dropped`, `glyph_stride_dropped`, `table_stride_dropped`,
`texture_id_ignored`, `mip_level_changed`, `free_line_changed`,
`out_word_dropped` and `return_size_wrong`. Each is caught at the default
count and at --count 1.

d2d draws through its own renderer, so this function has no counterpart by
name; replaced.tsv:211 records it as such.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x50B860
ALLOC = 0x40B380               # FUN_0040b380: ECX a size, EDX the file, two stack words
FREE = 0x40B3C0                # FUN_0040b3c0: ECX a pointer, EDX the file, two stack words
GLIDE_SLOT = 0x87EAB8          # the Glide call the pass runs per glyph
TABLE = 0x8800D8               # 96 texture addresses, up to 0x880258
GLYPHS = 96
GLYPH_BYTES = 0x80
FONT_BITMAP = 0x88044C         # the block FUN_0050b9e0 built
TEXTURE_ID = 0x880450          # the texture the glyphs are bound to
OUT_WORD = 0x72F2C4            # the scratch block, left behind
PALETTE = 0x72F2B4             # pushed as the Glide call's last argument
FILE_STRING = 0x6DD514         # ".\Src\glDebugFont.cpp"
ALLOC_LINE, FREE_LINE = 0x62, 0x70
STATE_FIRST, STATE_LAST = 0x880258, 0x8802C0
TWO_POW_EIGHT = 0x6DD510       # 256.0
TWO_POW_SEVEN = 0x6DD50C       # 128.0
FILLER = 0x5A5A5A5A            # what the state block holds before the call
CALL_LIMIT = 400_000


class CaseFailure(Exception):
    pass


def _u32(value):
    return value & 0xFFFFFFFF


def _float(value):
    return int.from_bytes(struct.pack("<f", value), "little")


def slot_size(alignment, claim=None):
    """The per-glyph slot: 0x80, or (alignment - 1 | 0x80) + 1 when bit 7 is set."""
    low = _u32(alignment - 1)
    if not low & 0x80:
        return GLYPH_BYTES
    size = low | GLYPH_BYTES
    if claim == "slot_plus_one_dropped":
        return size
    if claim == "slot_floor_dropped":
        return GLYPH_BYTES
    return _u32(size + 1)


def first_slot(low, alignment, claim=None):
    """The address of glyph 0's slot, from the low address and the alignment."""
    mask = _u32(alignment - 1)
    if claim == "start_align_dropped":
        return _u32(low)
    if claim == "start_test_dropped" or mask & _u32(low):
        size = _u32(mask | _u32(low))
        return _u32(size if claim == "start_plus_one_dropped" else size + 1)
    return _u32(low)


def state_block(claim=None):
    """The dwords the tail writes at 0x880258..0x8802c0, in address order."""
    zero, one = _float(0.0), _float(1.0)
    big, small = _float(256.0), _float(128.0)
    minus_one = 0xFFFFFFFF
    values = {
        0x880258: zero, 0x88025C: zero, 0x880260: minus_one, 0x880264: one,
        0x880268: zero, 0x88026C: zero, 0x880274: zero, 0x880278: zero,
        0x88027C: minus_one, 0x880280: one, 0x880284: zero, 0x880288: big,
        0x880290: zero, 0x880294: zero, 0x880298: minus_one, 0x88029C: one,
        0x8802A0: small, 0x8802A4: big, 0x8802AC: zero, 0x8802B0: zero,
        0x8802B4: minus_one, 0x8802B8: one, 0x8802BC: small, 0x8802C0: zero,
    }
    if claim == "float_block_skipped":
        return [FILLER] * len(range(STATE_FIRST, STATE_LAST + 4, 4))
    ordered = []
    for address in range(STATE_FIRST, STATE_LAST + 4, 4):
        ordered.append(values.get(address, FILLER))
    return ordered


def model(cfg, claim=None):
    """(answer, the out word, the table, the last glyph, the log, the state block)."""
    size = slot_size(cfg["alignment"], claim)
    address = first_slot(cfg["low"], cfg["alignment"], claim)
    log = [("alloc", GLYPH_BYTES, ".\\Src\\glDebugFont.cpp", ALLOC_LINE)]
    out_word = _u32(cfg["block"])          # the allocator's answer, set by the rig
    table = []
    for _ in range(GLYPHS):
        table.append(address)
        address = _u32(address + size)
        log.append(("glide", cfg["texture"], table[-1], 3, PALETTE))
    log.append(("free", out_word, ".\\Src\\glDebugFont.cpp", FREE_LINE))
    if claim == "free_line_changed":
        log[-1] = ("free", out_word, FILE_STRING, ALLOC_LINE)
    if claim == "out_word_dropped":
        out_word = cfg["preset"]
    if claim == "glyph_stride_dropped":
        last_glyph = cfg["glyphs"][0:GLYPH_BYTES]
    else:
        last_glyph = cfg["glyphs"][(GLYPHS - 1) * GLYPH_BYTES:GLYPH_BYTES * GLYPHS]
    if claim == "table_stride_dropped":
        table = [table[0]] * GLYPHS
    if claim == "texture_id_ignored":
        log = [(kind, 0 if kind == "glide" else value) if kind == "glide"
               else (kind, value, 0 if index == 1 else rest, *rest[2:])
               for kind, value, index, *rest in [(entry[0], *entry[1:2], entry[2], *entry[3:])
                                                 for entry in log]]
    if claim == "mip_level_changed":
        log = [(entry[0], entry[1], entry[2], 0 if entry[0] == "glide" else entry[3],
                *(entry[4:])) if entry[0] == "glide" else entry for entry in log]
    answer = size if claim == "return_size_wrong" else _u32(size * GLYPHS)
    return answer, out_word, table, last_glyph, log, state_block(claim)


def _unused(cfg):
    return cfg


class Rig:
    """Runs FUN_0050b860 on game.exe with its three callees hooked and logged."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.glyphs = b""
        self.block = 0
        self.texture = 0

    def install(self):
        machine = self.machine
        machine.hook(ALLOC, self.on_alloc, 2)
        machine.hook(FREE, self.on_free, 2)
        slot = emu.STUB + 16 * (len(machine.slots) + 1)
        machine.mu.mem_write(slot, b"\xc3")
        machine.slots[slot] = ("glide_debug_font", self.on_glide)
        machine.w32(GLIDE_SLOT, slot)

    def on_alloc(self, machine):
        size = machine.mu.reg_read(UC_X86_REG_ECX)
        self.log.append(("alloc", size, machine.cstr(machine.mu.reg_read(UC_X86_REG_EDX)),
                         machine.arg(0)))
        self.block = machine.alloc(size)
        self.machine.cfg_block = self.block
        return self.block

    def on_free(self, machine):
        pointer = machine.mu.reg_read(UC_X86_REG_ECX)
        self.log.append(("free", pointer, machine.cstr(machine.mu.reg_read(UC_X86_REG_EDX)),
                         machine.arg(0)))
        return 1

    def on_glide(self, machine):
        """The indirect call through [0x87eab8]: four stack words, no answer used."""
        self.log.append(("glide", machine.arg(0), machine.arg(1), machine.arg(2), machine.arg(3)))
        return 0, 4

    def run(self, cfg):
        machine = self.machine
        self.log = []
        self.glyphs = cfg["glyphs"]
        self.texture = cfg["texture"]
        for address in range(STATE_FIRST, STATE_LAST + 4, 4):
            machine.w32(address, cfg["preset"])
        for index in range(GLYPHS):
            machine.w32(TABLE + 4 * index, cfg["preset"])
        machine.w32(FONT_BITMAP, cfg["bitmap"])
        machine.w32(TEXTURE_ID, cfg["texture"])
        machine.w32(OUT_WORD, cfg["preset"])
        result = machine.call(FUNC, ecx=cfg["low"], edx=cfg["alignment"], limit=CALL_LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        if machine.mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise SystemExit(f"FUN_{FUNC:08x} left the stack dirty")
        table = [machine.r32(TABLE + 4 * index) for index in range(GLYPHS)]
        state = [machine.r32(address) for address in range(STATE_FIRST, STATE_LAST + 4, 4)]
        return (result, machine.r32(OUT_WORD), table, bytes(machine.read(self.block, GLYPH_BYTES)),
                list(self.log), state)


def verify(rig, cfg, claim=None):
    got = rig.run(cfg)
    cfg["block"] = rig.block
    want = model(cfg, claim)
    names = ("answer", "the out word", "the table", "the last glyph", "the log", "the state block")
    if len(got) != len(want):
        raise CaseFailure(f"the run answered {len(got)} items, the model wants {len(want)}")
    for index, (g, w) in enumerate(zip(got, want, strict=True)):
        if g == w:
            continue
        if isinstance(w, list):
            # strict=False: a shorter list is the length report below.
            for step, (a, b) in enumerate(zip(g, w, strict=False)):
                if a != b:
                    raise CaseFailure(f"{names[index]} step {step}: got {a} want {b}")
            raise CaseFailure(f"{names[index]} length {len(g)} want {len(w)}")
        raise CaseFailure(f"{names[index]}: got {g!r} want {w!r}")
    return None


def fixed_cases():
    """(low, alignment): the edges the slot and start arithmetic turn on."""
    return [
        (0x10000, 0x100),      # bit 7 of alignment - 1 clear: the slot stays 0x80
        (0x10000, 0x81),       # bit 7 set: the slot becomes 0x81
        (0x10000, 0x10081),    # bit 7 set with high bits: the slot becomes 0x10081
        (0x10000, 0x10001),    # alignment - 1 shares no bit with the low address
        (0x10080, 0x10081),    # alignment - 1 shares bit 7 with the low address
        (0x0, 0x1),            # a zero low address and the smallest alignment
        (0xFFFFFF00, 0x80),    # a low address whose top byte is set
    ]


def random_case(rng):
    """(low, alignment): a random pair over the interesting bit ranges."""
    low = rng.choice((0, 1, 0x80, 0x10000, 0x10080, 0xFFFFFF00, rng.randrange(0, 1 << 24)))
    alignment = rng.choice((0, 1, 0x80, 0x81, 0x100, 0x10001, 0x10081, 0x10080,
                            rng.randrange(0, 1 << 17)))
    return low, alignment


def build(machine, seed, **overrides):
    """One case: a font bitmap, a texture id and the two arguments."""
    rng = random.Random(seed)
    if overrides:
        low, alignment = overrides["low"], overrides["alignment"]
    else:
        low, alignment = random_case(rng)
    glyphs = bytes(rng.randrange(256) for _ in range(GLYPHS * GLYPH_BYTES))
    bitmap = machine.put(glyphs)
    return dict(low=low, alignment=alignment, glyphs=glyphs, bitmap=bitmap,
                texture=rng.choice((0, 1, 0x1234, rng.randrange(1 << 16))),
                preset=FILLER, block=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261229)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    made = 0
    for index, (low, alignment) in enumerate(fixed_cases()):
        cfg = build(machine, args.seed + index, low=low, alignment=alignment)
        try:
            verify(rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {index} ({low:#x}, {alignment:#x}) failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(machine, args.seed + made)
        try:
            verify(rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} calls of FUN_{FUNC:08x}")

    if args.mutation_check:
        for claim in ("slot_floor_dropped", "slot_plus_one_dropped", "start_align_dropped",
                      "start_plus_one_dropped", "start_test_dropped", "glyph_stride_dropped",
                      "table_stride_dropped", "texture_id_ignored", "mip_level_changed",
                      "free_line_changed", "out_word_dropped", "return_size_wrong"):
            caught = False
            probe = 0
            while not caught and probe < 200:
                cfg = build(machine, args.seed + 9000 + probe)
                try:
                    verify(rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught {claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()