# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00501290 (d2win_button_new) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python d2win_button_new.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00501290

FUN_00501290 (`0x501290..0x50139b`, 270 bytes, ECX x and EDX bottom y plus
nine stack words, RET 0x24) builds the kind-6 button control that the
FUN_004f93c0 dispatcher sends kind-6 records to; the debug allocator is
tagged with `.\Src\D2WinButton.cpp` (0x6dc8b8). The nine stack words are
called w0..w8 below.

1. FUN_0040b380 debug-allocates 0x274 bytes (stack words 0x24 and 0, ECX
   0x274, EDX the file string); _memset then zeroes the block.
2. The control's fields: +0 = 6 (the kind), +4 w2, +8 ORed with the two live
   table words `[0x6ce268]` and `[0x6ce270]`, +0xc x, +0x10 bottom y,
   +0x14 width (w0), +0x18 height (w1), +0x1c the draw handler 0x500db0,
   +0x24 the press handler 0x501090 and +0x28 the release handler 0x501150,
   +0x30 the key handler 0x5011f0 when the key (w4) is nonzero and 0 without
   it, +0x34 the callback (w3), +0x40 w6, +0x50 the key (w4), +0x54
   `((w1 + 0xff) >> 8) * ((w0 + 0xff) >> 8)` with the arithmetic shift the
   code uses, +0x58 double of +0x54 when the word at +0x40 carries bit 0x20
   and 0 without, +0x5c w5, and the label at +0x64: wide_copy (FUN_005267e0)
   from FUN_00524a30 (the string w7 names) when w7 is nonzero. +0x268 w8,
   +0x26c and +0x270 zero.
3. FUN_004f9210 appends the control to the control list; EAX hands it back.

## The oracle

The fixed list covers a plain build, key and label variants, the 0x20 bit in
w6, dimension corners (zero, small, 256, sign-bit words), a null x/y pair, a
record with a distinct value per stack word and a second record in sequence
(the second shows fields stay per record). Random cases vary the words and
the label text. The block comes back junk-filled so each written word shows;
expectations are computed from the inputs before the call.

`--mutation-check` flips one expectation per defect: `kind_not_six`,
`masks_or_skipped`, `xy_swapped`, `wh_swapped`, `draw_wrong`,
`press_release_swapped`, `key_selector_inverted`, `key_not_stored`,
`callback_offset`, `word6_offset`, `word5_offset`, `label_check_dropped`,
`label_id_wrong`, `area_shr`, `area_off_by_one`, `double_bit_wrong`,
`area_not_doubled`, `tail_not_stored`, `list_link_missing`,
`memset_size_wrong`.

d2d has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x501290
ALLOC = 0x40B380            # debug allocator tagged with the source file; hooked
MEMSET = 0x681EF0           # _memset; hooked, records ptr/value/size
STRING = 0x524A30           # string-id lookup; hooked, answers the scripted label
LIST_LINK = 0x4F9210        # control list append; hooked, records the control
FLAG_TABLE = (0x6CE268, 0x6CE270)   # the two live words the flags OR in
DRAW = 0x500DB0             # stored at +0x1c
PRESS = 0x501090            # stored at +0x24
RELEASE = 0x501150          # stored at +0x28
KEYTRIG = 0x5011F0          # stored at +0x30 when the key is nonzero
FILE_NAME = 0x6DC8B8        # ".\Src\D2WinButton.cpp"
CTRL_SIZE = 0x274
LABEL_OFF = 0x64
CALL_LIMIT = 4000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _sar8(v):
    v = _u32(v)
    if v >= 0x80000000:
        v -= 0x100000000
    return (v >> 8) & 0xFFFFFFFF


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.allocs = []                  # (stack word 0, stack word 1, ecx, edx)
        self.memsets = []                 # (ptr, value, size)
        self.string_ids = []              # label ids handed to STRING
        self.links = []                   # controls handed to LIST_LINK
        self.block = 0                    # the junk-filled block ALLOC gave back
        self.label_ptr = 0                # where the scripted label text sits
        self.history = []                 # (block, expected 0x274 bytes) of earlier records

    def install(self):
        m = self.machine

        def alloc(e):
            ecx = _u32(e.mu.reg_read(emu.UC_X86_REG_ECX))
            edx = _u32(e.mu.reg_read(emu.UC_X86_REG_EDX))
            self.allocs.append((_u32(e.arg(0)), _u32(e.arg(1)), ecx, edx))
            block = _u32(m.alloc(CTRL_SIZE))
            for i in range(CTRL_SIZE // 4):    # junk so each written word shows
                m.w32(block + 4 * i, ((block >> 2) ^ (i * 0x9E3779B9 & 0xFFFFFFFE)) | 1)
            self.block = block
            return block

        def memset(e):
            ptr, value, size = _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))
            self.memsets.append((ptr, value, size))
            if size:
                m.mu.mem_write(ptr, bytes([value & 0xFF]) * size)
            return 0

        def string(e):
            self.string_ids.append(_u32(e.mu.reg_read(emu.UC_X86_REG_ECX)))
            return self.label_ptr

        def link(e):
            self.links.append(_u32(e.arg(0)))
            return 0

        m.hook(ALLOC, alloc, 2)
        # MEMSET is cdecl: the caller's own ADD ESP cleans its three words, so the stub pops none
        m.hook(MEMSET, memset, 0)
        m.hook(STRING, string, 0)
        # LIST_LINK self-cleans (`ret 4`), so the stub pops the pushed control
        m.hook(LIST_LINK, link, 1)

    def set_label(self, text):
        data = text.encode("utf-16-le") + b"\x00\x00"
        self.label_ptr = _u32(self.machine.put(data))


def mk(x=0x40, y=0x80, w0=0x30, w1=0x20, w2=0, w3=0x1234, w4=0, w5=0,
       w6=0, w7=0, w8=0, text="OK"):
    return {"x": x, "y": y, "w0": w0, "w1": w1, "w2": w2, "w3": w3, "w4": w4,
            "w5": w5, "w6": w6, "w7": w7, "w8": w8, "text": text}


FIXED = (
    ("plain", mk()),
    ("key_set", mk(w4=0x41, text="Play")),
    ("key_max", mk(w4=0xFFFFFFFF)),
    ("label_set", mk(w7=0x2B29, text="New Game")),
    ("label_one", mk(w7=1, text="A")),
    ("double_020", mk(w6=0x20)),
    ("double_plus", mk(w6=0x120)),
    ("no_double_010", mk(w6=0x10)),
    ("dim_zero", mk(w0=0, w1=0)),
    ("dim_small", mk(w0=1, w1=1)),
    ("dim_256", mk(w0=0x100, w1=0x100)),
    ("dim_sign_w", mk(w0=0x80000000)),
    ("dim_sign_h", mk(w1=0xFFFFFFFF)),
    ("dim_sign_both", mk(w0=0xFFFF0000, w1=0x7FFF0000)),
    ("xy_null", mk(x=0, y=0)),
    ("words_distinct", mk(w2=0x11, w3=0x22, w4=0x33, w5=0x44, w6=0x55,
                          w7=0x66, w8=0x77, text="AB")),
    ("max_words", mk(x=0xFFFFFFFF, y=0xFFFFFFFF, w0=0xFFFFFFFF, w1=0xFFFFFFFF,
                     w2=0xFFFFFFFF, w3=0xFFFFFFFF, w4=0xFFFFFFFF, w5=0xFFFFFFFF,
                     w6=0xFFFFFFFF, w7=0xFFFFFFFF, w8=0xFFFFFFFF, text="Z")),
    ("second_plain", mk()),
)


def verify(machine, rig, c, claim=None):
    for name in ("allocs", "memsets", "string_ids", "links"):
        getattr(rig, name).clear()
    rig.set_label(c["text"])

    flags_a = _u32(machine.r32(FLAG_TABLE[0]))
    flags_b = _u32(machine.r32(FLAG_TABLE[1]))

    entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + 9)
    eax = _u32(machine.call(FUNC, c["w0"], c["w1"], c["w2"], c["w3"], c["w4"],
                            c["w5"], c["w6"], c["w7"], c["w8"],
                            ecx=c["x"], edx=c["y"], limit=CALL_LIMIT))
    block = _u32(rig.block)

    def require(label, got, want):
        if got != want:
            raise CaseFailure(f"{label}: got {got} want {want}")

    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the call did not reach the return stub")
    if machine.mu.reg_read(UC_X86_REG_ESP) != entry_sp + 4 + 0x24:
        raise CaseFailure("the callee did not clean the nine stack words")

    require("alloc call", rig.allocs, [(0x24, 0, CTRL_SIZE, FILE_NAME)])
    msize = 0x270 if claim == "memset_size_wrong" else CTRL_SIZE   # bug: one word short
    require("memset of the control", rig.memsets, [(block, 0, _u32(msize))])

    area = _u32(_sar8(_u32(c["w1"] + 0xFF)) * _sar8(_u32(c["w0"] + 0xFF)))
    if claim == "area_shr":                       # bug: the logical shift instead of the arithmetic one
        area = _u32((((c["w1"] + 0xFF) & 0xFFFFFFFF) >> 8)
                    * (((c["w0"] + 0xFF) & 0xFFFFFFFF) >> 8))
    if claim == "area_off_by_one":                # bug: + 0xfe instead of + 0xff
        area = _u32(_sar8(_u32(c["w1"] + 0xFE)) * _sar8(_u32(c["w0"] + 0xFE)))
    double_bit = 0x10 if claim == "double_bit_wrong" else 0x20
    doubled = area if claim == "area_not_doubled" else _u32(area * 2)
    slot58 = doubled if (c["w6"] & double_bit) else 0

    key_handler = KEYTRIG if c["w4"] else 0
    if claim == "key_selector_inverted":          # bug: the selector flipped
        key_handler = 0 if c["w4"] else KEYTRIG

    copied = bool(c["w7"]) or claim == "label_check_dropped"
    if claim == "label_id_wrong":                 # bug: the wrong word feeds the lookup
        want_ids = [c["w6"]]
    else:
        want_ids = [c["w7"]] if copied else []

    want = bytearray(CTRL_SIZE)                   # zero background, then the named fields
    kind = 7 if claim == "kind_not_six" else 6
    struct.pack_into("<I", want, 0x00, _u32(kind))
    struct.pack_into("<I", want, 0x04, _u32(c["w2"]))
    masks_want = 0 if claim == "masks_or_skipped" else _u32(flags_a | flags_b)
    struct.pack_into("<I", want, 0x08, masks_want)
    x_off, y_off = (0x10, 0x0C) if claim == "xy_swapped" else (0x0C, 0x10)
    struct.pack_into("<I", want, x_off, _u32(c["x"]))
    struct.pack_into("<I", want, y_off, _u32(c["y"]))
    w_off, h_off = (0x18, 0x14) if claim == "wh_swapped" else (0x14, 0x18)
    struct.pack_into("<I", want, w_off, _u32(c["w0"]))
    struct.pack_into("<I", want, h_off, _u32(c["w1"]))
    draw = 0x500DB1 if claim == "draw_wrong" else DRAW
    struct.pack_into("<I", want, 0x1C, draw)
    press, release = (RELEASE, PRESS) if claim == "press_release_swapped" else (PRESS, RELEASE)
    struct.pack_into("<I", want, 0x24, press)
    struct.pack_into("<I", want, 0x28, release)
    struct.pack_into("<I", want, 0x30, key_handler)
    cb_off = 0x38 if claim == "callback_offset" else 0x34
    struct.pack_into("<I", want, cb_off, _u32(c["w3"]))
    word6_off = 0x44 if claim == "word6_offset" else 0x40
    struct.pack_into("<I", want, word6_off, _u32(c["w6"]))
    key_stored = 0 if claim == "key_not_stored" else _u32(c["w4"])
    struct.pack_into("<I", want, 0x50, key_stored)
    struct.pack_into("<I", want, 0x54, area)
    struct.pack_into("<I", want, 0x58, slot58)
    word5_off = 0x60 if claim == "word5_offset" else 0x5C
    struct.pack_into("<I", want, word5_off, _u32(c["w5"]))
    if copied:
        data = c["text"].encode("utf-16-le") + b"\x00\x00"
        want[LABEL_OFF:LABEL_OFF + len(data)] = data
    extra = 0 if claim == "tail_not_stored" else _u32(c["w8"])
    struct.pack_into("<I", want, 0x268, extra)

    got = bytes(machine.read(block, CTRL_SIZE))
    if got != bytes(want):
        bad = [o for o in range(0, CTRL_SIZE, 4) if got[o:o + 4] != bytes(want)[o:o + 4]]
        raise CaseFailure(f"control differs at {[hex(o) for o in bad]}: "
                          f"got {got.hex()} want {bytes(want).hex()}")

    require("string lookup", rig.string_ids, want_ids)
    require("list link", rig.links, [block] if claim != "list_link_missing" else [])
    require("return value", eax, block)

    if claim is None:                             # earlier records must still read the same
        for prev, prev_want in rig.history:
            if bytes(machine.read(prev, CTRL_SIZE)) != prev_want:
                raise CaseFailure(f"the control at {prev:#x} changed after the next constructor")
        rig.history.append((block, bytes(want)))


def run_case(machine, rig, c, claim=None):
    try:
        verify(machine, rig, c, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed ({c['text']}, w4 {c['w4']:#x}): {err}") from None


def random_case(rng):
    w6 = rng.randrange(1 << 32)
    w6 = (w6 | 0x20) if rng.random() < 0.5 else (w6 & ~0x20 & 0xFFFFFFFF)
    return mk(x=rng.randrange(1 << 32), y=rng.randrange(1 << 32),
              w0=rng.randrange(1 << 32), w1=rng.randrange(1 << 32),
              w2=rng.randrange(1 << 32), w3=rng.randrange(1 << 32),
              w4=rng.randrange(1 << 32), w5=rng.randrange(1 << 32), w6=w6,
              w7=rng.randrange(1 << 32), w8=rng.randrange(1 << 32),
              text=rng.choice(("OK", "A", "New Game", "Diablo", "X", "Char", "Select", "zz")))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--seed", type=int, default=20261218)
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
    for _name, c in FIXED:
        run_case(machine, rig, c)
        made += 1

    rng = random.Random(args.seed)
    while made < args.count:
        run_case(machine, rig, random_case(rng))
        made += 1
    print(f"ok: {made} cases for FUN_00501290 d2win_button_new ({len(FIXED)} of them fixed)")

    if args.mutation_check:
        claims = ("kind_not_six", "masks_or_skipped", "xy_swapped", "wh_swapped",
                  "draw_wrong", "press_release_swapped", "key_selector_inverted",
                  "key_not_stored", "callback_offset", "word6_offset", "word5_offset",
                  "label_check_dropped", "label_id_wrong", "area_shr", "area_off_by_one",
                  "double_bit_wrong", "area_not_doubled", "tail_not_stored",
                  "list_link_missing", "memset_size_wrong")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                c = FIXED[probe][1] if probe < len(FIXED) else random_case(random.Random(args.seed + 9000 + probe))
                try:
                    verify(machine, rig, c, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_00501290.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()