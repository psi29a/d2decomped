# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x507b30 list-record draw walk of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python list_record_draw.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00507b30

`FUN_00507b30` (367 bytes, 0x507b30..0x507c9e) walks the chain of a kind-0xc
control and draws its records. The entry takes the control in ECX and no
stack word, and ends on a plain `RET`. The word at `+0` must be the kind 0xc
or `PUSH 0xd0`, `FUN_00408090`, `FUN_00408a60` with `&DAT_006cc837`, the call
site `0x507b4e` and `FUN_00681e09(-1)` run the internal error path
(runtime-support.md "The internal-error path"). The ident word at `+8` must
carry the bits 0 and 2 against `DAT_006ce268`/`DAT_006ce270`, the first
entries of the `1 << i` table (bit-ops.md), and the chain head at `+0x40`
must be non-null, or 0 is answered. Past the guards `set_font`
(`FUN_00502ef0`, ECX the font at `+0x50`) runs, `FUN_00403040` builds the
iterator over a 0x210-byte stack buffer with the words 0x42f530, 0x100 and 2,
and the font-table getter `FUN_00501a40` answers a byte that `+0x10` less
`+0x18` shifts. The chain at `+0x40` (next `+0x34`) then walks with the index
in ESI: an index outside the skip window k..k+0x18 (`+0x48`) draws nothing;
inside it the magic product by 0x2aaaaaab splits the index into q = index div
6 and r = index mod 6, the record is the recbase (`+0xc`) plus r x 120 and
the point is the shifted getter byte plus q x 20, and three calls run:
`FUN_004f6300` (rect, the words record, point-0xe, record+0x1c, point, 0x55
and 5, `RET 0x18`), `FUN_00526f20` (`narrow_to_wide`, ECX the buffer, EDX the
node, the stack word 0x100, `ret 4`) and `FUN_00502320` (the draw, ECX the
buffer, EDX record+0x20, the words point, 0 and 0, `ret 0xc`, automap.md).
The node equal to the word at `+0x44` adds a second rect (the words
record-1, point-0x10, record+0x76, point+1, 0xff and 1). The walk answers 1,
the guard answers 0.

    00507b30  PUSH EBP
    00507b31  MOV EBP,ESP
    00507b33  SUB ESP,0x210
    00507b39  PUSH EDI
    00507b3a  MOV EDI,ECX                     ; the control
    00507b3c  CMP dword ptr [EDI],0xc         ; the kind guard
    00507b3f  MOV dword ptr [EBP + -0x4],EDI
    00507b42  JZ 0x00507b63
    00507b44  PUSH 0xd0
    00507b49  CALL 0x00408090                 ; hands back its call site
    00507b4e  PUSH EAX
    00507b4f  PUSH 0x6cc837                   ; the empty file name
    00507b54  CALL 0x00408a60                 ; the diagnostic
    00507b59  ADD ESP,0xc
    00507b5c  PUSH -0x1
    00507b5e  CALL 0x00681e09                 ; the fatal exit
    00507b63  MOV EAX,dword ptr [EDI + 0x8]   ; the ident word
    00507b66  TEST dword ptr [0x006ce270],EAX ; bit 2 of the table
    00507b6c  JZ 0x00507c98                   ; 0
    00507b72  TEST dword ptr [0x006ce268],EAX ; bit 0 of the table
    00507b78  JZ 0x00507c98                   ; 0
    00507b7e  CMP dword ptr [EDI + 0x40],0x0  ; the chain head
    00507b82  JZ 0x00507c98                   ; 0
    00507b88  MOV ECX,dword ptr [EDI + 0x50]  ; the font
    00507b8b  PUSH EBX
    00507b8c  PUSH ESI
    00507b8d  CALL 0x00502ef0                 ; set_font
    00507b92  PUSH 0x42f530
    00507b97  PUSH 0x100
    00507b9c  PUSH 0x2
    00507b9e  LEA EAX,[EBP + 0xfffffdf0]      ; the 0x210 stack buffer
    00507ba4  PUSH EAX
    00507ba5  CALL 0x00403040                 ; the iterator constructor
    00507baa  MOV ECX,dword ptr [EDI + 0xc]   ; the record base
    00507bad  MOV EBX,dword ptr [EDI + 0x40]  ; the chain head
    00507bb0  XOR ESI,ESI                     ; the index
    00507bb2  MOV dword ptr [EBP + -0x8],ESI
    00507bb5  MOV dword ptr [EBP + -0xc],ECX
    00507bb8  CALL 0x00501a40                 ; the font-table byte
    00507bbd  MOV EDX,dword ptr [EDI + 0x10]
    00507bc0  SUB EDX,dword ptr [EDI + 0x18]
    00507bc3  ADD EAX,EDX
    00507bc7  MOV dword ptr [EBP + -0x10],EAX ; the shifted point base
    00507bd0  MOV EAX,dword ptr [EDI + 0x48]  ; the skip window k
    00507bd3  CMP ESI,EAX
    00507bd5  JL 0x00507c7b                   ; index < k: skip
    00507bdb  ADD EAX,0x18
    00507bde  CMP ESI,EAX
    00507be0  JGE 0x00507c7b                  ; index >= k + 0x18: skip
    00507be6  MOV EAX,0x2aaaaaab
    00507beb  IMUL ESI                        ; q = index div 6, r = index mod 6
    00507c0c  PUSH 0x5
    00507c14  PUSH 0x55
    00507c23  CALL 0x004f6300                 ; the rect, RET 0x18
    00507c28  PUSH 0x100
    00507c2d  MOV EDX,EBX                     ; the node
    00507c35  CALL 0x00526f20                 ; narrow_to_wide, ret 4
    00507c3a  PUSH 0x0
    00507c3c  PUSH 0x0
    00507c3e  PUSH EDI                        ; the point
    00507c3f  LEA EDX,[ESI + 0x20]            ; record + 0x20
    00507c48  CALL 0x00502320                 ; the draw, ret 0xc
    00507c4d  MOV EAX,dword ptr [EBP + -0x4]
    00507c50  CMP EBX,dword ptr [EAX + 0x44]  ; the special node?
    00507c53  JNZ 0x00507c76
    00507c55  PUSH 0x1
    00507c57  PUSH 0xff
    00507c6c  CALL 0x004f6300                 ; the second rect
    00507c7b  MOV EBX,dword ptr [EBX + 0x34]  ; the next node
    00507c7e  ADD ESI,0x1
    00507c83  MOV dword ptr [EBP + -0x8],ESI
    00507c86  JNZ 0x00507bd0
    00507c8c  POP ESI
    00507c8d  POP EBX
    00507c8e  MOV EAX,0x1
    00507c93  POP EDI
    00507c94  MOV ESP,EBP
    00507c96  POP EBP
    00507c97  RET
    00507c98  XOR EAX,EAX                     ; the guard answer, 0
    00507c9a  POP EDI
    00507c9b  MOV ESP,EBP
    00507c9d  POP EBP
    00507c9e  RET

The oracle hooks the six callees and the error-path trio; the stack window,
the control image, the node chain and the record base come from the case.
`XrefsTo 0x507b30` on 2026-12-11 lists the one data reference at `00507d06`,
the constructor `FUN_00507ca0` (`RET 0x10`) that stores this address at
`+0x1c`, writes the kind 0xc and the two ident bits itself (0x507ccf..0x507cec
through the same two table entries) and zeroes `+0x40`, `+0x44` and `+0x48`.
`Disasm 0x507b30 0x507ca0` on 2026-12-11: the window reaches the next entry
at 0x507ca0; this function ends at 0x507c9e, 367 bytes, the size
game-functions.tsv lists. The callee heads came from `Disasm 0x501a40
0x501a60` (the font-table getter, a plain `RET`) on 2026-12-11 and the names
rows of `set_font` (a plain `RET`, src-frame-draw.md),
`vector_ctor_iterator` (four stack words), `renderer_rect_mode` (`RET 0x18`,
kind10_draw_red_rect.py), `narrow_to_wide` (`ret 4`) and the draw
(`ret 0xc`, automap.md). `--mutation-check` plants one defect at a time in
the model and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x507B30
NAME = "list_record_draw"
SET_FONT = 0x502EF0                        # set_font (names.tsv), plain RET
VECTOR_CTOR = 0x403040                     # vector_ctor_iterator, RET 0x10
BASE_GET = 0x501A40                        # the font-table byte getter
RECT_MODE = 0x4F6300                       # renderer_rect_mode, RET 0x18
NARROW_TO_WIDE = 0x526F20                  # narrow_to_wide, ret 4
DRAW = 0x502320                            # the text draw, ret 0xc
ADDRESS_CALL = 0x408090                    # FUN_00408090, hands back its call site
REPORT = 0x408A60                          # FUN_00408a60, the diagnostic
FATAL_EXIT = 0x681E09                      # FUN_00681e09, exit(-1): the trap
FILE_NAME = 0x6CC837                       # DAT_006cc837, the empty file name
LINE = 0xD0                                # the line word the kind guard pushes
KIND = 0xC                                 # the control kind the guards read
BITS_TABLE = 0x6CE268                      # dword[i] = 1 << i (bit-ops.md)
BITS_TABLE_2 = 0x6CE270                    # the table entry 2, the value 4
VECTOR_ID = 0x42F530                       # the ctor's first stack word
WIDEN_COUNT = 0x100                        # the widen stack word
SKIP_WIDTH = 0x18                          # the skip window width
REC_STRIDE = 120                           # the record slot stride
P_STRIDE = 20                              # the point stride within the base
RECT_COLOR1, RECT_MODE1 = 0x55, 0x5        # the first rect words
RECT_COLOR2, RECT_MODE2 = 0xFF, 0x1        # the special node's rect words
OBJECT = emu.HEAP + 0x400000               # the control
OBJECT_SIZE = 0x60
NODES = emu.HEAP + 0x401000                # the chain nodes
NODE_STRIDE = 0x38                         # the node size, next at +0x34
NODE_NEXT_OFF = 0x34
NODES_SIZE = 0x1000
RECORDS = emu.HEAP + 0x404000              # the record base the +0xc word names
RECORDS_SIZE = 6 * REC_STRIDE
BASE2 = emu.HEAP + 0x405000                # the value the getter hook answers
GUARD = emu.HEAP + 0x406000                # a region nothing may touch
GUARD_SIZE = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex(
    "55" "8b" "ec" "81" "ec" "10" "02" "00"
    "00" "57" "8b" "f9" "83" "3f" "0c" "89"
    "7d" "fc" "74" "1f" "68" "d0" "00" "00"
    "00" "e8" "42" "05" "f0" "ff" "50" "68"
    "37" "c8" "6c" "00" "e8" "07" "0f" "f0"
    "ff" "83" "c4" "0c" "6a" "ff" "e8" "a6"
    "a2" "17" "00" "8b" "47" "08" "85" "05"
    "70" "e2" "6c" "00" "0f" "84" "26" "01"
    "00" "00" "85" "05" "68" "e2" "6c" "00"
    "0f" "84" "1a" "01" "00" "00" "83" "7f"
    "40" "00" "0f" "84" "10" "01" "00" "00"
    "8b" "4f" "50" "53" "56" "e8" "5e" "b3"
    "ff" "ff" "68" "30" "f5" "42" "00" "68"
    "00" "01" "00" "00" "6a" "02" "8d" "85"
    "f0" "fd" "ff" "ff" "50" "e8" "96" "b4"
    "ef" "ff" "8b" "4f" "0c" "8b" "5f" "40"
    "33" "f6" "89" "75" "f8" "89" "4d" "f4"
    "e8" "83" "9e" "ff" "ff" "8b" "57" "10"
    "2b" "57" "18" "03" "c2" "85" "db" "89"
    "45" "f0" "0f" "84" "bc" "00" "00" "00"
    "8b" "47" "48" "3b" "f0" "0f" "8c" "a0"
    "00" "00" "00" "83" "c0" "18" "3b" "f0"
    "0f" "8d" "95" "00" "00" "00" "b8" "ab"
    "aa" "aa" "2a" "f7" "ee" "8b" "c2" "c1"
    "e8" "1f" "03" "c2" "8d" "0c" "40" "03"
    "c9" "8b" "d1" "8b" "ce" "2b" "ca" "8b"
    "d1" "c1" "e2" "04" "2b" "d1" "8b" "4d"
    "f4" "8d" "34" "d1" "6a" "05" "8d" "14"
    "80" "8b" "45" "f0" "6a" "55" "8d" "3c"
    "90" "57" "8d" "4e" "1c" "51" "8d" "57"
    "f2" "52" "56" "e8" "d8" "e6" "fe" "ff"
    "68" "00" "01" "00" "00" "8b" "d3" "8d"
    "8d" "f0" "fd" "ff" "ff" "e8" "e6" "f2"
    "01" "00" "6a" "00" "6a" "00" "57" "8d"
    "56" "20" "8d" "8d" "f0" "fd" "ff" "ff"
    "e8" "d3" "a6" "ff" "ff" "8b" "45" "fc"
    "3b" "58" "44" "75" "21" "6a" "01" "68"
    "ff" "00" "00" "00" "8d" "4f" "01" "51"
    "8d" "56" "76" "52" "83" "c7" "f0" "57"
    "83" "c6" "ff" "56" "e8" "8f" "e6" "fe"
    "ff" "8b" "7d" "fc" "eb" "02" "8b" "f8"
    "8b" "75" "f8" "8b" "5b" "34" "83" "c6"
    "01" "85" "db" "89" "75" "f8" "0f" "85"
    "44" "ff" "ff" "ff" "5e" "5b" "b8" "01"
    "00" "00" "00" "5f" "8b" "e5" "5d" "c3"
    "33" "c0" "5f" "8b" "e5" "5d" "c3"
)
assert len(STOCK) == 0x507C9F - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 200000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                    # the return word, no stack argument
ESP_AFTER_RET = ENTRY_ESP + 4              # the plain RET pops the return word
STACK_WINDOW = 0x240                       # the deepest CALL word reaches 0x23c
ABOVE_WIN = 0x60                           # above the entry: the return word only
SET_FONT_RETURN = 0x507B92                 # the address the set_font CALL left
CTOR_RETURN = 0x507BAA                     # the address the ctor CALL left
BASE_GET_RETURN = 0x507BBD                 # the address the getter CALL left
RECT1_RETURN = 0x507C28                    # the address the first rect CALL left
WIDEN_RETURN = 0x507C3A                    # the address the widen CALL left
DRAW_RETURN = 0x507C4D                     # the address the draw CALL left
RECT2_RETURN = 0x507C71                    # the address the second rect CALL left
ADDRESS_RETURN = 0x507B4E                  # the site FUN_00408090 hands back
REPORT_RETURN = 0x507B59                   # the address the diagnostic CALL left
EXIT_RETURN = 0x507B63                     # the address the fatal CALL left
EXIT_ESP = ENTRY_ESP - 0x220               # the ESP the fatal hook sees
BUF = ENTRY_ESP - 0x214                    # [EBP-0x210], the stack buffer
# the frame slots, as indices into the window below ENTRY_ESP
SAVED_EBP = 0x23C                          # ENTRY_ESP - 0x4, the PUSH EBP
SLOT_OBJ = 0x238                           # [EBP-0x4], the control
SLOT_COUNT = 0x234                         # [EBP-0x8], the index
SLOT_RECBASE = 0x230                       # [EBP-0xc], the record base
SLOT_BASE2 = 0x22C                         # [EBP-0x10], the shifted point base
SAVED_EDI = 0x28                           # ENTRY_ESP - 0x218
SAVED_EBX = 0x24                           # ENTRY_ESP - 0x21c
SAVED_ESI = 0x20                           # ENTRY_ESP - 0x220
W0 = 0x1C                                  # ENTRY_ESP - 0x224, the first call word
W1 = 0x18                                  # ENTRY_ESP - 0x228
W2 = 0x14                                  # ENTRY_ESP - 0x22c
W3 = 0x10                                  # ENTRY_ESP - 0x230
W4 = 0x0C                                  # ENTRY_ESP - 0x234
W5 = 0x08                                  # ENTRY_ESP - 0x238
W6 = 0x04                                  # ENTRY_ESP - 0x23c, the deepest CALL word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


def pattern(size, seed):
    """Deterministic non-zero bytes, so a missed write shows up."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees besides ECX the control, which the case
    fixes; the rest are incoming patterns."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "edx": 0x99990000 + low, "esi": 0x5E000000 + low,
            "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


def control_image(case, seed):
    """The control the case seeds: the kind, the ident, the record base, the
    two shift words, the chain head, the special node, the skip window and
    the font."""
    kind, ident, chain_len, special_at, skip, font, d10, d18, _ = case
    image = bytearray(pattern(OBJECT_SIZE, seed))
    head = NODES if chain_len > 0 else 0
    special = (NODES + special_at * NODE_STRIDE) if special_at >= 0 else 0
    for off, value in ((0x0, kind), (0x8, ident), (0xC, RECORDS), (0x10, d10),
                       (0x18, d18), (0x40, head), (0x44, special),
                       (0x48, skip), (0x50, font)):
        image[off:off + 4] = dword(value)
    return image


def model(case, mutation=None):
    """What the entry should leave: the seven registers, the ESP, the calls it
    makes, the control image, the guard and the two stack windows."""
    kind, ident, chain_len, special_at, skip, font, d10, d18, seed = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    registers["ecx"] = OBJECT
    calls = []
    object_image = control_image(case, seed)
    guard = bytearray(pattern(GUARD_SIZE, seed))
    if mutation == "guard_written":
        guard[0:4] = b"\x00" * 4
    below = bytearray(pattern(STACK_WINDOW, seed))
    above = bytearray(pattern(ABOVE_WIN, seed))
    above[0:4] = (dword(0) if mutation == "return_word_written"
                  else dword(emu.RET_MAGIC))
    below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])   # the PUSH EBP
    if mutation != "saved_edi_missing":
        below[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])   # the PUSH EDI
    if mutation != "object_slot_missing":
        below[SLOT_OBJ:SLOT_OBJ + 4] = dword(OBJECT)          # [EBP-0x4]
    guarded = ident if mutation == "kind_guard_is_id" else kind
    if guarded != KIND:
        return fatal_shape(incoming, below, above, object_image, guard)
    lacks_bit2 = not ident & 4 and mutation != "id_guard_ignores_bit2"
    lacks_bit0 = not ident & 1 and mutation != "id_guard_ignores_bit0"
    null_chain = False
    if chain_len == 0 and mutation != "chain_null_walks":
        null_chain = True
    if lacks_bit2 or lacks_bit0 or null_chain:
        return ret0_shape(incoming, below, above, object_image, guard)
    head = NODES if chain_len > 0 else 0
    special = (NODES + special_at * NODE_STRIDE) if special_at >= 0 else 0
    delta = (d10 - d18) & MASK
    calls.append(("set_font", (font,)))
    if mutation != "saved_ebx_missing":
        below[SAVED_EBX:SAVED_EBX + 4] = dword(incoming["ebx"])
    below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    below[W0:W0 + 4] = dword(SET_FONT_RETURN)
    calls.append(("ctor", (BUF, 2, WIDEN_COUNT, VECTOR_ID)))
    below[W0:W0 + 4] = dword(VECTOR_ID)      # the PUSH at 0x507b92
    below[W1:W1 + 4] = dword(WIDEN_COUNT)    # the PUSH at 0x507b97
    below[W2:W2 + 4] = dword(2)              # the PUSH at 0x507b9c
    below[W3:W3 + 4] = dword(BUF)            # the PUSH EAX at 0x507ba4
    below[W4:W4 + 4] = dword(CTOR_RETURN)    # the CALL word at 0x507ba5
    below[SLOT_COUNT:SLOT_COUNT + 4] = dword(0)
    if mutation != "recbase_slot_missing":
        below[SLOT_RECBASE:SLOT_RECBASE + 4] = dword(RECORDS)
    calls.append(("base_get", (RECORDS,)))
    below[W0:W0 + 4] = dword(BASE_GET_RETURN)
    base2 = (BASE2 + delta) & MASK
    if mutation != "base2_slot_missing":
        below[SLOT_BASE2:SLOT_BASE2 + 4] = dword(base2)
    last_ecx, last_edx = RECORDS, delta
    node = head
    index = 0
    while node:
        low = skip + 1 if mutation == "skip_window_k_plus_one" else skip
        width = (SKIP_WIDTH - 1 if mutation == "window_width_is_0x17"
                 else SKIP_WIDTH)
        drawn = low <= index < skip + width
        if mutation in ("skip_lower_never", "skip_upper_never"):
            drawn = True
        if drawn:
            divisor = 5 if mutation == "slot_div_is_five" else 6
            quotient, remainder = divmod(index, divisor)
            rec = (RECORDS + remainder * REC_STRIDE) & MASK
            point = (base2 + quotient * P_STRIDE) & MASK
            colour = 0x56 if mutation == "rect1_colour_is_0x56" else RECT_COLOR1
            mode = 6 if mutation == "rect1_mode_is_six" else RECT_MODE1
            calls.append(("rect", (rec, (point - 0xe) & MASK,
                                   (rec + 0x1c) & MASK, point, colour, mode)))
            below[W0:W0 + 4] = dword(mode)
            below[W1:W1 + 4] = dword(colour)
            below[W2:W2 + 4] = dword(point)
            below[W3:W3 + 4] = dword(rec + 0x1c)
            below[W4:W4 + 4] = dword(point - 0xe)
            below[W5:W5 + 4] = dword(rec)
            below[W6:W6 + 4] = dword(RECT1_RETURN)
            count = 0xFF if mutation == "widen_count_is_ff" else WIDEN_COUNT
            calls.append(("widen", (BUF, node, count)))
            below[W0:W0 + 4] = dword(count)
            below[W1:W1 + 4] = dword(WIDEN_RETURN)
            draw_x = (rec + 0x1c if mutation == "draw_x_is_rec_plus_0x1c"
                      else rec + 0x20) & MASK
            calls.append(("draw", (BUF, draw_x, point, 0, 0)))
            below[W0:W0 + 4] = dword(0)
            below[W1:W1 + 4] = dword(0)
            below[W2:W2 + 4] = dword(point)
            below[W3:W3 + 4] = dword(DRAW_RETURN)
            last_ecx, last_edx = BUF, (rec + 0x20) & MASK
            is_special = node == special
            if mutation == "special_never":
                is_special = False
            elif mutation == "special_always":
                is_special = True
            if is_special:
                calls.append(("rect", ((rec - 1) & MASK, (point - 0x10) & MASK,
                                       (rec + 0x76) & MASK, (point + 1) & MASK,
                                       RECT_COLOR2, RECT_MODE2)))
                below[W0:W0 + 4] = dword(RECT_MODE2)
                below[W1:W1 + 4] = dword(RECT_COLOR2)
                below[W2:W2 + 4] = dword(point + 1)
                below[W3:W3 + 4] = dword(rec + 0x76)
                below[W4:W4 + 4] = dword(point - 0x10)
                below[W5:W5 + 4] = dword(rec - 1)
                below[W6:W6 + 4] = dword(RECT2_RETURN)
                last_ecx, last_edx = (point + 1) & MASK, (rec + 0x76) & MASK
        node = (NODES + (index + 1) * NODE_STRIDE
                if index + 1 < chain_len else 0)
        index += 1
        if mutation != "counter_missing":
            below[SLOT_COUNT:SLOT_COUNT + 4] = dword(index)
    registers["eax"] = 0 if mutation == "answer_is_zero" else 1
    registers["ecx"] = 0 if mutation == "final_ecx_is_zero" else last_ecx
    registers["edx"] = 0 if mutation == "final_edx_is_zero" else last_edx
    esp = ENTRY_ESP if mutation == "esp_is_not_after_ret" else ESP_AFTER_RET
    return {"calls": tuple(calls), "ended": "return", "registers": registers,
            "esp": esp, "object": bytes(object_image), "guard": bytes(guard),
            "below": bytes(below), "above": bytes(above)}


def ret0_shape(incoming, below, above, object_image, guard):
    """What a guard answers: 0, with the control in ECX and the incoming
    EDX, the pops restoring EDI and EBP."""
    registers = dict(incoming)
    registers["eax"] = 0
    registers["ecx"] = OBJECT
    return {"calls": (), "ended": "return", "registers": registers,
            "esp": ESP_AFTER_RET, "object": bytes(object_image),
            "guard": bytes(guard), "below": bytes(below), "above": bytes(above)}


def fatal_shape(incoming, below, above, object_image, guard):
    """What the kind guard leaves: the diagnostic trio, the fatal registers
    and the ESP of the exit hook. The real runs of the cases come here only
    for the kind-0xd case."""
    registers = dict(incoming)
    registers["eax"] = 0                    # the diagnostic answers 0
    registers["ecx"] = OBJECT
    registers["edi"] = OBJECT               # MOV EDI,ECX at 0x507b3a
    registers["ebp"] = ENTRY_ESP - 4        # MOV EBP,ESP at 0x507b31
    calls = (("address", (ADDRESS_RETURN,)),
             ("report", (FILE_NAME, ADDRESS_RETURN, LINE)),
             ("exit", (MASK,)))
    below[SAVED_EBX:SAVED_EBX + 4] = dword(MASK)         # the PUSH -1 at 0x507b5c
    below[SAVED_ESI:SAVED_ESI + 4] = dword(EXIT_RETURN)  # the CALL word at 0x507b5e
    below[W0:W0 + 4] = dword(FILE_NAME)                  # the PUSH at 0x507b4f
    below[W1:W1 + 4] = dword(REPORT_RETURN)              # the CALL word at 0x507b54
    return {"calls": calls, "ended": "exit", "registers": registers,
            "esp": EXIT_ESP, "object": bytes(object_image),
            "guard": bytes(guard), "below": bytes(below), "above": bytes(above)}


MUTATIONS = ("kind_guard_is_id", "id_guard_ignores_bit2",
             "id_guard_ignores_bit0", "chain_null_walks", "slot_div_is_five",
             "skip_window_k_plus_one", "skip_lower_never", "skip_upper_never",
             "window_width_is_0x17", "rect1_colour_is_0x56",
             "rect1_mode_is_six", "widen_count_is_ff",
             "draw_x_is_rec_plus_0x1c", "special_never", "special_always",
             "final_ecx_is_zero", "final_edx_is_zero", "answer_is_zero",
             "esp_is_not_after_ret", "saved_edi_missing", "saved_ebx_missing",
             "counter_missing", "recbase_slot_missing", "base2_slot_missing",
             "guard_written", "return_word_written", "object_slot_missing")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}"
        return "registers differ but no field does"
    if key == "calls":
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return f"record {index}: got={got[index]!r} want={want[index]!r}"
        return f"got={len(got)} records want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator running the entry with the six callees and the error-path
    trio hooked, and the control, the node chain, the record base, the guard
    and the stack windows the case seeds. The bits table gets its `1 << i`
    values, the way the game's init leaves it."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.exit_esp = 0
        machine.hook(SET_FONT, self.on_set_font, 0)
        machine.hook(VECTOR_CTOR, self.on_ctor, 4)
        machine.hook(BASE_GET, self.on_base_get, 0)
        machine.hook(RECT_MODE, self.on_rect, 6)
        machine.hook(NARROW_TO_WIDE, self.on_widen, 1)
        machine.hook(DRAW, self.on_draw, 3)
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)

    def on_set_font(self, current):
        """FUN_00502ef0: ECX the font id."""
        self.calls.append(("set_font", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return 0

    def on_ctor(self, current):
        """FUN_00403040: the buffer and the three stack words."""
        self.calls.append(("ctor", tuple(current.arg(index)
                                         for index in range(4))))
        return 0

    def on_base_get(self, current):
        """FUN_00501a40: ECX the record base, and the byte the walk shifts."""
        self.calls.append(("base_get", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return BASE2

    def on_rect(self, current):
        """FUN_004f6300: six stack words, RET 0x18."""
        self.calls.append(("rect", tuple(current.arg(index)
                                         for index in range(6))))
        return 0

    def on_widen(self, current):
        """FUN_00526f20: ECX the buffer, EDX the node, the count word."""
        self.calls.append(("widen", (
            current.mu.reg_read(UC_X86_REG_ECX),
            current.mu.reg_read(UC_X86_REG_EDX),
            current.arg(0))))
        return 0

    def on_draw(self, current):
        """FUN_00502320: ECX the buffer, EDX the record word and three stack
        words."""
        self.calls.append(("draw", (
            current.mu.reg_read(UC_X86_REG_ECX),
            current.mu.reg_read(UC_X86_REG_EDX),
            current.arg(0), current.arg(1), current.arg(2))))
        return 0

    def on_address(self, current):
        """FUN_00408090: four bytes that hand back the address their CALL left."""
        site = current.r32(current.mu.reg_read(UC_X86_REG_ESP))
        self.calls.append(("address", (site,)))
        return site

    def on_report(self, current):
        """FUN_00408a60: the file name, the call site and the line, and 0."""
        self.calls.append(("report", tuple(current.arg(index)
                                           for index in range(3))))
        return 0

    def on_exit(self, current):
        """FUN_00681e09: the fatal exit, which the real code does not pass."""
        self.exit_esp = current.mu.reg_read(UC_X86_REG_ESP)
        self.calls.append(("exit", (current.arg(0),)))
        raise Fatal(current.arg(0))

    def run(self, case):
        """(the kind, the ident, the chain length, the special node index, the
        skip window k, the font, the two shift words, the seed)."""
        machine = self.machine
        mu = machine.mu
        kind, ident, chain_len, special_at, skip, font, d10, d18, seed = case
        incoming = incoming_of(seed)
        self.calls = []
        self.exit_esp = 0
        mu.mem_write(OBJECT, bytes(control_image(case, seed)))
        node_image = bytearray(pattern(NODES_SIZE, seed))
        for index in range(chain_len):
            nxt = (NODES + (index + 1) * NODE_STRIDE
                   if index + 1 < chain_len else 0)
            node_image[index * NODE_STRIDE + NODE_NEXT_OFF:
                        index * NODE_STRIDE + NODE_NEXT_OFF + 4] = dword(nxt)
        mu.mem_write(NODES, bytes(node_image))
        mu.mem_write(RECORDS, pattern(RECORDS_SIZE, seed))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        for bit in range(8):
            machine.w32(BITS_TABLE + 4 * bit, 1 << bit)
        machine.w32(BITS_TABLE_2, 4)
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(ABOVE_WIN, seed))
        ended = "return"
        try:
            machine.call(FUNC, ecx=OBJECT, edx=incoming["edx"],
                         regs=dict((name, incoming[name])
                                   for name in ENTRY_REGISTERS),
                         limit=CALL_LIMIT)
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": (self.exit_esp if ended == "exit" else
                        mu.reg_read(UC_X86_REG_ESP)),
                "object": bytes(mu.mem_read(OBJECT, OBJECT_SIZE)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, ABOVE_WIN))}


REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; compare the run against the model
    key by key. Return a message on the first difference, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} kind={case[0]:#x} "
                        f"ident={case[1]:#x} chain={case[2]:#x} "
                        f"skip={case[4]:#x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if want["ended"] == "return":
            eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
            if eip != emu.RET_MAGIC:
                return (f"case {number} FUN_{FUNC:08x} did not return: "
                        f"eip=0x{eip:08x}")
    return None


def fixed_cases():
    """Ten shapes: the two-node walk with the special head node, a one-node
    walk without one, the two ident guards, the null chain, the kind guard,
    the skip window lower edge, a 40-node chain with both skip edges, the
    record wrap at 6 with the special tail node, and a chain the skip window
    leaves without a body."""
    return [(0xC, 0x5, 2, 0, 0, 1, 0x10, 0x0, 3),
            (0xC, 0x5, 1, -1, 0, 0, 0x20, 0x10, 5),
            (0xC, 0x1, 1, 0, 0, 1, 0, 0, 7),
            (0xC, 0x4, 1, 0, 0, 1, 0, 0, 41),
            (0xC, 0x5, 0, -1, 0, 1, 0, 0, 11),
            (0xD, 0xC, 1, 0, 0, 1, 0, 0, 13),
            (0xC, 0x5, 4, 1, 2, 1, 0, 0, 17),
            (0xC, 0x5, 40, 9, 8, 2, 0x18, 0x8, 19),
            (0xC, 0xD, 7, 6, 0, 1, 0, 0, 23),
            (0xC, 0x7, 1, -1, 0x18, 3, 0, 0, 29)]


def random_case(rng):
    """A control shape: the ident, the chain length up to 40 nodes, the
    special node index, the skip window, the font and the two shift words.
    The kind stays 0xc; the fixed kind-0xd case covers the fatal path."""
    chain_len = rng.choice((0, 1, 2, 3, 5, 6, 7, 12, 24, 40,
                            rng.randrange(41)))
    ident = rng.choice((0x5, 0x7, 0xD, 0x15, 0x1, 0x4, 0xC,
                        rng.randrange(0x100)))
    special_at = (rng.choice((-1, rng.randrange(chain_len)))
                  if chain_len else -1)
    skip = rng.choice((0, 1, 2, 8, 0x18, rng.randrange(0x20)))
    font = rng.choice((0, 1, 2, 3, rng.randrange(16)))
    return (0xC, ident, chain_len, special_at, skip, font,
            rng.randrange(0x40), rng.randrange(0x40), rng.getrandbits(24))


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
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {options.count} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                print(f"MUTATION NOT CAUGHT: {name}")
                raise SystemExit(f"FUN_{FUNC:08x}.{name} is not caught")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()