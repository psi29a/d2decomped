# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004fd770 (image_widget_new) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python image_widget_new.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fd770

FUN_004fd770 (`0x4fd770..0x4fd818`, 168 bytes, fastcall ECX and EDX plus five
stack dwords at [EBP+8]/[EBP+C]/[EBP+10]/[EBP+14]/[EBP+18], `ret 0x14`) builds
the kind-13 control that char-create-table.md's record processor sends to it;
`.\Src\D2WinImage.cpp` is the source tag it passes.

1. The debug allocator FUN_0040b380 runs with the stack dwords 0x3b (line) and
   0, ECX 0x54 (the size) and EDX pointing at the file string; on its block
   `_memset` zeroes 0x54 bytes.
2. The control's fields: +0 = 2 (the kind), the flags word at +8 ORed with the
   two live table words `[0x6ce268]` and `[0x6ce270]`, +0x4 = the third stack
   word, +0xc = ECX, +0x10 = EDX, +0x14 = the first stack word, +0x18 = the
   second stack word, +0x1c = 0x4fd470 (image_band_tile_draw), +0x24 =
   0x4fd5d0 (widget_entry_hit_dispatch), +0x44 = 5, +0x4c = the fourth stack
   word and +0x50 = the fifth.
3. FUN_004f9210 links it into the control list at `DAT_007d55bc` through the
   pushed record; EAX hands back the record.

## The oracle

The fixed list covers a plain build, a null pair, all-zero words, a second
record in sequence (the first must still read the same) and the two flag words
set. Random cases vary the seven inputs and the two flag words. The block comes
back junk-filled so each written word is observed against something else;
expectations are computed from the inputs before the call.

`--mutation-check` flips one expectation per defect: `kind_not_two`,
`flags_or_skipped`, `pair_swapped`, `stack_words_shifted`,
`draw_pointer_wrong`, `dispatch_pointer_wrong`, `mode_five_missing`,
`memset_size_wrong`, `list_link_missing`.

d2d has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4FD770
ALLOC = 0x40B380            # debug allocator tagged with the source file; hooked
MEMSET = 0x681EF0           # _memset; hooked, records ptr/value/size
LIST_LINK = 0x4F9210        # control list append; hooked, records the pushed record
TICK_TABLE = (0x6CE268, 0x6CE270)   # the two live flag words the control ORs in
DRAW = 0x4FD470             # image_band_tile_draw, stored at +0x1c
DISPATCH = 0x4FD5D0         # widget_entry_hit_dispatch, stored at +0x24
FILE_NAME = 0x6DC858        # ".\Src\D2WinImage.cpp"
SIZE = 0x54
LINE = 0x3B
MODE = 5                    # the dword the control stores at +0x44
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.allocs = []                  # (stack word 0, stack word 1, ecx, edx)
        self.memsets = []                 # (ptr, value, size)
        self.links = []                   # records handed to LIST_LINK
        self.block = 0                    # the junk-filled block ALLOC gave back
        self.history = []                 # (block, expected SIZE bytes) of earlier records

    def install(self):
        m = self.machine

        def alloc(e):
            ecx = _u32(e.mu.reg_read(UC_X86_REG_ECX))
            edx = _u32(e.mu.reg_read(UC_X86_REG_EDX))
            self.allocs.append((_u32(e.arg(0)), _u32(e.arg(1)), ecx, edx))
            block = _u32(m.alloc(SIZE))
            for i in range(SIZE // 4):    # junk so each written word shows
                m.w32(block + 4 * i, ((block >> 2) ^ (i * 0x9E3779B9 & 0xFFFFFFFE)) | 1)
            self.block = block
            return block

        def memset(e):
            ptr, value, size = _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))
            self.memsets.append((ptr, value, size))
            if size:
                m.mu.mem_write(ptr, bytes([value & 0xFF]) * size)
            return 0

        def link(e):
            self.links.append(_u32(e.arg(0)))
            return 0

        m.hook(ALLOC, alloc, 2)
        # MEMSET is cdecl: the caller's own ADD ESP cleans its three words, so the stub pops none
        m.hook(MEMSET, memset, 0)
        # LIST_LINK self-cleans (`ret 4`), so the stub pops the pushed record
        m.hook(LIST_LINK, link, 1)


def verify(machine, rig, w0, w1, w2, pair_ecx, pair_edx, w3, w4,
           flags_a=0, flags_b=0, claim=None):
    """One build: the seven inputs, then the record's fields and the link."""
    for name in ("allocs", "memsets", "links"):
        getattr(rig, name).clear()
    machine.w32(TICK_TABLE[0], _u32(flags_a))
    machine.w32(TICK_TABLE[1], _u32(flags_b))

    eax = _u32(machine.call(FUNC, w0, w1, w2, w3, w4,
                            ecx=_u32(pair_ecx), edx=_u32(pair_edx), limit=CALL_LIMIT))
    block = _u32(rig.block)

    def require(label, got, want):
        if got != want:
            raise CaseFailure(f"{label}: got {got} want {want}")

    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the call did not reach the return stub")

    require("alloc call", rig.allocs, [(LINE, 0, SIZE, FILE_NAME)])
    size = 0x50 if claim == "memset_size_wrong" else SIZE     # bug: one word short
    require("memset of the control", rig.memsets, [(block, 0, _u32(size))])

    kind_want = 3 if claim == "kind_not_two" else 2
    flags_want = (flags_a | flags_b) if claim != "flags_or_skipped" else 0
    if claim == "pair_swapped":                   # bug: the two registers swap sides
        at_c, at_d = _u32(pair_edx), _u32(pair_ecx)
    else:
        at_c, at_d = _u32(pair_ecx), _u32(pair_edx)
    if claim == "stack_words_shifted":            # bug: the stack words land one slot off
        at_4, at_14, at_18 = _u32(w1), _u32(w3), _u32(w4)
    else:
        at_4, at_14, at_18 = _u32(w2), _u32(w0), _u32(w1)
    draw = 0x11223344 if claim == "draw_pointer_wrong" else DRAW
    dispatch = 0x55667788 if claim == "dispatch_pointer_wrong" else DISPATCH
    mode = 6 if claim == "mode_five_missing" else MODE

    want = bytearray(SIZE)                        # zero background, then the named fields
    struct.pack_into("<I", want, 0x00, _u32(kind_want))
    struct.pack_into("<I", want, 0x04, at_4)
    struct.pack_into("<I", want, 0x08, _u32(flags_want))
    struct.pack_into("<I", want, 0x0C, at_c)
    struct.pack_into("<I", want, 0x10, at_d)
    struct.pack_into("<I", want, 0x14, at_14)
    struct.pack_into("<I", want, 0x18, at_18)
    struct.pack_into("<I", want, 0x1C, _u32(draw))
    struct.pack_into("<I", want, 0x24, _u32(dispatch))
    struct.pack_into("<I", want, 0x44, _u32(mode))
    struct.pack_into("<I", want, 0x4C, _u32(w3))
    struct.pack_into("<I", want, 0x50, _u32(w4))

    got = bytes(machine.read(block, SIZE))
    if got != bytes(want):
        bad = [o for o in range(0, SIZE, 4) if got[o:o + 4] != bytes(want)[o:o + 4]]
        raise CaseFailure(f"control differs at {[hex(o) for o in bad]}: "
                          f"got {got.hex()} want {bytes(want).hex()}")

    if claim is None:                             # earlier controls must still read the same
        for prev, prev_want in rig.history:
            if bytes(machine.read(prev, SIZE)) != prev_want:
                raise CaseFailure(f"the control at {prev:#x} changed after the next build")
        rig.history.append((block, bytes(want)))

    want_links = [] if claim == "list_link_missing" else [block]    # bug: never linked
    require("list link", rig.links, want_links)
    require("return value", eax, block)


def run_case(machine, rig, words, claim=None):
    w0, w1, w2, pair_ecx, pair_edx, w3, w4 = words
    try:
        verify(machine, rig, w0, w1, w2, pair_ecx, pair_edx, w3, w4, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed ({words}): {err}") from None


# (w0, w1, w2, ECX, EDX, w3, w4): the five stack words and the register pair
FIXED = (
    ("plain", 0x11, 0x22, 0x33, 0xAAAA1234, 0x56789ABC, 0x44, 0x55),
    ("null_pair", 0, 0, 0, 0, 0, 0, 0),
    ("all_zero_words", 0, 0, 0, 0x1, 0x2, 0, 0),
    ("second_control", 0x7BEEF00D, 0xC0FFEE, 0xDEAD, 0x1234, 0x5678, 0x9ABC, 0xDEF0),
    ("flags_set", 0x5, 0x6, 0x7, 0x8, 0x9, 0xA, 0xB),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261224)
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
    for _name, *words in FIXED:
        flags = (0x80000002, 0x40000001) if _name == "flags_set" else (0, 0)
        verify(machine, rig, *words, flags_a=flags[0], flags_b=flags[1])
        made += 1

    rng = random.Random(args.seed)
    while made < args.count:
        words = tuple(rng.randrange(1 << 32) for _ in range(7))
        verify(machine, rig, *words,
               flags_a=rng.choice((0, 1, 2, 0x80000002)),
               flags_b=rng.choice((0, 1, 4, 0x40000001)))
        made += 1
    print(f"ok: {made} cases for FUN_004fd770 image_widget_new")

    if args.mutation_check:
        claims = ("kind_not_two", "flags_or_skipped", "pair_swapped",
                  "stack_words_shifted", "draw_pointer_wrong",
                  "dispatch_pointer_wrong", "mode_five_missing",
                  "memset_size_wrong", "list_link_missing")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(FIXED):
                    words = FIXED[probe][1:]
                    flags = (0x80000002, 0x40000001) if FIXED[probe][0] == "flags_set" else (0, 0)
                else:
                    rng2 = random.Random(args.seed + 9000 + probe)
                    words = tuple(rng2.randrange(1 << 32) for _ in range(7))
                    flags = (rng2.choice((0, 1, 2)), rng2.choice((0, 1, 4)))
                try:
                    verify(machine, rig, *words, flags_a=flags[0], flags_b=flags[1],
                           claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_004fd770.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()