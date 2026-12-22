# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004aaae0 of game.exe 1.14d, the skill tree panel backdrop, against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python skilltree_panel_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004aaae0

`FUN_004aaae0` (0x4aaae0..0x4aacd1, `RET 8`) draws the 'T' panel backdrop that
skill-tree.md describes. Two stack words: `a1` is stored at `ebp-0x14`, which no later
instruction reads, and `a2` is the open tab. The body is straight line:

    PUSH EBP; MOV EBP,ESP; SUB ESP,0x48; PUSH ESI        ; a 0x48 buffer, the saved ESI
    PUSH 0x48; LEA EAX,[EBP-0x48]; PUSH 0; PUSH EAX; CALL 0x681ef0   ; memset the buffer
    MOV [EBP-0x8],0                                      ; a word inside the buffer's tail
    MOV [EBP-0x14],a1                                    ; dead storage (buffer dword 13)

Then eight calls of `0x4f6480` (the frame draw, stdcall: six stack words the callee
pops). Each takes `&buffer`, an x word, a y word, `-1`, `5` and `0`; the frame index is
read from the buffer's first dword instead of being pushed. The four globals feed the
two words: x = [0x71146c] minus [0x7a2858] minus an offset, y = [0x7a285c] plus
[0x711470] minus an offset. The buffer's first dword is `i` for the first four calls
and `[a2]*4 + (i-4)` for the last four, so the base panel draws at frames 0..3 and the
open tab at frames `4t..4t+3`. The x offsets run -0x140 and -0x40 and the y offsets
-0xe0 and -0x30, alternating across the four corners:

    one draw block (the third call, at 0x4aabac):
        MOV EAX,[0x71146c]; SUB EAX,[0x7a2858]           ; x source
        LEA EDX,[ECX+EAX*1-0x30]                         ; y = TOP + PANY - 0x30
        PUSH 0; PUSH 5; PUSH -1; PUSH EDX                ; the constant words and y
        SUB EAX,0x140; PUSH EAX                          ; x
        LEA ECX,[EBP-0x48]; MOV [EBP-0x48],2; PUSH ECX   ; frame 2 in the buffer, &buffer
        CALL 0x4f6480

The eight return sites the log compares are 0x4aab40, 0x4aab7a, 0x4aabb1, 0x4aabe7,
0x4aac27, 0x4aac60, 0x4aac99 and 0x4aaccd. The tail is `POP ESI; MOV ESP,EBP; POP EBP;
RET 8`. The globals are read, not written.

The stack frame the oracle watches: the return word machine.call leaves sits at
`ENTRY`, `a1` above it, then this function's own pushes run downward — the saved EBP
word at `ebp+0`, the 0x48 buffer at `ebp-0x48`, the saved ESI at `ebp-0x4c`, and each
draw pushing six words from `ebp-0x50` down to `ebp-0x64`, its return word at
`ebp-0x68`. The tail leaves each of those words in memory.

The oracle runs the real bytes with memset and the draw stubbed: the memset fills its
count bytes like the CRT does, and the draw logs its six words plus the frame index it
reads through `&buffer`, then answers one word per call taken from the case (the last
answer is what EAX holds at the end, since nothing reads an answer mid-run). Each case
plants the four globals, refills a sentinel window that covers each word the entry
writes or leaves behind, runs once and compares that window, the call log with its
buffer heads, the registers and the final ESP against a model transcribed from the
disassembly. `--mutation-check` plants one defect at a time in the model:
frame_not_zeroed, arg1_word_dropped, tab_scale_dropped, xy_args_swapped,
corner_order_rotated, x_offsets_alternate, last_draw_omitted and ret_cleans_four.

`d2d` has no counterpart of this function (not compared; skill-tree.md traces it).
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

FUNC = 0x4AAAE0
NAME = "skilltree_panel_draw"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M = 0xFFFFFFFF
MEMSET = 0x681EF0             # memset(buf, byte, count); the caller cleans three words
DRAW = 0x4F6480               # the frame draw: six stack words the callee pops
PANX = 0x71146C               # the x source, from which the base is subtracted
PANY = 0x711470               # added to TOP for y
TOP = 0x7A285C                # the y source
BASE = 0x7A2858               # subtracted from PANX for x
GLOBALS = (PANX, PANY, TOP, BASE)
BUFFER_SIZE = 0x48
N_DRAWS = 8
SENTINEL = 0x5A5A5A5A
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
# the return-address slot machine.call leaves for two stack words; EBP is one below it
ENTRY = SP_INIT - 12
EBP = ENTRY - 4
BUFFER = EBP - BUFFER_SIZE    # ebp-0x48, zeroed by the memset at entry
ARG1_WORD = EBP - 0x14        # dead storage: buffer dword 13 holds a1 at the end
FRAME8_WORD = EBP - 0x08      # written 0 once: buffer dword 16
SAVED_EBP = 0x44444444        # the pushed EBP word, which lives at ebp+0
SAVED_ESI = 0x22222222        # the pushed ESI word at ebp-0x4c
IN_EAX = 0x12345678
SITES = (0x4AAB40, 0x4AAB7A, 0x4AABB1, 0x4AABE7, 0x4AAC27, 0x4AAC60, 0x4AAC99, 0x4AACCD)
# the last call's six words sit from ebp-0x64 (&buffer) up to ebp-0x50 (the zero)
DRAW_SLOTS = EBP - 0x64
RET_WORD = EBP - 0x68         # the last call's return word, left in memory by the stubs
WINDOW_LO = RET_WORD - 4      # one dword of slack below that
WINDOW_HI = ENTRY + 12        # the two stack words above ENTRY stay untouched
FRAME_WORDS = (WINDOW_HI - WINDOW_LO) // 4


def expected_head(tab, draw):
    """The frame index the buffer's first dword holds during draw `draw`."""
    if draw < 4:
        return draw & M
    return (tab * 4 + draw - 4) & M


# (x offset, y offset) per draw in call order: the four corners, then the tab's copies
CORNERS = ((-0x140, -0xE0), (-0x40, -0xE0), (-0x140, -0x30), (-0x40, -0x30)) * 2


def fixed_cases():
    # (a1, a2 the tab, PANX, PANY, TOP, BASE, then one answer per draw)
    return [
        (0x11111111, 0, 0x100, 0xFFFFFFC4, 0, 0x200) + tuple(0xA0000 + i for i in range(N_DRAWS)),
        (0, 1, 0xFFFFFFFE, 0, 0, 0xFFFFFFFF) + tuple(0xB0000 + i for i in range(N_DRAWS)),
        (0x7FFFFFFF, 2, 5, 5, 0x1000, 0xF0000000) + tuple(0xC0000 + i for i in range(N_DRAWS)),
        (0x80000000, 3, 0xFFFFFFFF, 0x80000000, 0, 0x7FFFFFFF) + tuple(0xD0000 + i for i in range(N_DRAWS)),
        (0xDEADBEEF, 0, 0, 0, 0, 0) + tuple(i for i in range(N_DRAWS)),
        (1, 2, 0x5A5A5A5A, 0xF0F0F0F0, 0x0F0F0F0F, 0xAAAAAAAB) + tuple(0xE0000 + i for i in range(N_DRAWS)),
        (0xFFFFFFFF, 1, 0xFFFFFFFC, 4, 0xFFFFFFF8, 0xC) + tuple(0xF0000 + i for i in range(N_DRAWS)),
        (7, 3, 0x2A, 0x2A, 0x2A, 0x2A) + tuple(0x10000 + i for i in range(N_DRAWS)),
    ]


def make_case(rng):
    args = [rng.choice((0, 1, 2, 3, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)) if rng.getrandbits(2)
            else rng.getrandbits(32) for _ in range(2)]
    words = [rng.choice((0, 1, 4, 5, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)) if rng.getrandbits(2)
             else rng.getrandbits(32) for _ in range(len(GLOBALS))]
    answers = [rng.getrandbits(32) for _ in range(N_DRAWS)]
    return tuple(args + words + answers)


def plan(case, mutation=None):
    """What the entry should leave behind, from the disassembly and the case alone."""
    a1, tab = case[0], case[1]
    panx, pany, top, base = case[2:6]
    answers = case[6:]

    x_offs = [corner[0] for corner in CORNERS]
    y_offs = [corner[1] for corner in CORNERS]
    if mutation == "x_offsets_alternate":
        for index in range(N_DRAWS):
            x_offs[index] = -0x40 if x_offs[index] == -0x140 else -0x140
    elif mutation == "corner_order_rotated":
        seq = [corner[1] for corner in CORNERS[:4]]    # the y offsets take the next
        y_offs = [seq[(index + 1) % 4] for index in range(N_DRAWS)]   # corner's value

    heads = [expected_head(tab, draw) for draw in range(N_DRAWS)]
    if mutation == "tab_scale_dropped":
        heads = [draw & M for draw in range(N_DRAWS)]

    draws = []
    for draw in range(N_DRAWS):
        x_word = (panx - base + x_offs[draw]) & M
        y_word = (top + pany + y_offs[draw]) & M
        if mutation == "xy_args_swapped":
            x_word, y_word = y_word, x_word
        draws.append((SITES[draw], BUFFER, x_word, y_word, 0xFFFFFFFF, 5, 0))

    if mutation == "last_draw_omitted":
        draws = draws[:-1]

    # the watched window: sentinel everywhere except what the entry writes or leaves
    vals = {}
    buffer = [0] * (BUFFER_SIZE // 4)                  # zeroed by the memset
    buffer[0] = heads[-1]                              # the last frame index written
    buffer[(ARG1_WORD - BUFFER) // 4] = a1 & M         # dead storage, still readable
    if mutation == "frame_not_zeroed":
        buffer[16] = SENTINEL                          # bug: ebp-8 keeps its old word
    for offset, value in enumerate(buffer):
        vals[BUFFER + 4 * offset] = value
    if mutation == "arg1_word_dropped":
        del vals[ARG1_WORD]                            # bug: the model expects no a1 there
    vals[EBP] = SAVED_EBP                              # the pushed EBP word, popped at the tail
    vals[ENTRY - 0x50] = SAVED_ESI                     # the pushed ESI word, left in memory
    vals[RET_WORD] = SITES[-1]                         # the last call's return word
    vals[ENTRY] = emu.RET_MAGIC                        # popped into EIP, word stays
    vals[ENTRY + 4] = a1                               # the caller's stack words stay
    vals[ENTRY + 8] = tab

    if len(draws):
        last = draws[-1]
        for position, value in enumerate(last[1:]):
            vals[DRAW_SLOTS + 4 * position] = value    # &buffer up to the zero word
    eax = answers[len(draws) - 1] if len(draws) else IN_EAX
    # POP EBP and RET 8 unwind to the caller's ESP: SP_INIT whatever the arg count
    esp = SP_INIT
    if mutation == "ret_cleans_four":
        esp = SP_INIT - 4                              # bug: the ret 8 read as a RET 4

    frame = b"".join(struct.pack("<I", vals.get(WINDOW_LO + 4 * index, SENTINEL))
                     for index in range(FRAME_WORDS))
    return {"frame": frame, "draws": tuple(draws), "heads": tuple(heads),
            "left": (panx, pany, top, base), "esp": esp, "eax": eax, "esi": SAVED_ESI}


MUTATIONS = ("frame_not_zeroed", "arg1_word_dropped", "tab_scale_dropped",
             "xy_args_swapped", "corner_order_rotated", "x_offsets_alternate",
             "last_draw_omitted", "ret_cleans_four")


class Rig:
    """One emulator with the globals planted, memset and the draw stubbed."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.saved_globals = tuple(self.machine.r32(address) for address in GLOBALS)
        self.memsets = ()
        self.draws = ()
        self.answers = ()
        self.machine.hook(MEMSET, self.on_memset, 0)
        self.machine.hook(DRAW, self.on_draw, 6)

    def on_memset(self, e):
        """0x681ef0: records the words it takes, fills the count bytes and returns."""
        buf, byte, count = e.arg(0), e.arg(1), e.arg(2)
        self.memsets += ((e.r32(e.mu.reg_read(UC_X86_REG_ESP)), buf, byte, count),)
        e.mu.mem_write(buf, bytes([byte & 0xFF]) * count)
        return buf

    def on_draw(self, e):
        """0x4f6480: records its site and six words plus the frame index it reads
        through &buffer, and answers one word per call taken from the case."""
        row = ((e.r32(e.mu.reg_read(UC_X86_REG_ESP)),)
               + tuple(e.arg(i) for i in range(6))
               + (e.r32(e.arg(0)),))
        self.draws += (row,)
        return self.answers[len(self.draws) - 1]

    def run(self, case):
        machine = self.machine
        for address, value in zip(GLOBALS, case[2:6], strict=True):
            machine.w32(address, value)
        image = struct.pack("<%dI" % FRAME_WORDS, *([SENTINEL] * FRAME_WORDS))
        machine.mu.mem_write(WINDOW_LO, image)
        self.memsets = ()
        self.draws = ()
        self.answers = case[6:]
        machine.call(FUNC, case[0], case[1], ecx=0x99999999, edx=0x88888888,
                     regs=dict(ebp=SAVED_EBP, esi=SAVED_ESI, eax=IN_EAX),
                     limit=CALL_LIMIT)
        left = tuple(machine.r32(address) for address in GLOBALS)
        for address, value in zip(GLOBALS, self.saved_globals, strict=True):
            machine.w32(address, value)
        return {"frame": machine.read(WINDOW_LO, FRAME_WORDS * 4),
                "memsets": self.memsets,
                "draws": tuple(row[:-1] for row in self.draws),
                "heads": tuple(row[-1] for row in self.draws),
                "left": left,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "eax": machine.mu.reg_read(UC_X86_REG_EAX),
                "esi": machine.mu.reg_read(UC_X86_REG_ESI)}


def describe(key, got, want):
    if isinstance(got, bytes) and isinstance(want, bytes):
        if len(got) != len(want):
            return f"{key}: length got={len(got)} want={len(want)}"
        for index in range(len(got)):
            if got[index] != want[index]:
                word = (index // 4, index % 4)
                return (f"{key}: first difference at +0x{index:x} "
                        f"(word {word[0]}, byte {word[1]}): "
                        f"got=0x{got[index]:02x} want=0x{want[index]:02x}")
    if isinstance(got, tuple) and isinstance(want, (tuple, list)):
        return f"{key}: got={got!r} want={want!r}"
    return f"{key}: got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    rig = Rig(exe)
    fixed = fixed_cases()
    rng = random.Random(seed)
    for number in range(1, count + 1):
        case = fixed[number - 1] if number <= len(fixed) else make_case(rng)
        got = rig.run(case)
        want = plan(case, mutation)
        for key in ("draws", "heads", "frame", "left", "eax", "esi", "esp"):
            if got[key] != want[key]:
                return f"case {number} FUN_{FUNC:08x}: {describe(key, got[key], want[key])}"
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x}: did not return, eip={got['eip']:08x}"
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
