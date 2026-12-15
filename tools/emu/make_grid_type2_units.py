# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x552000 seed-grid type 2 unit walk of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python make_grid_type2_units.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00552000

`FUN_00552000` (318 bytes, 0x552000..0x55213e) walks a two-step grid over a
rectangle record and makes type 2 units where the placement check answers 1.
The entry takes the rectangle in arg0, the game in ECX and the room in EDX.
It loads `objects_row` (FUN_00640e90, names.tsv) index 7 once, takes the
spawn-record pointer of the game at +0x10f0 through FUN_00546fa0 (run real,
`MOV EAX,[ECX+0x10f0]; RET`), which the walk treats as an eight-byte seed
cell, and then loops: x from the rectangle's B to A+B+1 and y from D to
C+D+1, both by 2. Each grid point steps the cell as `lo x 0x6ac690c5 + hi`
(64-bit product, the low word plus the high word) and derives a step of 7 or
11 from the low bits (`AND AL,3; NEG AL; SBB EAX,EAX; AND EAX,0xfffffffc;
ADD EAX,0xb`: a nonzero low pair gives -4 + 0xb = 7, a zero pair 0 + 0xb). The placement check FUN_005502f0 (0x1420 bytes, `RET 0xc`,
hooked here) takes ECX the room, ESI the {x, y} pair and the stack words
(room, row+0xd0, row+0xd4); its answer 1 with a non-null room makes a unit
through the server's unit maker FUN_00555230 (ECX 2 the type, EDX the step,
seven stack words x, y, game, room, 1, 0, 0; `RET 0x1c`, the maker of the
`unit_type_2_make` row), and the walk counts those, stopping at 32. The
answer is 1.

    00552000  PUSH EBP
    00552003  SUB ESP,0x28
    00552008  MOV ESI,dword ptr [EBP + 0x8]   ; the rectangle record
    0055200e  MOV EBX,ECX                     ; the game
    00552013  MOV EDI,EDX                     ; the room
    00552015  LEA EDX,[EAX + ECX*0x1 + 0x1]   ; A+B+1, the x bound
    00552022  LEA EDX,[EAX + ECX*0x1 + 0x1]   ; C+D+1, the y bound
    00552026  PUSH 0x7
    00552038  CALL 0x00640e90                 ; objects_row, index 7
    00552044  CALL 0x00546fa0                 ; the game spawn cell at +0x10f0
    0055204b  MOV EAX,dword ptr [ESI]         ; x = B
    00552050  MOV dword ptr [EBP - 0x4],EAX
    00552053  JNC 0x00552111                  ; B past the bound: done, 1
    00552060  MOV EBX,dword ptr [ESI + 0x4]   ; y = D
    00552070  MOV EAX,dword ptr [EDI]         ; the cell, low word
    00552072  MOV ECX,0x6ac690c5
    00552077  MUL ECX
    0055207e  ADD EAX,ECX                     ; + the high word, CF out
    00552085  ADC EDX,ESI                     ; the new high word
    00552087  AND AL,0x3
    00552089  NEG AL                          ; CF = (low bits != 0)
    00552094  SBB EAX,EAX
    00552096  AND EAX,0xfffffffc              ; 0 or 0xfffffffc
    00552099  ADD EAX,0xb                     ; step 11 or 7
    005520ae  PUSH EDX                        ; row+0xd4
    005520af  PUSH EAX                        ; row+0xd0
    005520b3  PUSH ECX                        ; the room
    005520b4  CALL 0x005502f0                 ; the placement check, RET 0xc
    005520b9  CMP EAX,0x1
    005520bc  JNZ 0x005520f0                  ; no unit
    005520be  MOV EAX,dword ptr [EBP - 0x8]   ; the room
    005520c1  TEST EAX,EAX
    005520c3  JZ 0x0055211f                   ; the offline block
    005520c8  PUSH 0x0
    005520cc  PUSH 0x1
    005520d8  MOV ECX,0x2
    005520dd  CALL 0x00555230                 ; the unit maker, RET 0x1c
    005520e8  CMP EAX,0x20                    ; 32 units cap
    005520ee  JGE 0x00552111
    005520f0  ADD EBX,0x2                     ; y += 2
    005520f6  JC 0x00552070
    00552102  ADD EAX,0x2                     ; x += 2
    0055210b  JC 0x00552060
    00552111  POP EDI
    00552112  POP ESI
    00552113  MOV EAX,0x1
    00552118  POP EBX
    00552119  MOV ESP,EBP
    0055211b  POP EBP
    0055211c  RET 0x4
    0055211f  PUSH 0xa88                      ; line 2696, inside the body
    00552124  CALL 0x00408090                 ; hands back its call site
    00552129  PUSH EAX
    0055212a  PUSH 0x6cc837                   ; the empty file name
    0055212f  CALL 0x00408a60                 ; the diagnostic
    00552134  ADD ESP,0xc
    00552137  PUSH -0x1
    00552139  CALL 0x00681e09                 ; the fatal exit

runtime-support.md "The internal-error path" describes the four-call
sequence. The offline block at 0x55211f sits inside the 318-byte extent and
is reached only when the check answers 1 and the room is null; the oracle
hooks FUN_00681e09 as a trap that raises, and the check fails a run that
enters it, so the cases here stay on the return path. `XrefsTo 0x552000` on
2026-12-11 lists no callers. `Disasm 0x552000 0x552160` on 2026-12-11: the
window reaches the next entry at 0x552140; this function ends at 0x55213e,
318 bytes, the size game-functions.tsv lists. The callee heads came from
`Disasm 0x546fa0 0x546fe0`, `Disasm 0x5502f0 0x550420` and
`Disasm 0x555230 0x555370` on 2026-12-11; the spawn-record pointer of the
game at +0x10f0 matches the objgroup rows of unnamed-frontier.md, and the
maker is the one named in the `unit_type_2_make` row (names.tsv).
`--mutation-check` plants one defect at a time in the model and requires
each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x552000
NAME = "make_grid_type2_units"
OBJECTS_ROW = 0x640E90                  # objects_row (names.tsv), stdcall (index)
CHECK = 0x5502F0                        # the placement check, RET 0xc, hooked
UNIT_MAKE = 0x555230                    # the server's unit maker, RET 0x1c
ADDRESS_CALL = 0x408090                 # FUN_00408090, hands back its call site
REPORT = 0x408A60                       # FUN_00408a60, the diagnostic
FATAL_EXIT = 0x681E09                   # FUN_00681e09, exit(-1): the trap
FILE_NAME = 0x6CC837                    # DAT_006cc837, the empty file name
LINE = 0xA88                            # line 2696, the offline block
MULT = 0x6AC690C5                       # the cell multiplier
ROW_INDEX = 7                           # the objects_row index
UNIT_CAP = 32                           # the walk stops at 32 units
UNIT_TYPE = 2                           # ECX at the maker CALL
GAME_SPAWN_OFF = 0x10F0                 # the spawn-record pointer of the game
ROW_D0_OFF = 0xD0                       # the record words the check takes
ROW_D4_OFF = 0xD4
RECT = emu.HEAP + 0x300800              # the rectangle record, arg0
RECT_SIZE = 0x10
CELL = emu.HEAP + 0x300900              # the seed cell the game pointer names
CELL_SIZE = 0x10
ROW = emu.HEAP + 0x300A00               # the objects_row answer
ROW_SIZE = 0xD8
GAME = emu.HEAP + 0x301000              # the fake game struct
GAME_SIZE = 0x1100
GUARD = emu.HEAP + 0x303000             # a region nothing may touch
GUARD_SIZE = 0x20
ROOM = emu.HEAP + 0x303100              # the room value; nothing reads it
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex(
    "55"
    "8b" "ec"
    "83" "ec" "28"
    "53"
    "56"
    "8b" "75" "08"
    "8b" "46" "08"
    "8b" "d9"
    "8b" "0e"
    "57"
    "8b" "fa"
    "8d" "54" "08" "01"
    "8b" "46" "0c"
    "8b" "4e" "04"
    "89" "55" "ec"
    "8d" "54" "08" "01"
    "6a" "07"
    "89" "7d" "f8"
    "89" "5d" "e4"
    "89" "55" "f0"
    "c7" "45" "f4" "00" "00" "00" "00"
    "e8" "53" "ee" "0e" "00"
    "8b" "d7"
    "8b" "cb"
    "89" "45" "e8"
    "e8" "57" "4f" "ff" "ff"
    "8b" "f8"
    "8b" "06"
    "3b" "45" "ec"
    "89" "45" "fc"
    "0f" "83" "b8" "00" "00" "00"
    "8d" "a4" "24" "00" "00" "00" "00"
    "8b" "5e" "04"
    "3b" "5d" "f0"
    "0f" "83" "96" "00" "00" "00"
    "89" "45" "d8"
    "90"
    "8b" "07"
    "b9" "c5" "90" "c6" "6a"
    "f7" "e1"
    "8b" "4f" "04"
    "33" "f6"
    "03" "c1"
    "89" "07"
    "8b" "4d" "f8"
    "13" "d6"
    "24" "03"
    "f6" "d8"
    "89" "57" "04"
    "8d" "75" "d8"
    "89" "5d" "dc"
    "1b" "c0"
    "83" "e0" "fc"
    "83" "c0" "0b"
    "89" "45" "e0"
    "8b" "45" "e8"
    "8b" "90" "d4" "00" "00" "00"
    "8b" "80" "d0" "00" "00" "00"
    "52"
    "50"
    "8b" "45" "08"
    "51"
    "e8" "37" "e2" "ff" "ff"
    "83" "f8" "01"
    "75" "32"
    "8b" "45" "f8"
    "85" "c0"
    "74" "5a"
    "8b" "55" "e4"
    "6a" "00"
    "6a" "00"
    "6a" "01"
    "50"
    "8b" "45" "fc"
    "52"
    "8b" "55" "e0"
    "53"
    "50"
    "b9" "02" "00" "00" "00"
    "e8" "4e" "31" "00" "00"
    "8b" "45" "f4"
    "83" "c0" "01"
    "83" "f8" "20"
    "89" "45" "f4"
    "7d" "21"
    "83" "c3" "02"
    "3b" "5d" "f0"
    "0f" "82" "74" "ff" "ff" "ff"
    "8b" "45" "fc"
    "8b" "75" "08"
    "83" "c0" "02"
    "3b" "45" "ec"
    "89" "45" "fc"
    "0f" "82" "4f" "ff" "ff" "ff"
    "5f"
    "5e"
    "b8" "01" "00" "00" "00"
    "5b"
    "8b" "e5"
    "5d"
    "c2" "04" "00"
    "68" "88" "0a" "00" "00"
    "e8" "67" "5f" "eb" "ff"
    "50"
    "68" "37" "c8" "6c" "00"
    "e8" "2c" "69" "eb" "ff"
    "83" "c4" "0c"
    "6a" "ff"
    "e8" "cb" "fc" "12" "00"
)
assert len(STOCK) == 0x55213E - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 200000
STACK_WINDOW = 0x60                     # the unit CALL reaches 0x58 below
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                 # the return word and the one argument
ESP_AFTER_RET = ENTRY_ESP + 8           # RET 0x4 pops the return word and the argument
ROW_RETURN = 0x55203D                   # the address the objects_row CALL left
RNG_RETURN = 0x552049                   # the address the FUN_00546fa0 CALL left
CHECK_RETURN = 0x5520B9                 # the address the check CALL left
UNIT_RETURN = 0x5520E2                  # the address the maker CALL left
# the frame slots, as indices into the window below ENTRY_ESP
SAVED_EBP = 0x5C                        # ENTRY_ESP - 0x4, the PUSH EBP
SLOT_X = 0x58                           # [EBP-0x4], the x cursor
SLOT_ROOM = 0x54                        # [EBP-0x8], the room
SLOT_COUNT = 0x50                       # [EBP-0xc], the units made
SLOT_BOUND_Y = 0x4C                     # [EBP-0x10], the y bound
SLOT_BOUND_X = 0x48                     # [EBP-0x14], the x bound
SLOT_ROW = 0x44                         # [EBP-0x18], the objects_row answer
SLOT_GAME = 0x40                        # [EBP-0x1c], the game
SLOT_STEP = 0x3C                        # [EBP-0x20], the step
SLOT_Y = 0x38                           # [EBP-0x24], the y cursor
SLOT_XCOPY = 0x34                       # [EBP-0x28], the {x, y} pair base
SAVED_EBX = 0x30                        # ENTRY_ESP - 0x30
SAVED_ESI = 0x2C                        # ENTRY_ESP - 0x34
SAVED_EDI = 0x28                        # ENTRY_ESP - 0x38
W0 = 0x24                               # ENTRY_ESP - 0x3C, the first call word
W1 = 0x20                               # ENTRY_ESP - 0x40
W2 = 0x1C                               # ENTRY_ESP - 0x44
W3 = 0x18                               # ENTRY_ESP - 0x48
W4 = 0x14                               # ENTRY_ESP - 0x4C
W5 = 0x10                               # ENTRY_ESP - 0x50
W6 = 0x0C                               # ENTRY_ESP - 0x54
W7 = 0x08                               # ENTRY_ESP - 0x58, the maker CALL word
ARG0_WORD = 0x04                        # ENTRY_ESP + 0x4, the rectangle record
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
    """The seven registers the entry sees; ECX the game and EDX the room, the
    case supplies both, so here they are the incoming patterns."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x0C0C0000 + low, "edx": 0x99990000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def model(case, mutation=None):
    """What the entry should leave: the seven registers, `ESP`, the calls it
    makes, the four memory regions, the guard and the two stack windows."""
    rect_b, rect_d, rect_a, rect_c, room, answer, lo, hi, row_d0, row_d4, seed = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    registers["ecx"] = GAME
    registers["edx"] = room
    calls = []
    index = 8 if mutation == "objects_row_index_is_eight" else ROW_INDEX
    calls.append(("objects_row", (index,)))
    bound_x = (rect_a + rect_b + 1) & MASK
    bound_y = (rect_c + rect_d + 1) & MASK
    if mutation == "bound_x_is_a_plus_b":
        bound_x = (rect_a + rect_b) & MASK
    elif mutation == "bound_y_is_c_plus_d":
        bound_y = (rect_c + rect_d) & MASK
    cell_lo, cell_hi = lo, hi
    rect_image = bytearray(pattern(RECT_SIZE, seed))
    rect_image[0:4] = dword(rect_b)
    rect_image[4:8] = dword(rect_d)
    rect_image[8:12] = dword(rect_a)
    rect_image[12:16] = dword(rect_c)
    cell_image = bytearray(pattern(CELL_SIZE, seed))
    cell_image[0:4] = dword(lo)
    cell_image[4:8] = dword(hi)
    row_image = bytearray(pattern(ROW_SIZE, seed))
    row_image[ROW_D0_OFF:ROW_D0_OFF + 4] = dword(row_d0)
    row_image[ROW_D4_OFF:ROW_D4_OFF + 4] = dword(row_d4)
    game_image = bytearray(pattern(GAME_SIZE, seed))
    game_image[GAME_SPAWN_OFF:GAME_SPAWN_OFF + 4] = dword(CELL)
    guard = bytearray(pattern(GUARD_SIZE, seed))
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    below[SAVED_EBX:SAVED_EBX + 4] = dword(incoming["ebx"])
    below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    if mutation != "saved_edi_missing":
        below[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])
    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = (dword(0) if mutation == "return_word_written"
                  else dword(emu.RET_MAGIC))
    if mutation != "arg_word_missing":
        above[ARG0_WORD:ARG0_WORD + 4] = dword(RECT)
    below[SLOT_BOUND_X:SLOT_BOUND_X + 4] = dword(bound_x)
    below[SLOT_ROOM:SLOT_ROOM + 4] = dword(room)
    below[SLOT_GAME:SLOT_GAME + 4] = dword(GAME)
    below[SLOT_BOUND_Y:SLOT_BOUND_Y + 4] = dword(bound_y)
    below[SLOT_COUNT:SLOT_COUNT + 4] = dword(0)
    below[W0:W0 + 4] = dword(ROW_INDEX)          # the PUSH 0x7
    below[W1:W1 + 4] = dword(ROW_RETURN)         # the CALL at 0x552038
    below[SLOT_ROW:SLOT_ROW + 4] = dword(ROW)    # after objects_row
    below[W0:W0 + 4] = dword(RNG_RETURN)         # the CALL at 0x552044, real
    if mutation == "guard_written":
        guard[0:4] = b"\x00" * 4
    x = rect_b
    below[SLOT_X:SLOT_X + 4] = dword(x)
    count = 0
    last_ecx, last_edx = GAME, room      # what the real FUN_00546fa0 leaves
    stopped = False
    while not stopped and x < bound_x:
        y = rect_d
        if y < bound_y:                    # the JNC at 0x552066 skips the copy
            if mutation != "xcopy_missing":
                below[SLOT_XCOPY:SLOT_XCOPY + 4] = dword(x)
        while y < bound_y:
            product = cell_lo * MULT
            product_lo = product & MASK
            product_hi = (product >> 32) & MASK
            total = product_lo + cell_hi
            carry = 1 if total > MASK else 0
            cell_lo = total & MASK
            cell_hi = (product_hi + carry) & MASK
            if mutation == "cell_adds_no_hi":
                cell_lo = product_lo
                cell_hi = product_hi
            elif mutation == "cell_hi_drops_carry":
                cell_hi = product_hi
            bits = cell_lo & 3
            if mutation == "step_bits_is_0xff":
                bits = cell_lo & 0xFF
            step = 11 if bits == 0 else 7
            if mutation == "step_is_swapped":
                step = 11 if bits == 0 else 3
            below[SLOT_Y:SLOT_Y + 4] = dword(y)
            if mutation != "step_local_missing":
                below[SLOT_STEP:SLOT_STEP + 4] = dword(step)
            check_args = (room, x, y, room, row_d0, row_d4)
            if mutation == "row_fields_swapped":
                check_args = (room, x, y, room, row_d4, row_d0)
            calls.append(("check", check_args))
            below[W0:W0 + 4] = dword(row_d4)     # the PUSH EDX at 0x5520ae
            below[W1:W1 + 4] = dword(row_d0)     # the PUSH EAX at 0x5520af
            below[W2:W2 + 4] = dword(room)       # the PUSH ECX at 0x5520b3
            below[W3:W3 + 4] = dword(CHECK_RETURN)
            last_ecx, last_edx = room, row_d4
            makes = answer == 1
            if mutation == "answer_zero_makes":
                makes = makes or answer == 0
            if mutation == "false_exit_on_room_zero" and room == 0 and not makes:
                return exit_shape(calls, registers, below, above, rect_image,
                                  cell_image, row_image, game_image, guard)
            if makes:
                if mutation == "false_exit_on_answer":
                    return exit_shape(calls, registers, below, above, rect_image,
                                      cell_image, row_image, game_image, guard)
                if room == 0:
                    raise SystemExit("model: a case reached the offline block")
                calls.append(("unit", (UNIT_TYPE, step,
                                       (x, y, GAME, room, 1, 0, 0))))
                below[W0:W0 + 4] = dword(0)      # the maker CALL words
                below[W1:W1 + 4] = dword(0)
                below[W2:W2 + 4] = dword(1)
                below[W3:W3 + 4] = dword(room)
                below[W4:W4 + 4] = dword(GAME)
                below[W5:W5 + 4] = dword(y)
                below[W6:W6 + 4] = dword(x)
                below[W7:W7 + 4] = dword(UNIT_RETURN)
                count += 1
                below[SLOT_COUNT:SLOT_COUNT + 4] = dword(count)
                last_ecx, last_edx = UNIT_TYPE, step
                cap = UNIT_CAP
                if mutation == "cap_is_31":
                    cap = 31
                elif mutation == "cap_is_33":
                    cap = 33
                if count >= cap:
                    stopped = True
                    break
            if mutation == "counter_every_iteration":
                count += 1
                below[SLOT_COUNT:SLOT_COUNT + 4] = dword(count)
                if count >= UNIT_CAP:
                    stopped = True
                    break
            y = (y + (1 if mutation == "y_step_is_one" else 2)) & MASK
        if stopped:
            break
        x = (x + (1 if mutation == "x_step_is_one" else 2)) & MASK
        below[SLOT_X:SLOT_X + 4] = dword(x)
    registers["eax"] = 0 if mutation == "answer_is_zero" else 1
    registers["ecx"] = 0 if mutation == "final_ecx_is_zero" else last_ecx
    registers["edx"] = 0 if mutation == "final_edx_is_zero" else last_edx
    esp = (ENTRY_ESP + 4 if mutation == "esp_is_not_after_ret"
           else ESP_AFTER_RET)
    cell_image[0:4] = dword(cell_lo)
    cell_image[4:8] = dword(cell_hi)
    return {"calls": tuple(calls), "registers": registers, "esp": esp,
            "rect": bytes(rect_image), "cell": bytes(cell_image),
            "row": bytes(row_image), "game": bytes(game_image),
            "guard": bytes(guard), "below": bytes(below), "above": bytes(above)}


def exit_shape(calls, registers, below, above, rect_image, cell_image,
               row_image, game_image, guard):
    """What the model would leave had the walk entered the offline block: the
    diagnostic answer, the exit record and a frame ESP the real code does not
    take. The real runs of the cases never come here."""
    regs = dict(registers)
    regs["eax"] = 0
    return {"calls": tuple(calls) + (("exit", (MASK,)),),
            "registers": regs, "esp": ENTRY_ESP - 0x10,
            "rect": bytes(rect_image), "cell": bytes(cell_image),
            "row": bytes(row_image), "game": bytes(game_image),
            "guard": bytes(guard), "below": bytes(below), "above": bytes(above)}


MUTATIONS = ("step_is_swapped", "step_bits_is_0xff", "cell_adds_no_hi",
             "cell_hi_drops_carry", "bound_x_is_a_plus_b", "bound_y_is_c_plus_d",
             "cap_is_31", "cap_is_33", "answer_zero_makes",
             "false_exit_on_answer", "false_exit_on_room_zero",
             "counter_every_iteration", "y_step_is_one", "x_step_is_one",
             "row_fields_swapped", "final_ecx_is_zero", "final_edx_is_zero",
             "answer_is_zero", "objects_row_index_is_eight",
             "esp_is_not_after_ret", "saved_edi_missing", "step_local_missing",
             "xcopy_missing", "guard_written", "return_word_written",
             "arg_word_missing")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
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
    """One emulator running the entry with the objects row, the check, the
    maker and the error-path trio hooked (the spawn-cell getter runs real),
    and the rectangle, the cell, the row record, the game struct, the guard
    and the stack windows the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.exit_esp = 0
        self.answer = 0
        machine.hook(OBJECTS_ROW, self.on_objects_row, 1)
        machine.hook(CHECK, self.on_check, 3)
        machine.hook(UNIT_MAKE, self.on_unit, 7)
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)

    def on_objects_row(self, current):
        """FUN_00640e90: the index word, and the record at 0x96d470 + index x 0x1c0."""
        self.calls.append(("objects_row", (current.arg(0),)))
        return ROW

    def on_check(self, current):
        """FUN_005502f0: ECX the room, ESI the {x, y} pair, three stack words."""
        esi = current.mu.reg_read(UC_X86_REG_ESI)
        self.calls.append(("check", (
            current.mu.reg_read(UC_X86_REG_ECX),
            current.r32(esi), current.r32(esi + 4),
            current.arg(0), current.arg(1), current.arg(2))))
        return self.answer

    def on_unit(self, current):
        """FUN_00555230: ECX the type, EDX the step and seven stack words."""
        self.calls.append(("unit", (
            current.mu.reg_read(UC_X86_REG_ECX),
            current.mu.reg_read(UC_X86_REG_EDX),
            tuple(current.arg(index) for index in range(7)))))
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
        """(rect B, rect D, rect A, rect C, the room, the check answer, the
        cell low, the cell high, row+0xd0, row+0xd4, the seed)."""
        machine = self.machine
        mu = machine.mu
        rect_b, rect_d, rect_a, rect_c, room, answer, lo, hi, row_d0, row_d4, seed = case
        incoming = incoming_of(seed)
        self.calls = []
        self.exit_esp = 0
        self.answer = answer
        rect_image = bytearray(pattern(RECT_SIZE, seed))
        rect_image[0:4] = dword(rect_b)
        rect_image[4:8] = dword(rect_d)
        rect_image[8:12] = dword(rect_a)
        rect_image[12:16] = dword(rect_c)
        mu.mem_write(RECT, bytes(rect_image))
        mu.mem_write(CELL, pattern(CELL_SIZE, seed))
        cell = machine.view("seed", CELL)
        cell.low = lo
        cell.high = hi
        row_image = bytearray(pattern(ROW_SIZE, seed))
        row_image[ROW_D0_OFF:ROW_D0_OFF + 4] = dword(row_d0)
        row_image[ROW_D4_OFF:ROW_D4_OFF + 4] = dword(row_d4)
        mu.mem_write(ROW, bytes(row_image))
        game_image = bytearray(pattern(GAME_SIZE, seed))
        game_image[GAME_SPAWN_OFF:GAME_SPAWN_OFF + 4] = dword(CELL)
        mu.mem_write(GAME, bytes(game_image))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        ended = "return"
        try:
            machine.call(FUNC, RECT, ecx=GAME, edx=room,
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
                "rect": bytes(mu.mem_read(RECT, RECT_SIZE)),
                "cell": bytes(mu.mem_read(CELL, CELL_SIZE)),
                "row": bytes(mu.mem_read(ROW, ROW_SIZE)),
                "game": bytes(mu.mem_read(GAME, GAME_SIZE)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}


REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; a run that enters the offline
    block fails at once. Return a message on the first difference between the
    run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        if got["ended"] != "return":
            return (f"case {number} FUN_{FUNC:08x} b={case[0]:#x} "
                    f"room={case[4]:#x} answer={case[5]:#x} entered the "
                    f"offline block at 0x55211f")
        want = model(case, mutation)
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} b={case[0]:#x} "
                        f"a={case[2]:#x} c={case[3]:#x} answer={case[5]:#x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def fixed_cases():
    """Ten shapes: the small grid with a carrying cell, a grid that makes
    nothing, a null room the check refuses, the step-11 cell, the 32-unit cap,
    the wrapped x bound, the wrapped y bound, an answer above 1, the cap
    counter walked without units, and a one-column grid with a full cell."""
    return [(0x10, 0x20, 4, 2, ROOM, 1, MASK, 0x70000000, 0x111, 0x222, 3),
            (8, 8, 6, 4, ROOM, 0, 0x12345678, 0, 0x111, 0x222, 5),
            (0x40, 0x40, 2, 0, 0, 0, 0, 0, 0x300, 0x400, 7),
            (0x20, 0x30, 2, 0, ROOM, 1, 52, 0, 0x500, 0x600, 11),
            (0, 0, 64, 0, ROOM, 1, 1, 0, 0x700, 0x800, 13),
            (0x80, 0x90, MASK, 2, ROOM, 1, 7, 7, 9, 10, 19),
            (0x100, 0x200, 8, MASK, ROOM, 1, 9, 0, 0x11, 0x22, 23),
            (0x30, 0x30, 0, 0, ROOM, 2, 0x55, 0, 0x123, 0x456, 29),
            (0, 0, 70, 0, ROOM, 0, 0x99, 0x11, 0x700, 0x800, 31),
            (0x14, 0x14, 0, 2, ROOM, 1, MASK, MASK, 1, 2, 37)]


def random_case(rng):
    """A rectangle, a room, a check answer, a seed cell, the two record words
    and the seed. The answer 1 keeps the room non-null, since the walk would
    enter the offline block. The two bounds stay at or under 0x40, so a random
    case walks at most a 32x32 grid; the wrapped bounds and the wide grids are
    the fixed cases' job."""
    while True:
        rect_b = rng.choice((0, 1, 2, 8, 0x10, 0x100, MASK - 4,
                             rng.randrange(0x1000)))
        rect_d = rng.choice((0, 1, 4, 0x20, 0x200, MASK - 8,
                             rng.randrange(0x1000)))
        rect_a = rng.choice((0, 1, 2, 3, 4, 6, 0x10, 0x40, MASK, MASK - 1,
                             rng.randrange(0x10)))
        rect_c = rng.choice((0, 1, 2, 3, 0x10, MASK, rng.randrange(0x10)))
        if ((rect_a + rect_b + 1) & MASK) <= 0x40 \
                and ((rect_c + rect_d + 1) & MASK) <= 0x40:
            break
    room = rng.choice((ROOM, ROOM + 0x10, 0, ROOM - 0x10))
    answer = rng.choice((0, 1, 1, 2, 3, rng.randrange(4)))
    if answer == 1:
        room = rng.choice((ROOM, ROOM + 0x10, ROOM - 0x10))
    lo = rng.getrandbits(32)
    hi = rng.getrandbits(32)
    row_d0 = rng.randrange(0x1000)
    row_d4 = rng.randrange(0x1000)
    return (rect_b, rect_d, rect_a, rect_c, room, answer, lo, hi,
            row_d0, row_d4, rng.getrandbits(24))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE") or os.environ.get("D2D_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {max(options.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} {NAME} "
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
