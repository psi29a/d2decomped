# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00511e10 on game.exe 1.14d, against a model from its disassembly.

Run: cd tools/emu && .venv/bin/python cel_box_screen_overlap.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00511e10

`FUN_00511e10` (`0x511e10..0x511e73`, 99 bytes, 41 instructions, read
2026-12-08) takes three stack words (an x, a y and a flag) and `EDI` a cel, and
ends on `RET 0xc` (the bytes from `DumpBytes 0x511e10 0x511e73 0x63`,
2026-12-08):

    00511e10  PUSH EBP                       ; 55
    00511e11  MOV EBP,ESP                    ; 8b ec
    00511e13  PUSH EBX                       ; 53           [ebp-0x4]
    00511e14  PUSH ESI                       ; 56           [ebp-0x8]
    00511e15  PUSH EDI                       ; 57           [ebp-0xc]
    00511e16  CALL 0x006018c0                ; e8 a5 fa 0e 00  the cel's width, RET 0x4
    00511e1b  PUSH EDI                       ; 57           the argument slot again
    00511e1c  MOV EBX,EAX                    ; 8b d8
    00511e1e  CALL 0x006018f0                ; e8 cd fa 0e 00  the cel's height, RET 0x4
    00511e23  CMP dword ptr [EBP + 0x10],0x0 ; 83 7d 10 00   the third argument
    00511e27  MOV ESI,EAX                    ; 8b f0
    00511e29  JZ 0x00511e32                  ; 74 07
    00511e2b  SUB dword ptr [EBP + 0x8],ESI  ; 29 75 08     the first argument, written back
    00511e2e  ADD EBX,ESI                    ; 03 de        the width takes the height
    00511e30  SAR ESI,0x1                    ; d1 fe        the height, halved as a signed word
    00511e32  PUSH EDI                       ; 57
    00511e33  CALL 0x00601920                ; e8 e8 fa 0e 00  the cel's offset_x, RET 0x4
    00511e38  MOV ECX,dword ptr [EBP + 0x8]  ; 8b 4d 08
    00511e3b  ADD ECX,EAX                    ; 03 c8        the left column
    00511e3d  CMP ECX,dword ptr [0x007c9138] ; 3b 0d 38 91 7c 00  the buffer width
    00511e43  JGE 0x00511e68                 ; 7d 23
    00511e45  ADD EBX,ECX                    ; 03 d9
    00511e47  JS 0x00511e68                  ; 78 1f
    00511e49  PUSH EDI                       ; 57
    00511e4a  CALL 0x00601950                ; e8 01 fb 0e 00  the cel's offset_y, RET 0x4
    00511e4f  MOV ECX,dword ptr [EBP + 0xc]  ; 8b 4d 0c
    00511e52  ADD ECX,EAX                    ; 03 c8        the bottom row
    00511e54  JS 0x00511e68                  ; 78 12
    00511e56  SUB ECX,ESI                    ; 2b ce
    00511e58  CMP ECX,dword ptr [0x007c913c] ; 3b 0d 3c 91 7c 00  the buffer height
    00511e5e  JGE 0x00511e68                 ; 7d 08
    00511e60  POP ESI                        ; 5e           the cel is on the buffer
    00511e61  XOR EAX,EAX                    ; 33 c0
    00511e63  POP EBX                        ; 5b
    00511e64  POP EBP                        ; 5d
    00511e65  RET 0xc                        ; c2 0c 00
    00511e68  POP ESI                        ; 5e           the cel is off the buffer
    00511e69  MOV EAX,0x1                    ; b8 01 00 00 00
    00511e6e  POP EBX                        ; 5b
    00511e6f  POP EBP                        ; 5d
    00511e70  RET 0xc                        ; c2 0c 00

The four callees are the DC6 header getters [cels.md](cels.md) lists:
`0x6018c0` reads `[cel + 0x04]` (width), `0x6018f0` reads `[cel + 0x08]`
(height), `0x601920` reads `[cel + 0x0c]` (offset_x) and `0x601950` reads
`[cel + 0x10]` (offset_y); none of them has a names.tsv row, so they are cited
by address. Each takes the cel as its one stack word and ends on `RET 0x4`, so
the `PUSH EDI` before each call is that word and the getter pops it: the slot at
`[ebp - 0xc]` is the argument of the first call and the `PUSH EDI` at 0x511e1b,
0x511e32 and 0x511e49 put the same word back for the calls after it. `EDI` has
no `POP` in the epilogue; it is only ever pushed. `DAT_007c9138` and
`DAT_007c913c` are the draw buffer's width and height (gdi-driver.md:155,
automap.md:84).

So the reading: the width and the height of the cel in `EDI`, then when the
third argument is non-zero the first argument loses the height (written back to
`[ebp + 0x8]`), the width gains it and the height is halved as a signed word.
The four tests, all signed and all jumping to the `MOV EAX,1` label:
`left = x + offset_x` against `DAT_007c9138` (`JGE`), `width + left` against 0
(`JS`), `top = y + offset_y` against 0 (`JS`) and `top - height` against
`DAT_007c913c` (`JGE`). A cel that clears the four returns 0, one that fails
any of them returns 1; `left` and `width + left` are the two edges of the x
span and `top` and `top - height` the two edges of the row span, so the answer
is 0 when the span meets the buffer and 1 when it does not. `width + left` is
the same word with or without the flag (the height leaves the x and comes back
in the width), while `left` and `top - height` move with it. The fourth getter
only runs when the two x tests pass, so a case sees two, three or four calls.

`XrefsTo 0x511e10` (2026-12-08) lists no reference, and
`build/gaps/functions.tsv` on 2026-12-08 counts 0 callers and 4 callees.

The observables of one case: the hook events in order (the getter's name, the
ESP it is entered at against the entry ESP, the return address it reads from the
stack, the argument word it reads from the stack), `EAX`, `EBX`, `ECX`, `EDX`,
`ESI`, `EDI`, `EBP`, the ESP the `RET 0xc` leaves, `EIP == emu.RET_MAGIC`, the
`0x30` bytes of frame from the entry ESP - 0x20 (the slot the `CALL` return word
lands in, the argument slot, the three saved registers, the saved `EBP`, the
return word and the three arguments the first of which the function writes
back), a `0x20`
byte band under that frame, the `0x20` bytes of the two globals from
`0x7c9130`, and two blocks nothing writes: the cel's and a heap block. The four
getters answer one word of the case each and those four words differ, so the
model has to give back the right one; `ECX` comes back as the value the last
test compared, which is a third observable of the path taken. The fixed cases
put each bound on both sides of its test, inclusive (`left` at `DAT_007c9138`
and one below, `width + left` at 0 and at -1, `top` at 0 and at -1,
`top - height` at `DAT_007c913c` and one below), the flag on 0 and on 1 with
the height at 0, 1, a positive even word, `0x80000000` and `0xffffffff` (the
`SAR` sign), the buffer words negative, and the width at `0x7fffffff` so
`width + left` wraps. The random cases clear the four tests four times in five,
so the answer is 0 most of the time, and put one bound a step past an edge in
the other runs.

`--mutation-check` plants one defect at a time in the model: the flag arm
(`flag_test_inverted`, `flag_ignored`, `sar_dropped`, `sar_is_logical`,
`height_halved_first`, `x_sub_dropped`, `width_add_dropped`), the four tests
(`left_test_inverted`, `right_test_inverted`, `top_test_inverted`,
`bottom_test_inverted`), the calls and what the hooks read
(`width_call_missing`, `height_call_missing`, `offset_x_call_missing`,
`offset_y_call_missing`, `offset_y_called_early`, `argument_word_is_zero`,
`esp_delta_off_by_four`, `call_site_is_sibling`), the answers the getters give
(`width_answer_is_height`, `offset_x_answer_is_width`,
`offset_y_answer_is_offset_x`), the arithmetic (`offset_x_add_dropped`,
`right_add_dropped`, `bottom_height_sub_dropped`, `bounds_swapped`), the answer
and the registers (`return_is_zero`, `return_is_one`, `return_is_ecx`,
`ebx_not_kept`, `esi_not_kept`, `edi_not_kept`, `ebp_not_restored`,
`ecx_is_zero`, `edx_not_kept`, `esp_off_by_four`), the frame
(`pushed_edi_missing`, `saved_frame_not_written`, `call_site_is_width`,
`arg_x_store_missing`, `arg_x_store_at_arg_y`) and the blocks nothing writes
(`cel_block_written`, `heap_written`, `band_written`, `globals_written`).

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x511E10
NAME = "cel_box_screen_overlap"
STOCK = bytes.fromhex(
    "558bec535657e8a5fa0e00578bd8e8cdfa0e00837d10008bf0740729750803de"
    "d1fe57e8e8fa0e008b4d0803c83b0d38917c007d2303d9781f57e801fb0e008b"
    "4d0c03c878122bce3b0d3c917c007d085e33c05b5dc20c005eb8010000005b5d"
    "c20c00")
WIDTH_GET = 0x6018C0               # [cel+0x04], RET 0x4
HEIGHT_GET = 0x6018F0              # [cel+0x08], RET 0x4
OFFSET_X_GET = 0x601920            # [cel+0x0c], RET 0x4
OFFSET_Y_GET = 0x601950            # [cel+0x10], RET 0x4
GETTER_STACK = 1                   # the words their RET 0x4 leaves
BUFFER_AT, BUFFER_BYTES = 0x7C9130, 0x20
W_OFFSET, H_OFFSET = 0x08, 0x0C    # DAT_007c9138 and DAT_007c913c inside it
CEL_BYTES, HEAP_BYTES = 0x40, 0x40
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.call starts
ENTRY_ESP = SP_INIT - 0x10          # emu.call pushes RET_MAGIC and the three arguments
ESP_AFTER_RET = ENTRY_ESP + 0x10    # the RET 0xc over the return word and the three
ESP_CALL = -0x14                    # a hook is entered under the CALL's return word
FRAME_LOW = ENTRY_ESP - 0x20        # the deepest word is a call's return site, -0x14
FRAME, BELOW = 0x30, 0x20
BELOW_LOW = FRAME_LOW - BELOW
# the slots of the frame, from FRAME_LOW: the return site a CALL leaves, the
# argument slot, the three saved registers, the saved EBP, the return word and
# the three arguments
OFF_SITE, OFF_ARG_SLOT = 0x0C, 0x10
OFF_ESI, OFF_EBX, OFF_EBP = 0x14, 0x18, 0x1C
OFF_RET, OFF_ARG_X, OFF_ARG_Y, OFF_ARG_FLAG = 0x20, 0x24, 0x28, 0x2C
SITE_WIDTH, SITE_HEIGHT = FUNC + 0x0B, FUNC + 0x13
SITE_OFFSET_X, SITE_OFFSET_Y = FUNC + 0x28, FUNC + 0x3F
CEL_INDEX = 0x20000000         # the cel the cases point EDI at, filled per Rig


def signed(value):
    """A 32-bit word as the signed value its CMP and JS read."""
    return value - 0x100000000 if value & 0x80000000 else value


def word(value):
    return value & MASK


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


FIELDS = ("width", "height", "off_x", "off_y", "x", "y", "flag", "w_global",
          "h_global", "ecx_in", "edx_in", "ebx_in", "esi_in", "edi_in", "ebp_in",
          "seed")


def fields(case):
    """One case by name; the order of the tuple is written here once."""
    return dict(zip(FIELDS, case, strict=True))


def fixed_cases():
    """(width, height, off_x, off_y, x, y, flag, w_global, h_global): the four
    tests cleared, then each one failed on its bound and one below it, the flag
    with the height at 0, 1, a positive word, 0x80000000 and 0xffffffff, the
    buffer words on both sign edges and the width at 0x7fffffff so
    width + left wraps. Rows 16 and 17 differ only in the flag: the halved
    height is what takes the second of them past DAT_007c913c."""
    rows = (
        (0x00000040, 0x00000020, 0x00000004, 0x00000008, 0x00000100,
         0x00000080, 0, 0x00000200, 0x00000100),      # the flag off: on the buffer
        (0x00000040, 0x00000020, 0x00000004, 0x00000008, 0x00000100,
         0x00000080, 1, 0x00000200, 0x00000100),      # the flag on: on the buffer
        (0x00000010, 0x00000020, 0x00000000, 0x00000000, 0x00000200,
         0x00000040, 0, 0x00000200, 0x00000100),      # left at the width: off
        (0x00000010, 0x00000020, 0x00000000, 0x00000000, 0x000001FF,
         0x00000040, 0, 0x00000200, 0x00000100),      # left one below: on
        (0x00000010, 0x00000020, 0x00000000, 0x00000000, 0x00000000,
         0x00000040, 0, 0x80000000, 0x00000100),      # a negative width: off
        (0x00000000, 0x00000020, 0x00000000, 0x00000000, 0x00000000,
         0x00000040, 0, 0x00000200, 0x00000100),      # width + left at 0: on
        (0xFFFFFFFF, 0x00000020, 0x00000000, 0x00000000, 0x00000000,
         0x00000040, 0, 0x00000200, 0x00000100),      # width + left at -1: off
        (0x00000040, 0x80000000, 0x00000004, 0x00000008, 0x00000100,
         0x00000080, 1, 0x00000200, 0x00000100),      # the flag with 0x80000000
        (0x00000040, 0x00000001, 0x00000004, 0x00000008, 0x00000100,
         0x00000080, 1, 0x00000200, 0x00000100),      # the flag with 1
        (0x00000040, 0xFFFFFFFF, 0x00000004, 0x00000008, 0x00000100,
         0x00000080, 1, 0x00000200, 0x00000100),      # the flag with -1
        (0x00000040, 0x00000020, 0x00000004, 0x80000000, 0x00000100,
         0x00000000, 0, 0x00000200, 0x00000100),      # top negative: off
        (0x00000040, 0x00000020, 0x00000004, 0x00000000, 0x00000100,
         0x00000000, 0, 0x00000200, 0x00000100),      # top at 0: on
        (0x00000040, 0x00000020, 0x00000004, 0x00000008, 0x00000100,
         0x00000118, 0, 0x00000200, 0x00000100),      # top - height at the height: off
        (0x00000040, 0x00000020, 0x00000004, 0x00000008, 0x00000100,
         0x00000117, 0, 0x00000200, 0x00000100),      # one below it: on
        (0x00000040, 0x00000020, 0x00000004, 0x00000008, 0x00000100,
         0x00000080, 0, 0x00000200, 0x80000000),      # a negative height: off
        (0x7FFFFFFF, 0x00000020, 0x00000001, 0x00000008, 0x00000001,
         0x00000080, 0, 0x00000200, 0x00000100),      # width + left wraps: off
        (0x00000040, 0x00000040, 0x00000000, 0x00000000, 0x00000100,
         0x00000100, 0, 0x00000200, 0x000000D0),      # the whole height: on
        (0x00000040, 0x00000040, 0x00000000, 0x00000000, 0x00000100,
         0x00000100, 1, 0x00000200, 0x000000D0),      # the halved height: off
        (0x00000040, 0x00000000, 0x00000004, 0x00000008, 0x00000100,
         0x00000080, 1, 0x00000200, 0x00000100),      # the flag with a height of 0
        (0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000,
         0x00000000, 0, 0x00000001, 0x00000001),      # the four fields at 0: on
    )
    return [(width, height, off_x, off_y, x, y, flag, w_global, h_global,
             0x5A5A0000 + index, 0x0B000000 + index, 0x0C000000 + index,
             0x0D000000 + index, CEL_INDEX + index, 0x0E000000 + index, index)
            for index, (width, height, off_x, off_y, x, y, flag, w_global,
                        h_global) in enumerate(rows)]


def random_case(rng):
    """One run in five puts a bound a step past its test, so the x span starts
    at the buffer width, ends at -1, the row span starts at -1 and the row span
    ends at the buffer height; the other four runs in five clear the four tests
    and the answer is 0. The flag is set once in four, and then the x is drawn
    so the shifted left column is the one the case means."""
    flag = 1 if rng.randrange(4) == 0 else 0
    width = rng.randrange(0, 0x100)
    height = rng.randrange(0, 0x100)
    off_x = rng.randrange(-0x20, 0x20)
    off_y = rng.randrange(-0x20, 0x20)
    half = signed(height) >> 1 if flag else height
    width_span = word(width + (height if flag else 0))
    left = rng.randrange(1, 0x100)
    top = rng.randrange(1, 0x100)
    bottom = word(top - half)
    w_global, h_global = 0x400, 0x400
    kind = rng.randrange(4) if rng.randrange(20) < 4 else -1
    if kind == 0:
        w_global = left                       # left reaches the buffer width
    elif kind == 1:
        left = word(-1 - width_span)          # width + left comes back at -1
    elif kind == 2:
        top = 0xFFFFFFFF                      # the row span starts at -1
    elif kind == 3:
        h_global = bottom                     # the row span reaches its height
    x = word(left - off_x + (height if flag else 0))
    y = word(top - off_y)
    return (width, height, off_x, off_y, x, y, flag, w_global, h_global,
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(31) + 1,
            rng.getrandbits(31) + 1, CEL_INDEX + rng.randrange(16),
            rng.getrandbits(31) + 1, rng.getrandbits(8))


class Rig:
    """One emulator with the four getters hooked; each case answers them with
    the words the case carries and refills the blocks and the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes "
                             "the oracle rebuilds")
        self.cel = machine.alloc(CEL_BYTES, zero=False)
        self.heap = machine.alloc(HEAP_BYTES, zero=False)
        self.answers = ()
        self.events = ()
        machine.hook(WIDTH_GET, self.on_width, GETTER_STACK)
        machine.hook(HEIGHT_GET, self.on_height, GETTER_STACK)
        machine.hook(OFFSET_X_GET, self.on_offset_x, GETTER_STACK)
        machine.hook(OFFSET_Y_GET, self.on_offset_y, GETTER_STACK)

    def _enter(self, event):
        """One event: the getter's name, the ESP it is entered at against the
        entry ESP, the return address and the argument word it reads from the
        emulated stack."""
        machine = self.machine
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        self.events += ((event, esp - ENTRY_ESP, machine.r32(esp),
                         machine.arg(0)),)

    def on_width(self, event):
        self._enter("width")
        return self.answers[0]

    def on_height(self, event):
        self._enter("height")
        return self.answers[1]

    def on_offset_x(self, event):
        self._enter("offset_x")
        return self.answers[2]

    def on_offset_y(self, event):
        self._enter("offset_y")
        return self.answers[3]

    def run(self, case):
        """(width, height, off_x, off_y, x, y, flag, w_global, h_global,
        ecx_in, edx_in, ebx_in, esi_in, edi_in, ebp_in, seed): plant the blocks
        and the frame, call the function with the three arguments and the case's
        registers, and return what it left behind."""
        case = fields(case)
        machine = self.machine
        mu = machine.mu
        seed = case["seed"]
        self.answers = (case["width"], case["height"], case["off_x"],
                        case["off_y"])
        self.events = ()
        machine.mu.mem_write(BUFFER_AT, globals_image(case))
        machine.mu.mem_write(self.cel, pattern(CEL_BYTES, seed & 0x7F))
        machine.mu.mem_write(self.heap, pattern(HEAP_BYTES, (seed + 2) & 0x7F))
        machine.mu.mem_write(FRAME_LOW, pattern(FRAME, (seed + 3) & 0x7F))
        machine.mu.mem_write(BELOW_LOW, pattern(BELOW, (seed + 4) & 0x7F))
        machine.call(FUNC, case["x"], case["y"], case["flag"],
                     ecx=case["ecx_in"], edx=case["edx_in"],
                     regs={"ebx": case["ebx_in"], "esi": case["esi_in"],
                           "edi": case["edi_in"], "ebp": case["ebp_in"]},
                     limit=CALL_LIMIT)
        return {
            "events": self.events,
            "frame": bytes(machine.read(FRAME_LOW, FRAME)),
            "band": bytes(machine.read(BELOW_LOW, BELOW)),
            "buffer": bytes(machine.read(BUFFER_AT, BUFFER_BYTES)),
            "cel": bytes(machine.read(self.cel, CEL_BYTES)),
            "heap": bytes(machine.read(self.heap, HEAP_BYTES)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def arg_x(case):
    """What the first argument slot holds at the end: the cel's height taken
    off the case's x when the third argument is non-zero, and the case's x
    itself otherwise."""
    return word(case["x"] - case["height"]) if case["flag"] else case["x"]


def globals_image(case, mutation=None):
    """The 0x20 bytes at 0x7c9130 as the case plants them."""
    data = bytearray(pattern(BUFFER_BYTES, (case["seed"] + 5) & 0x7F))
    data[W_OFFSET:W_OFFSET + 4] = dword(case["w_global"])
    data[H_OFFSET:H_OFFSET + 4] = dword(case["h_global"])
    if mutation == "globals_written":
        data[W_OFFSET - 4] ^= 0x55
    return bytes(data)


def frame_image(case, last_site, mutation=None):
    """The stack region as the call should leave it, from the case's words: the
    pattern with the saved registers, the saved EBP, the return word, the
    argument slot the PUSH EDI leaves, the last return site the CALL wrote, the
    three arguments emu.call pushed and the first of them as the flag's arm
    wrote it back."""
    data = bytearray(pattern(FRAME, (case["seed"] + 3) & 0x7F))
    writes = [(OFF_ESI, case["esi_in"]), (OFF_EBX, case["ebx_in"]),
              (OFF_EBP, case["ebp_in"]), (OFF_RET, emu.RET_MAGIC),
              (OFF_ARG_SLOT, case["edi_in"]), (OFF_SITE, last_site),
              (OFF_ARG_X, arg_x(case)), (OFF_ARG_Y, case["y"]),
              (OFF_ARG_FLAG, case["flag"])]
    if mutation == "pushed_edi_missing":
        writes = [row for row in writes if row[0] != OFF_ARG_SLOT]
    elif mutation == "saved_frame_not_written":
        writes = [row for row in writes if row[0] != OFF_EBP]
    elif mutation == "call_site_is_width":
        writes = [(OFF_SITE, SITE_WIDTH) if offset == OFF_SITE else (offset, value)
                  for offset, value in writes]
    elif mutation == "arg_x_store_missing":
        writes = [row for row in writes if row[0] != OFF_ARG_X]
    elif mutation == "arg_x_store_at_arg_y":
        writes = [(OFF_ARG_Y, arg_x(case)) if offset == OFF_ARG_X else (offset, value)
                  for offset, value in writes]
    for offset, value in writes:
        data[offset:offset + 4] = dword(value)
    return bytes(data)


def real_stop(case):
    """Where the real code stops: the name of the first test it fails, or
    "answer" when the span meets the buffer. Read off the case's words alone."""
    case = fields(case)
    height, flagged = case["height"], case["flag"] != 0
    x = word(case["x"] - height) if flagged else case["x"]
    width = word(case["width"] + height) if flagged else case["width"]
    half = word(signed(height) >> 1) if flagged else height
    left = word(x + case["off_x"])
    if signed(left) >= signed(case["w_global"]):
        return "left"
    if signed(word(width + left)) < 0:
        return "right"
    top = word(case["y"] + case["off_y"])
    if signed(top) < 0:
        return "top"
    bottom = word(top - half)
    return "bottom" if signed(bottom) >= signed(case["h_global"]) else "answer"


def plan(case, mutation=None):
    """Everything one case should leave, from the case's words and the
    disassembly: the calls the getters are entered with, the answer, the
    registers the epilogue and the RET leave, the frame and the blocks nothing
    writes."""
    raw = case
    case = fields(case)
    height = case["height"]
    x, half = case["x"], case["height"]
    width = case["height"] if mutation == "width_answer_is_height" else case["width"]
    flagged = case["flag"] != 0
    if mutation == "flag_test_inverted":
        flagged = not flagged
    elif mutation == "flag_ignored":
        flagged = False
    if flagged:
        x = word(x - height)
        width = word(width + height)
        half = word(signed(height) >> 1)
        if mutation == "sar_dropped":
            half = height
        elif mutation == "sar_is_logical":
            half = height >> 1
        elif mutation == "height_halved_first":
            x = word(case["x"] - half)
            width = word(case["width"] + half)
        if mutation == "x_sub_dropped":
            x = case["x"]
        if mutation == "width_add_dropped":
            width = case["width"]
    events = [("width", ESP_CALL, SITE_WIDTH, case["edi_in"]),
              ("height", ESP_CALL, SITE_HEIGHT, case["edi_in"])]
    offset_x = case["off_x"]
    if mutation == "offset_x_answer_is_width":
        offset_x = case["width"]
    left = word(x + (0 if mutation == "offset_x_add_dropped" else offset_x))
    width_bound = case["h_global"] if mutation == "bounds_swapped" else case["w_global"]
    offset_y = case["off_x"] if mutation == "offset_y_answer_is_offset_x" else case["off_y"]
    top = word(case["y"] + offset_y)
    bottom = word(top - (0 if mutation == "bottom_height_sub_dropped" else half))
    right = width if mutation == "right_add_dropped" else word(width + left)
    events.append(("offset_x", ESP_CALL, SITE_OFFSET_X, case["edi_in"]))
    # the four tests, each against the word the disassembly compares; a test the
    # mutation inverts answers the other way
    stop = None
    if (signed(left) >= signed(width_bound)) != (mutation == "left_test_inverted"):
        stop = "left"
    if stop is None and (signed(right) < 0) != (mutation == "right_test_inverted"):
        stop = "right"
    if stop is None:
        events.append(("offset_y", ESP_CALL, SITE_OFFSET_Y, case["edi_in"]))
        if (signed(top) < 0) == (mutation == "top_test_inverted"):
            if (signed(bottom) >= signed(case["h_global"])) != (
                    mutation == "bottom_test_inverted"):
                stop = "bottom"
            else:
                stop = "answer"
        else:
            stop = "top"
    elif mutation == "offset_y_called_early":
        events.append(("offset_y", ESP_CALL, SITE_OFFSET_Y, case["edi_in"]))
    # what the hooks record, mutated once the calls the path runs are known
    if mutation == "argument_word_is_zero":
        events = [(name, esp, site, 0) for name, esp, site, _ in events]
    elif mutation == "esp_delta_off_by_four":
        events = [(name, esp - 4, site, arg) for name, esp, site, arg in events]
    elif mutation == "call_site_is_sibling":
        events = [(name, esp, site + 8, arg) for name, esp, site, arg in events]
    dropped = {"width_call_missing": 0, "height_call_missing": 1,
               "offset_x_call_missing": 2, "offset_y_call_missing": 3}
    if mutation in dropped:
        gone = dropped[mutation]
        events = [row for index, row in enumerate(events) if index != gone]
    ecx = {"left": left, "right": left, "top": top, "bottom": bottom,
           "answer": bottom}[stop]
    eax = 0 if stop == "answer" else 1
    if mutation == "return_is_zero":
        eax = 0
    elif mutation == "return_is_one":
        eax = 1
    elif mutation == "return_is_ecx":
        eax = ecx
    # the frame's return word is the site the real code called last
    site = SITE_OFFSET_X if real_stop(raw) in ("left", "right") else SITE_OFFSET_Y
    data = bytearray(pattern(CEL_BYTES, case["seed"] & 0x7F))
    if mutation == "cel_block_written":
        data[0x14] ^= 0x55
    heap = bytearray(pattern(HEAP_BYTES, (case["seed"] + 2) & 0x7F))
    if mutation == "heap_written":
        heap[0x08] ^= 0x55
    band = bytearray(pattern(BELOW, (case["seed"] + 4) & 0x7F))
    if mutation == "band_written":
        band[0x10] ^= 0x55
    return {
        "events": tuple(events),
        "frame": frame_image(case, site, mutation),
        "band": bytes(band),
        "buffer": globals_image(case, mutation),
        "cel": bytes(data),
        "heap": bytes(heap),
        "eax": eax,
        "ebx": 0 if mutation == "ebx_not_kept" else case["ebx_in"],
        "ecx": 0 if mutation == "ecx_is_zero" else ecx,
        "edx": 0 if mutation == "edx_not_kept" else case["edx_in"],
        "esi": 0 if mutation == "esi_not_kept" else case["esi_in"],
        "edi": 0 if mutation == "edi_not_kept" else case["edi_in"],
        "ebp": 0 if mutation == "ebp_not_restored" else case["ebp_in"],
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("events", "frame", "band", "buffer", "cel", "heap", "eax", "ebx",
               "ecx", "edx", "esi", "edi", "ebp", "esp")

MUTATIONS = ("flag_test_inverted", "flag_ignored", "sar_dropped",
             "sar_is_logical", "height_halved_first", "x_sub_dropped",
             "width_add_dropped", "left_test_inverted", "right_test_inverted",
             "top_test_inverted", "bottom_test_inverted", "width_call_missing",
             "height_call_missing", "offset_x_call_missing",
             "offset_y_call_missing", "offset_y_called_early",
             "argument_word_is_zero", "esp_delta_off_by_four",
             "call_site_is_sibling", "width_answer_is_height",
             "offset_x_answer_is_width", "offset_y_answer_is_offset_x",
             "offset_x_add_dropped", "right_add_dropped",
             "bottom_height_sub_dropped", "bounds_swapped", "return_is_zero",
             "return_is_one", "return_is_ecx", "ebx_not_kept", "esi_not_kept",
             "edi_not_kept", "ebp_not_restored", "ecx_is_zero",
             "edx_not_kept", "esp_off_by_four", "pushed_edi_missing",
             "saved_frame_not_written", "call_site_is_width",
             "arg_x_store_missing", "arg_x_store_at_arg_y", "cel_block_written",
             "heap_written", "band_written", "globals_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("frame", "band", "buffer", "cel", "heap"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"{key}[{i}]: got=0x{got[i]:02x} want=0x{want[i]:02x} "
                        f"(length {len(got)}/{len(want)})")
        return f"{key} length got={len(got)} want={len(want)}"
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"events[{i}]: got={left!r} want={right!r}"
        return f"events count got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = plan(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {NAME} inputs={case!r} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} {NAME} did not return: "
                    f"eip={got['eip']:08x}")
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
    if not exe.exists():
        raise SystemExit(f"{exe} does not exist")
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
