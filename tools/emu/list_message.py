# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x507420 list message dispatch of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python list_message.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00507420

`FUN_00507420` (438 bytes, 0x507420..0x5075d5) is the list builder's message
slot. It takes one stack word, the event record: the control at `+0`, the
event word at `+4`, the message at `+8`. The control's kind must be 7 or
`PUSH 0x18f`, `FUN_00408090`, `FUN_00408a60` with `&DAT_006cc837`, the call
site `0x507439` and `FUN_00681e09(-1)` run the internal error path
(runtime-support.md "The internal-error path"). Event 0x102 answers 0. The
message then splits: 0xd runs `focus_control_set(0)` (`FUN_004f91c0`, one
stack word, `RET 0x4`, answers 1) and then the selected row (`+0x68`) runs
its `+0x204` callback with the record when the slot is filled, and the key
scan answers when the slot is empty; 0x28 advances the selection to the next
row (`+0x220`, wrapping to the head `+0x64` at the chain end), recounts the
counter (`+0x54`) from the head to that row, pulls the offset (`+0x4c`) back
to the counter when the offset sits beyond it, else steps the offset up by
one while the gap passes the threshold (`+0x58`), runs `focus_control_set(0)`
and answers 1; 0x26 walks the selection backwards (the predecessor row, the
head selection wrapping to the last row), recounts the counter from the head
to that row and steps the offset the same way; a further message scans the
chain for the
first row whose word `+0x21c` equals the message and whose `+0x204` is
filled, runs that callback with the record and answers what it answers, and a
chain without such a row answers 0. The callback runs with the record on the
stack; ECX carries the selected row on the 0xd path and the incoming ECX on
the scan path, which loads no row into it.

    00507420  PUSH EBP
    00507421  MOV EBP,ESP
    00507423  PUSH ESI
    00507424  PUSH EDI
    00507425  MOV EDI,dword ptr [EBP + 0x8]
    00507428  MOV ESI,dword ptr [EDI]
    0050742a  CMP dword ptr [ESI],0x7
    0050742d  JZ 0x0050744e
    0050742f  PUSH 0x18f
    00507434  CALL 0x00408090
    00507439  PUSH EAX
    0050743a  PUSH 0x6cc837
    0050743f  CALL 0x00408a60
    00507444  ADD ESP,0xc
    00507447  PUSH -0x1
    00507449  CALL 0x00681e09
    0050744e  CMP dword ptr [EDI + 0x4],0x102 ; CMP
    00507455  JZ 0x005075bf
    0050745b  MOV EAX,dword ptr [EDI + 0x8]
    0050745e  SUB EAX,0xd
    00507461  JZ 0x0050757a
    00507467  SUB EAX,0x19
    0050746a  JZ 0x005074e9
    0050746c  SUB EAX,0x2
    0050746f  JNZ 0x00507597
    00507475  MOV EAX,dword ptr [ESI + 0x68] ; MOV
    00507478  MOV ECX,dword ptr [EAX + 0x220] ; MOV
    0050747e  TEST ECX,ECX
    00507480  JNZ 0x00507485
    00507482  MOV ECX,dword ptr [ESI + 0x64] ; MOV
    00507485  MOV EAX,dword ptr [ESI + 0x64] ; MOV
    00507488  CMP EAX,ECX
    0050748a  MOV dword ptr [ESI + 0x68],ECX ; MOV
    0050748d  MOV dword ptr [ESI + 0x54],0x0 ; MOV
    00507494  MOV EDI,0x1
    00507499  JZ 0x005074ad
    0050749b  JMP 0x005074a0
    005074a0  ADD dword ptr [ESI + 0x54],EDI ; ADD
    005074a3  MOV EAX,dword ptr [EAX + 0x220] ; MOV
    005074a9  CMP EAX,ECX
    005074ab  JNZ 0x005074a0
    005074ad  MOV EAX,dword ptr [ESI + 0x54] ; MOV
    005074b0  MOV ECX,dword ptr [ESI + 0x4c] ; MOV
    005074b3  CMP ECX,EAX
    005074b5  JLE 0x005074c9
    005074b7  PUSH 0x0
    005074b9  MOV dword ptr [ESI + 0x4c],EAX ; MOV
    005074bc  CALL 0x004f91c0
    005074c1  MOV EAX,EDI
    005074c3  POP EDI
    005074c4  POP ESI
    005074c5  POP EBP
    005074c6  RET 0x4
    005074c9  SUB EAX,ECX
    005074cb  CMP EAX,dword ptr [ESI + 0x58] ; CMP
    005074ce  JLE 0x005074da
    005074d0  ADD dword ptr [ESI + 0x4c],EDI ; ADD
    005074d3  SUB EAX,EDI
    005074d5  CMP EAX,dword ptr [ESI + 0x58] ; CMP
    005074d8  JG 0x005074d0
    005074da  PUSH 0x0
    005074dc  CALL 0x004f91c0
    005074e1  MOV EAX,EDI
    005074e3  POP EDI
    005074e4  POP ESI
    005074e5  POP EBP
    005074e6  RET 0x4
    005074e9  MOV ECX,dword ptr [ESI + 0x64] ; MOV
    005074ec  MOV EDI,dword ptr [ESI + 0x68] ; MOV
    005074ef  CMP ECX,EDI
    005074f1  MOV EAX,ECX
    005074f3  MOV EDX,dword ptr [EAX + 0x220] ; MOV
    005074f9  JNZ 0x0050750e
    005074fb  TEST EDX,EDX
    005074fd  JZ 0x0050751e
    005074ff  NOP
    00507500  MOV EAX,EDX
    00507502  MOV EDX,dword ptr [EAX + 0x220] ; MOV
    00507508  TEST EDX,EDX
    0050750a  JNZ 0x00507500
    0050750c  JMP 0x0050751e
    0050750e  CMP EDX,EDI
    00507510  JZ 0x0050751e
    00507512  MOV EAX,EDX
    00507514  MOV EDX,dword ptr [EAX + 0x220] ; MOV
    0050751a  CMP EDX,EDI
    0050751c  JNZ 0x00507512
    0050751e  CMP ECX,EAX
    00507520  MOV dword ptr [ESI + 0x68],EAX ; MOV
    00507523  MOV dword ptr [ESI + 0x54],0x0 ; MOV
    0050752a  MOV EDI,0x1
    0050752f  JZ 0x0050753e
    00507531  ADD dword ptr [ESI + 0x54],EDI ; ADD
    00507534  MOV ECX,dword ptr [ECX + 0x220] ; MOV
    0050753a  CMP ECX,EAX
    0050753c  JNZ 0x00507531
    0050753e  MOV EAX,dword ptr [ESI + 0x54] ; MOV
    00507541  MOV ECX,dword ptr [ESI + 0x4c] ; MOV
    00507544  CMP ECX,EAX
    00507546  JLE 0x0050755a
    00507548  PUSH 0x0
    0050754a  MOV dword ptr [ESI + 0x4c],EAX ; MOV
    0050754d  CALL 0x004f91c0
    00507552  MOV EAX,EDI
    00507554  POP EDI
    00507555  POP ESI
    00507556  POP EBP
    00507557  RET 0x4
    0050755a  SUB EAX,ECX
    0050755c  CMP EAX,dword ptr [ESI + 0x58] ; CMP
    0050755f  JLE 0x0050756b
    00507561  ADD dword ptr [ESI + 0x4c],EDI ; ADD
    00507564  SUB EAX,EDI
    00507566  CMP EAX,dword ptr [ESI + 0x58] ; CMP
    00507569  JG 0x00507561
    0050756b  PUSH 0x0
    0050756d  CALL 0x004f91c0
    00507572  MOV EAX,EDI
    00507574  POP EDI
    00507575  POP ESI
    00507576  POP EBP
    00507577  RET 0x4
    0050757a  PUSH 0x0
    0050757c  CALL 0x004f91c0
    00507581  MOV ECX,dword ptr [ESI + 0x68] ; MOV
    00507584  MOV EAX,dword ptr [ECX + 0x204] ; MOV
    0050758a  TEST EAX,EAX
    0050758c  JZ 0x00507597
    0050758e  PUSH EDI
    0050758f  CALL EAX
    00507591  POP EDI
    00507592  POP ESI
    00507593  POP EBP
    00507594  RET 0x4
    00507597  MOV ESI,dword ptr [ESI + 0x64] ; MOV
    0050759a  TEST ESI,ESI
    0050759c  JZ 0x005075bf
    0050759e  MOV EAX,dword ptr [EDI + 0x8]
    005075a1  MOVZX EDX,word ptr [ESI + 0x21c] ; MOVZX
    005075a8  CMP EDX,EAX
    005075aa  JNZ 0x005075b5
    005075ac  CMP dword ptr [ESI + 0x204],0x0 ; CMP
    005075b3  JNZ 0x005075c7
    005075b5  MOV ESI,dword ptr [ESI + 0x220] ; MOV
    005075bb  TEST ESI,ESI
    005075bd  JNZ 0x005075a1
    005075bf  POP EDI
    005075c0  XOR EAX,EAX
    005075c2  POP ESI
    005075c3  POP EBP
    005075c4  RET 0x4
    005075c7  MOV EAX,dword ptr [ESI + 0x204] ; MOV
    005075cd  PUSH EDI
    005075ce  CALL EAX
    005075d0  POP EDI
    005075d1  POP ESI
    005075d2  POP EBP
    005075d3  RET 0x4

The oracle hooks `focus_control_set`, the callback stand-in slot and the
error-path trio; the control, the record, the row chain and the stack windows
come from the case. `XrefsTo 0x507420` on 2026-12-11 lists the one data
reference at `00507656`: the list builder `FUN_005075e0` stores this address
at control `+0x30`, the slot after `list_click` (`+0x24`) and `list_key`
(`+0x2c`). `Disasm 0x507420 0x5075e0` on 2026-12-11: the body ends on the
`RET 0x4` at 0x5075d3, its last byte at 0x5075d5; game-functions.tsv lists
435, the offset of that RET opcode. The focus head came from
`Disasm 0x4f91c0 0x4f9210` on 2026-12-11: one stack word, `RET 0x4`, answers
1, stores the argument in `DAT_007d55c8` and a different control loses focus
first through `FUN_004fdcc0` (names.tsv). The callback slot follows
control_type9_run_callback.py. `--mutation-check` plants one defect at a time
in the model and requires each of them to be caught. Checks game.exe only.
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

FUNC = 0x507420
NAME = "list_message"
FOCUS = 0x4F91C0                       # focus_control_set, one stack word, RET 0x4
FOCUS_ANSWER = 1                       # what the focus hook gives back
ADDRESS_CALL = 0x408090                # FUN_00408090, hands back its call site
REPORT = 0x408A60                      # FUN_00408a60, the diagnostic
FATAL_EXIT = 0x681E09                  # FUN_00681e09, exit(-1): the trap
FILE_NAME = 0x6CC837                   # DAT_006cc837, the empty file name
LINE = 0x18F                           # the line word the kind guard pushes
KIND = 7                               # the control kind the guards read
EVENT_SKIP = 0x102                     # the event word that answers 0
MSG_FOCUS = 0xD                        # run the selected row's callback
MSG_PREV = 0x26                        # the selection steps backwards
MSG_NEXT = 0x28                        # the selection steps forwards
ROW_CB = 0x204                         # the row's callback slot
ROW_KEY = 0x21C                        # the row's key word
ROW_NEXT = 0x220                       # the row's next
SEL_OFF = 0x68                         # the control's selected row
COUNT_OFF = 0x54                       # the control's row counter
OFFSET_OFF = 0x4C                      # the control's scroll offset
THRESH_OFF = 0x58                      # the scroll threshold
HEAD_OFF = 0x64                        # the control's row head
CALLBACK_ANSWER = 0x13579BDF           # what the callback stand-in answers
CALLBACK_SLOT = emu.STUB + 16 * 2000   # a stub slot no import takes
CONTROL = emu.HEAP + 0x410000          # the control
CONTROL_SIZE = 0x70
RECORD = emu.HEAP + 0x411000           # the event record
RECORD_SIZE = 0x10
ROWS = emu.HEAP + 0x420000             # the row chain
ROW_STRIDE = 0x240
ROWS_SIZE = 40 * ROW_STRIDE
GUARD = emu.HEAP + 0x430000            # a region nothing may touch
GUARD_SIZE = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex(
    "55" "8b" "ec" "56" "57" "8b" "7d" "08"
    "8b" "37" "83" "3e" "07" "74" "1f" "68"
    "8f" "01" "00" "00" "e8" "57" "0c" "f0"
    "ff" "50" "68" "37" "c8" "6c" "00" "e8"
    "1c" "16" "f0" "ff" "83" "c4" "0c" "6a"
    "ff" "e8" "bb" "a9" "17" "00" "81" "7f"
    "04" "02" "01" "00" "00" "0f" "84" "64"
    "01" "00" "00" "8b" "47" "08" "83" "e8"
    "0d" "0f" "84" "13" "01" "00" "00" "83"
    "e8" "19" "74" "7d" "83" "e8" "02" "0f"
    "85" "22" "01" "00" "00" "8b" "46" "68"
    "8b" "88" "20" "02" "00" "00" "85" "c9"
    "75" "03" "8b" "4e" "64" "8b" "46" "64"
    "3b" "c1" "89" "4e" "68" "c7" "46" "54"
    "00" "00" "00" "00" "bf" "01" "00" "00"
    "00" "74" "12" "eb" "03" "8d" "49" "00"
    "01" "7e" "54" "8b" "80" "20" "02" "00"
    "00" "3b" "c1" "75" "f3" "8b" "46" "54"
    "8b" "4e" "4c" "3b" "c8" "7e" "12" "6a"
    "00" "89" "46" "4c" "e8" "ff" "1c" "ff"
    "ff" "8b" "c7" "5f" "5e" "5d" "c2" "04"
    "00" "2b" "c1" "3b" "46" "58" "7e" "0a"
    "01" "7e" "4c" "2b" "c7" "3b" "46" "58"
    "7f" "f6" "6a" "00" "e8" "df" "1c" "ff"
    "ff" "8b" "c7" "5f" "5e" "5d" "c2" "04"
    "00" "8b" "4e" "64" "8b" "7e" "68" "3b"
    "cf" "8b" "c1" "8b" "90" "20" "02" "00"
    "00" "75" "13" "85" "d2" "74" "1f" "90"
    "8b" "c2" "8b" "90" "20" "02" "00" "00"
    "85" "d2" "75" "f4" "eb" "10" "3b" "d7"
    "74" "0c" "8b" "c2" "8b" "90" "20" "02"
    "00" "00" "3b" "d7" "75" "f4" "3b" "c8"
    "89" "46" "68" "c7" "46" "54" "00" "00"
    "00" "00" "bf" "01" "00" "00" "00" "74"
    "0d" "01" "7e" "54" "8b" "89" "20" "02"
    "00" "00" "3b" "c8" "75" "f3" "8b" "46"
    "54" "8b" "4e" "4c" "3b" "c8" "7e" "12"
    "6a" "00" "89" "46" "4c" "e8" "6e" "1c"
    "ff" "ff" "8b" "c7" "5f" "5e" "5d" "c2"
    "04" "00" "2b" "c1" "3b" "46" "58" "7e"
    "0a" "01" "7e" "4c" "2b" "c7" "3b" "46"
    "58" "7f" "f6" "6a" "00" "e8" "4e" "1c"
    "ff" "ff" "8b" "c7" "5f" "5e" "5d" "c2"
    "04" "00" "6a" "00" "e8" "3f" "1c" "ff"
    "ff" "8b" "4e" "68" "8b" "81" "04" "02"
    "00" "00" "85" "c0" "74" "09" "57" "ff"
    "d0" "5f" "5e" "5d" "c2" "04" "00" "8b"
    "76" "64" "85" "f6" "74" "21" "8b" "47"
    "08" "0f" "b7" "96" "1c" "02" "00" "00"
    "3b" "d0" "75" "09" "83" "be" "04" "02"
    "00" "00" "00" "75" "12" "8b" "b6" "20"
    "02" "00" "00" "85" "f6" "75" "e2" "5f"
    "33" "c0" "5e" "5d" "c2" "04" "00" "8b"
    "86" "04" "02" "00" "00" "57" "ff" "d0"
    "5f" "5e" "5d" "c2" "04" "00"
)
assert len(STOCK) == 0x5075D6 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 200000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                # the return word and the record word
ESP_AFTER_RET = ENTRY_ESP + 8          # RET 0x4 pops the return word
STACK_WINDOW = 0x40                    # the deepest CALL word reaches 0x1c
ABOVE_WIN = 0x10                       # above the entry: the two words
ADDRESS_RETURN = 0x507439              # the site FUN_00408090 hands back
REPORT_RETURN = 0x507444               # the address the diagnostic CALL left
EXIT_RETURN = 0x50744E                 # the address the fatal CALL left
EXIT_ESP = ENTRY_ESP - 0x14            # the ESP the fatal hook sees
FOCUS_RETURN_D = 0x507581              # the address the 0xd focus CALL left
CB_RETURN_D = 0x507591                 # the address the 0xd CALL EAX left
CB_RETURN_SCAN = 0x5075D0              # the address the scan CALL EAX left
NEXT_RESET_RETURN = 0x5074C1           # after the focus CALL of the offset reset
NEXT_SCROLL_RETURN = 0x5074E1          # after the focus CALL of the scroll step
PREV_RESET_RETURN = 0x507552           # after the focus CALL of the offset reset
PREV_SCROLL_RETURN = 0x507572          # after the focus CALL of the scroll step
# the frame slots and call words, as indices into the window below ENTRY_ESP
SAVED_EBP = 0x3C                       # ENTRY_ESP - 0x4, the PUSH EBP
SAVED_ESI = 0x38                       # ENTRY_ESP - 0x8, the PUSH ESI
SAVED_EDI = 0x34                       # ENTRY_ESP - 0xc, the PUSH EDI
W10 = 0x30                             # ENTRY_ESP - 0x10, the first call word
W14 = 0x2C                             # ENTRY_ESP - 0x14, the CALL word
W18 = 0x28                             # ENTRY_ESP - 0x18
W1C = 0x24                             # ENTRY_ESP - 0x1c
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


def pattern(size, seed):
    """Deterministic non-zero bytes, so a missed write shows up."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def word(value):
    return struct.pack("<H", value & 0xFFFF)


def incoming_of(seed):
    """The registers the entry sees besides the record the stack word names.
    ECX rides along to the scan callback, which loads no row into it."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x99990000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def control_image(case, seed):
    """The control the case seeds: the kind, the offset, a stale counter, the
    threshold, the row head and the selected row."""
    kind, _event, _msg, n, sel, offset, thresh, _keys, _cbs, _seed = case
    image = bytearray(pattern(CONTROL_SIZE, seed))
    head = ROWS if n > 0 else 0
    selected = (ROWS + sel * ROW_STRIDE) if (n > 0 and 0 <= sel < n) else 0
    for off, value in ((0x0, kind), (OFFSET_OFF, offset), (COUNT_OFF, 0x77),
                       (THRESH_OFF, thresh), (HEAD_OFF, head),
                       (SEL_OFF, selected)):
        image[off:off + 4] = dword(value)
    return image


def record_image(case, seed):
    """The event record: the control, the event word, the message."""
    _kind, event, msg = case[0], case[1], case[2]
    image = bytearray(pattern(RECORD_SIZE, seed))
    for off, value in ((0x0, CONTROL), (0x4, event), (0x8, msg)):
        image[off:off + 4] = dword(value)
    return image


def rows_image(case, seed):
    """The row chain: the callback slot, the key word and the next pointer of
    each row; the rest of the region keeps the pattern."""
    _kind, _event, _msg, n, _sel, _offset, _thresh, keys, cbs, _seed = case
    image = bytearray(pattern(ROWS_SIZE, seed))
    for index in range(n):
        base = index * ROW_STRIDE
        cb = CALLBACK_SLOT if cbs[index] else 0
        image[base + ROW_CB:base + ROW_CB + 4] = dword(cb)
        image[base + ROW_KEY:base + ROW_KEY + 2] = word(keys[index])
        nxt = (ROWS + (index + 1) * ROW_STRIDE) if index + 1 < n else 0
        image[base + ROW_NEXT:base + ROW_NEXT + 4] = dword(nxt)
    return image


def model(case, mutation=None):
    """What the entry should leave: the seven registers, the ESP, the calls it
    makes, the control, the record, the rows, the guard and the two windows."""
    kind, event, msg, n, sel, offset, thresh, keys, cbs, seed = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    calls = []
    control = bytearray(control_image(case, seed))
    record_img = bytes(record_image(case, seed))
    rows_img = bytes(rows_image(case, seed))
    guard = bytearray(pattern(GUARD_SIZE, seed))
    below = bytearray(pattern(STACK_WINDOW, seed))
    above = bytearray(pattern(ABOVE_WIN, seed))
    above[0:4] = (dword(0) if mutation == "return_word_written"
                  else dword(emu.RET_MAGIC))
    above[4:8] = dword(RECORD)
    below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])   # the PUSH EBP
    if mutation != "saved_esi_missing":
        below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])   # the PUSH ESI
    if mutation != "saved_edi_missing":
        below[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])   # the PUSH EDI
    if mutation == "guard_written":
        guard[0:4] = b"\x00" * 4

    def finish(calls, registers, below, above, control, guard, ended, esp):
        if ended == "return" and mutation == "esp_is_not_after_ret":
            esp = ENTRY_ESP
        return {"calls": tuple(calls), "ended": ended, "registers": registers,
                "esp": esp, "control": bytes(control), "record": record_img,
                "rows": rows_img, "guard": bytes(guard),
                "below": bytes(below), "above": bytes(above)}

    guarded = KIND if mutation == "kind_guard_skipped" else kind
    if guarded != KIND:
        registers["eax"] = 0                    # the diagnostic answers 0
        registers["esi"] = CONTROL
        registers["edi"] = RECORD
        registers["ebp"] = ENTRY_ESP - 4        # MOV EBP,ESP
        calls = [("address", (ADDRESS_RETURN,)),
                 ("report", (FILE_NAME, ADDRESS_RETURN, LINE)),
                 ("exit", (MASK,))]
        below[W10:W10 + 4] = dword(MASK)          # the PUSH -1 at 0x507447
        below[W14:W14 + 4] = dword(EXIT_RETURN)   # the CALL word at 0x507449
        below[W18:W18 + 4] = dword(FILE_NAME)     # the PUSH at 0x50743a
        below[W1C:W1C + 4] = dword(REPORT_RETURN)  # the CALL word at 0x50743f
        return finish(calls, registers, below, above, control, guard,
                      "exit", EXIT_ESP)

    filtered = 0x100 if mutation == "event_filter_is_0x100" else EVENT_SKIP
    if event == filtered:
        registers["eax"] = 0
        return finish(calls, registers, below, above, control, guard,
                      "return", ESP_AFTER_RET)

    def scan(calls, registers, below, above, control, guard, ecx_at_scan):
        """The key scan: the first row whose key word equals the message and
        whose callback slot is filled. The scan never loads a row into ECX,
        so ECX keeps the value the caller handed it."""
        registers["ecx"] = ecx_at_scan
        if n == 0:
            registers["eax"] = 0
            return finish(calls, registers, below, above, control, guard,
                          "return", ESP_AFTER_RET)
        hit = None
        for index in range(n):
            key = keys[index] & 0xFFFF
            if mutation == "scan_key_is_dword":
                base = index * ROW_STRIDE
                key = struct.unpack("<I", rows_img[base + ROW_KEY:
                                                   base + ROW_KEY + 4])[0]
            if key == msg and (cbs[index]
                               or mutation == "scan_stops_at_first_key"):
                hit = index
                break
        if hit is None:
            registers["eax"] = 0
            registers["edx"] = keys[n - 1] & 0xFFFF   # the last row's key word
            return finish(calls, registers, below, above, control, guard,
                          "return", ESP_AFTER_RET)
        calls.append(("callback", (ROWS + hit * ROW_STRIDE, ecx_at_scan,
                                   RECORD)))
        below[W10:W10 + 4] = dword(RECORD)
        below[W14:W14 + 4] = dword(CB_RETURN_SCAN)
        registers["eax"] = (0 if mutation == "callback_answer_is_zero"
                            else CALLBACK_ANSWER)
        registers["edx"] = keys[hit] & 0xFFFF
        return finish(calls, registers, below, above, control, guard,
                      "return", ESP_AFTER_RET)

    next_msg = 0x27 if mutation == "next_msg_is_0x27" else MSG_NEXT
    prev_msg = 0x25 if mutation == "prev_msg_is_0x25" else MSG_PREV
    arm = "scan"
    if msg == MSG_FOCUS:
        arm = "focus"
    elif msg == prev_msg:
        arm = "prev"
    elif msg == next_msg:
        arm = "next"

    if arm == "focus":
        if mutation != "focus_call_missing":
            calls.append(("focus_set", (1 if mutation == "focus_arg_is_one"
                                        else 0,)))
            below[W10:W10 + 4] = dword(0)
            below[W14:W14 + 4] = dword(FOCUS_RETURN_D)
        selected = ROWS + sel * ROW_STRIDE
        if cbs[sel]:
            if mutation == "callback_missing":
                registers["eax"] = 0
                return finish(calls, registers, below, above, control, guard,
                              "return", ESP_AFTER_RET)
            arg_word = (CONTROL if mutation == "callback_arg_is_control"
                        else RECORD)
            calls.append(("callback", (CONTROL, selected, arg_word)))
            below[W10:W10 + 4] = dword(arg_word)
            below[W14:W14 + 4] = dword(CB_RETURN_D)
            registers["eax"] = (0 if mutation == "callback_answer_is_zero"
                                else CALLBACK_ANSWER)
            registers["ecx"] = selected
            return finish(calls, registers, below, above, control, guard,
                          "return", ESP_AFTER_RET)
        # the empty slot falls into the scan with ECX the selected row
        return scan(calls, registers, below, above, control, guard, selected)

    if arm in ("next", "prev"):
        selected = ROWS + sel * ROW_STRIDE
        # both arms recount from the head to the row the selection lands on
        if arm == "next":
            nxt = (ROWS + (sel + 1) * ROW_STRIDE) if sel + 1 < n else 0
            target = nxt if nxt else ROWS
            if mutation == "wrap_to_self":
                target = nxt                  # no wrap to the head
        else:
            if sel:
                target = ROWS + (sel - 1) * ROW_STRIDE
            else:
                target = ROWS if n == 1 else (ROWS + (n - 1) * ROW_STRIDE)
                if mutation == "prev_head_goes_to_head":
                    target = ROWS
        counter = 0
        walker = ROWS
        while walker != target:
            counter += 1
            index = (walker - ROWS) // ROW_STRIDE
            walker = (ROWS + (index + 1) * ROW_STRIDE) if index + 1 < n else 0
            if counter > n + 2:
                raise SystemExit("the model walk left the chain")
        if arm == "prev":
            # EDX keeps the row the selection left, the head selection at 0
            edx_final = selected if sel != 0 else 0
        else:
            edx_final = incoming["edx"]
        if mutation != "selected_slot_missing":
            control[SEL_OFF:SEL_OFF + 4] = dword(target)
        old_offset = offset
        new_offset = offset
        if offset <= counter:
            diff = counter - offset
            bound = (thresh - 1 if mutation == "scroll_threshold_off_by_one"
                     else thresh)
            step = 2 if mutation == "scroll_step_is_two" else 1
            if mutation != "scroll_diff_never":
                while diff > bound:
                    new_offset = (new_offset + step) & MASK
                    diff -= 1
            focus_return = (NEXT_SCROLL_RETURN if arm == "next"
                            else PREV_SCROLL_RETURN)
        else:
            if mutation != "offset_not_reset":
                new_offset = counter
            focus_return = (NEXT_RESET_RETURN if arm == "next"
                            else PREV_RESET_RETURN)
        calls.append(("focus_set", (0,)))
        below[W10:W10 + 4] = dword(0)
        below[W14:W14 + 4] = dword(focus_return)
        if mutation != "counter_slot_missing":
            control[COUNT_OFF:COUNT_OFF + 4] = dword(counter)
        if mutation != "offset_slot_missing":
            control[OFFSET_OFF:OFFSET_OFF + 4] = dword(new_offset)
        registers["eax"] = 0 if mutation == "answer_is_zero" else 1
        registers["ecx"] = 0 if mutation == "final_ecx_is_zero" else old_offset
        if arm == "prev":
            registers["edx"] = 0 if mutation == "final_edx_is_zero" else edx_final
        return finish(calls, registers, below, above, control, guard,
                      "return", ESP_AFTER_RET)

    return scan(calls, registers, below, above, control, guard,
                incoming["ecx"])


MUTATIONS = ("kind_guard_skipped", "event_filter_is_0x100",
             "next_msg_is_0x27", "prev_msg_is_0x25",
             "selected_slot_missing", "counter_slot_missing",
             "offset_not_reset", "scroll_diff_never", "scroll_step_is_two",
             "scroll_threshold_off_by_one", "callback_answer_is_zero",
             "callback_missing", "callback_arg_is_control",
             "scan_key_is_dword", "scan_stops_at_first_key",
             "answer_is_zero", "final_ecx_is_zero", "final_edx_is_zero",
             "saved_esi_missing", "saved_edi_missing", "return_word_written",
             "guard_written", "esp_is_not_after_ret", "focus_call_missing",
             "focus_arg_is_one", "wrap_to_self", "prev_head_goes_to_head")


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
    """One emulator running the entry with the focus hook, the callback slot
    and the error-path trio hooked, and the control, the record, the row
    chain, the guard and the stack windows the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.exit_esp = 0
        machine.hook(FOCUS, self.on_focus, 1)
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)
        if CALLBACK_SLOT in machine.slots:
            raise SystemExit(f"the stub slot 0x{CALLBACK_SLOT:x} is taken")
        machine.slots[CALLBACK_SLOT] = ("callback", self.on_callback)

    def on_focus(self, current):
        """FUN_004f91c0: the focused control, one stack word."""
        self.calls.append(("focus_set", (current.arg(0),)))
        return FOCUS_ANSWER

    def on_callback(self, current):
        """The row stand-in the +0x204 slot points at: the record on the
        stack, ECX as the caller left it, one word the callee cleans."""
        self.calls.append(("callback", (
            current.mu.reg_read(UC_X86_REG_ESI),
            current.mu.reg_read(UC_X86_REG_ECX),
            current.arg(0))))
        return (CALLBACK_ANSWER, 1)

    def on_address(self, current):
        """FUN_00408090: the address its CALL left."""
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
        """(the kind, the event, the message, the row count, the selected
        row, the offset, the threshold, the row keys, the row callbacks, the
        seed): seed the regions and run the entry."""
        _kind, _event, _msg, _n, _sel, _offset, _thresh, _keys, _cbs, seed = case
        incoming = incoming_of(seed)
        machine = self.machine
        mu = machine.mu
        self.calls = []
        self.exit_esp = 0
        mu.mem_write(CONTROL, bytes(control_image(case, seed)))
        mu.mem_write(RECORD, bytes(record_image(case, seed)))
        mu.mem_write(ROWS, bytes(rows_image(case, seed)))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(ABOVE_WIN, seed))
        ended = "return"
        try:
            machine.call(FUNC, RECORD, ecx=incoming["ecx"],
                         edx=incoming["edx"],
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
                "control": bytes(mu.mem_read(CONTROL, CONTROL_SIZE)),
                "record": bytes(mu.mem_read(RECORD, RECORD_SIZE)),
                "rows": bytes(mu.mem_read(ROWS, ROWS_SIZE)),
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
                        f"event={case[1]:#x} msg={case[2]:#x} rows={case[3]:#x} "
                        f"sel={case[4]:#x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if want["ended"] == "return":
            eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
            if eip != emu.RET_MAGIC:
                return (f"case {number} FUN_{FUNC:08x} did not return: "
                        f"eip=0x{eip:08x}")
    return None


def fixed_cases():
    """Thirteen shapes: the kind guard, the event filter, the 0xd callback and
    its scan fall-through, the three next shapes (step, wrap with the offset
    reset, no scroll), the three prev shapes (step, wrap to the last row, the
    single row), the scan hit and miss and the null head."""
    return [(5, 0x28, 0x28, 2, 0, 0, 0, (0x31, 0x32), (0, 0), 3),
            (7, EVENT_SKIP, 0x28, 2, 0, 0, 0, (0x31, 0x32), (0, 0), 5),
            (7, 0x21, MSG_FOCUS, 3, 1, 0, 0, (0x31, 0x32, 0x33), (0, 1, 0), 7),
            (7, 0x21, MSG_FOCUS, 3, 0, 0, 0, (MSG_FOCUS, MSG_FOCUS, 0x33),
             (0, 1, 0), 11),
            (7, 0x21, MSG_NEXT, 4, 2, 0, 0, (0x31,) * 4, (0, 0, 0, 0), 13),
            (7, 0x21, MSG_NEXT, 2, 1, 3, 0, (0x31, 0x32), (0, 0), 17),
            (7, 0x21, MSG_NEXT, 3, 0, 1, 0, (0x31, 0x32, 0x33), (0, 0, 0), 19),
            (7, 0x21, MSG_PREV, 4, 2, 0, 1, (0x31, 0x32, 0x33, 0x34),
             (0, 0, 0, 0), 23),
            (7, 0x21, MSG_PREV, 3, 0, 0, 0, (0x31, 0x32, 0x33), (0, 0, 0), 29),
            (7, 0x21, MSG_PREV, 1, 0, 0, 0, (0x31,), (0,), 31),
            (7, 0x21, 0x31, 3, 0, 0, 0, (0x31, 0x41, 0x31), (0, 0, 1), 37),
            (7, 0x21, 0x41, 3, 0, 0, 0, (0x31, 0x32, 0x33), (0, 1, 0), 41),
            (7, 0x21, 0x51, 0, -1, 0, 0, (), (), 43)]


def random_case(rng):
    """A list shape: the kind, the event word, the message, the chain length
    up to 40 rows, the selected row, the offset and the threshold. The focus
    and the navigation messages need a row to select; the scan messages take
    a null head."""
    kind = rng.choice((KIND, KIND, 5, 9, rng.randrange(0x100)))
    event = rng.choice((0x21, 0x28, 0x31, EVENT_SKIP, rng.randrange(0x200)))
    msg = rng.choice((MSG_FOCUS, MSG_PREV, MSG_NEXT, 0x21, 0x31,
                      rng.randrange(0x100)))
    walking = msg in (MSG_FOCUS, MSG_PREV, MSG_NEXT)
    chain_len = (rng.choice((1, 2, 3, 5, 8, 20, rng.randrange(1, 41)))
                 if walking else
                 rng.choice((0, 1, 2, 3, 5, 8, 20, rng.randrange(41))))
    sel = rng.randrange(chain_len) if chain_len else -1
    offset = rng.choice((0, 1, 2, 3, 8, rng.randrange(0x20)))
    thresh = rng.choice((0, 1, 2, 4, rng.randrange(0x10)))
    keys = tuple(rng.choice((msg, msg, 0x21, MSG_FOCUS, MSG_PREV, MSG_NEXT,
                             0x31, rng.randrange(0x10000)))
                 for _ in range(chain_len))
    cbs = tuple(rng.randrange(2) for _ in range(chain_len))
    return (kind, event, msg, chain_len, sel, offset, thresh, keys, cbs,
            rng.getrandbits(24))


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