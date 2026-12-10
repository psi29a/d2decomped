# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00513bc0 on game.exe 1.14d, against a model from its disassembly.

Run: cd tools/emu && .venv/bin/python sound_3d_flag_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00513bc0

The reading (Disasm 0x513bc0 0x513c47 and DumpBytes 0x513bc0 0x513c47 0x10,
both 2026-12-08; build/gaps/functions.tsv on that date gives size 135, 1 caller
and 0 callees):

    00513bc0  PUSH EBP                        ; 55
    00513bc1  MOV EBP,ESP                     ; 8b ec
    00513bc3  PUSH ECX                        ; 51        the mode at [ebp-0x4]
    00513bc4  MOV EAX,[0x008816d8]            ; a1 ..   the object
    00513bc9  TEST EAX,EAX                    ; 85 c0
    00513bcb  JZ 0x00513bf4                   ; 74 27    no object: 0
    00513bcd  CMP ECX,0x1                     ; 83 f9 01
    00513bd0  PUSH 0x4                        ; 6a 04    the last argument word
    00513bd2  JNZ 0x00513bfa                  ; 75 26
    00513bd4  FLDZ                            ; d9 ee    the mode 1 arm
    00513bd6  LEA EDX,[EBP + -0x4]            ; 8d 55 fc
    00513bd9  PUSH EDX                        ; 52
    00513bda  FSTP float ptr [EBP + -0x4]     ; d9 5d fc the value: +0.0
    00513bdd  PUSH 0x0                        ; 6a 00
    00513bdf  PUSH 0x0                        ; 6a 00
    00513be1  PUSH 0x2                        ; 6a 02
    00513be3  PUSH 0x6de480                   ; 68 ..
    00513be8  MOV ECX,[EAX]                   ; 8b 08    the vtable
    00513bea  PUSH EAX                        ; 50
    00513beb  MOV EAX,[ECX + 0x10]            ; 8b 41 10
    00513bee  CALL EAX                        ; ff d0
    00513bf0  TEST EAX,EAX                    ; 85 c0
    00513bf2  JGE 0x00513c34                  ; 7d 40
    00513bf4  XOR EAX,EAX                     ; 33 c0
    00513bf6  MOV ESP,EBP                     ; 8b e5
    00513bf8  POP EBP                         ; 5d
    00513bf9  RET                             ; c3
    00513bfa  LEA EDX,[EBP + -0x4]            ; 8d 55 fc the other arm
    00513bfd  PUSH EDX                        ; 52
    00513bfe  PUSH 0x0                        ; 6a 00
    00513c00  PUSH 0x0                        ; 6a 00
    00513c02  PUSH 0x2                        ; 6a 02
    00513c04  MOV dword ptr [EBP + -0x4],0xffffd8f0 ; c7 45 fc ..
    00513c0b  MOV ECX,[EAX]                   ; 8b 08
    00513c0d  PUSH 0x6de460                   ; 68 ..
    00513c12  PUSH EAX                        ; 50
    00513c13  MOV EAX,[ECX + 0x10]            ; 8b 41 10
    00513c16  CALL EAX                        ; ff d0
    00513c18  TEST EAX,EAX                    ; 85 c0
    00513c1a  JL 0x00513bf4                   ; 7c d8
    00513c1c  MOV EAX,[0x008816d8]            ; a1 ..   the object again
    00513c21  PUSH 0x4                        ; 6a 04
    00513c23  LEA EDX,[EBP + -0x4]            ; 8d 55 fc
    00513c26  PUSH EDX                        ; 52
    00513c27  PUSH 0x0                        ; 6a 00
    00513c29  PUSH 0x0                        ; 6a 00
    00513c2b  PUSH 0x3                        ; 6a 03
    00513c2d  PUSH 0x6de460                   ; 68 ..
    00513c32  JMP 0x00513be8                  ; eb b4
    00513c34  MOV dword ptr [0x00881778],0x1  ; c7 05 .. 01 00 00 00
    00513c3e  MOV EAX,0x1                     ; b8 01 00 00 00
    00513c43  MOV ESP,EBP                     ; 8b e5
    00513c45  POP EBP                         ; 5d
    00513c46  RET                             ; c3

No stack argument: the mode comes in `ECX` and the plain `RET` of 0x513bf9 and
0x513c46 leaves the entry ESP + 4, so the frame is `PUSH EBP` / `MOV EBP,ESP` /
`PUSH ECX` and the epilogue is `MOV ESP,EBP` / `POP EBP` / `RET`. The slot
`[ebp - 0x4]` is the word the `PUSH ECX` of 0x513bc3 left and both arms write
their value over it before the first call.

With the object of `DAT_008816d8` set, the mode 1 arm stores the float +0.0 in
that slot (`FLDZ` / `FSTP`) and pushes `0x6de480`, 2, 0, 0, its address and the
object; the other arm stores the word `0xffffd8f0` there (`MOV dword ptr
[ebp - 0x4],0xffffd8f0` at 0x513c04, which read as an IEEE-754 single is a NaN:
sign bit 1, exponent 0xff, mantissa 0x7fd8f0) and pushes `0x6de460`, 2, 0,
0, its address and the object. The `PUSH 0x4` of 0x513bd0 runs on both arms
before the `JNZ` and is the last word of the argument list. Each call goes
through `[vtable + 0x10]` of the object (`MOV ECX,[EAX]` / `MOV EAX,[ECX +
0x10]` / `CALL EAX`) with the object as its first word; no `ADD ESP` follows
the calls, so the seven pushed words are the callee's arguments and the callee
cleans them, which is what the oracle's stub does. When the first call of the
other arm is not negative, 0x513c1c reads `DAT_008816d8` again and the same
slot is pushed a second time with the record `0x6de460` and the kind 3. A
result that is negative (`TEST EAX,EAX` then `JGE` at 0x513bf2 or `JL` at
0x513c1a, signed words) ends the call at 0x513bf4 with `EAX` = 0 and the flag
untouched; otherwise 0x513c34 stores 1 at `DAT_00881778` and returns 1.

`DAT_00881778` is what `FUN_00513ba0` returns (0x513ba0 `MOV EAX,[0x00881778]`
/ `RET`, the "3D on" test `sample_set_pan` reads, names.tsv) and `FUN_00513c50`
writes too (`XrefsTo 0x881778`, 2026-12-08). The caller is `FUN_005140d0`
(`XrefsTo 0x513bc0`, 2026-12-08: the two `CALL`s at 0x5143d4 and 0x5144e5,
which has no names.tsv row); it passes `ESI` then `EBX` as the mode and stores
that mode into `DAT_00881774`, the word `sound_3d_mode` returns, when the call
gives a nonzero result.

The observables of one case: the calls the stub saw in order (its index, the
seven words, the dword the value pointer holds, the ESP over the return word
and the return word itself, then `ECX`, `EDX` and `EBP` at the call), the
words the code leaves in its frame and the order it writes them in, the `0x10`
bytes at `0x881770` with the flag dword, the `0x20` bytes at `0x8816c0` with
the object pointer, the two object blocks, the vtable block, the return value,
the flag, the object the global ends on, `EBX`, `ESI`, `EDI`, `EBP`, the ESP
the `RET` leaves, a band under the frame, a band above it and a heap block,
then `EIP == emu.RET_MAGIC`. The fixed cases put the object pointer and the
mode test on both sides of their bound, both arms and the sign test of each
call on both sides of 0 (`0`, `-1`, `1`, `0x7fffffff`, `0x80000000`), with the
carried registers at their edges and at 0; the generated cases plant an object
seven runs in eight and give a non-negative answer three runs in four, so the
success and the failure path of both arms run. `--mutation-check` plants one
defect at a time in the model: the object and the mode test
(`object_null_runs_the_calls`, `mode_test_inverted`, `mode_test_against_zero`,
`mode_test_off_by_one`), the arguments (`key_is_the_other_record`,
`second_call_key_is_the_other`, `second_call_kind_is_two`,
`second_call_kind_off_by_one`, `value_is_zero_on_both_arms`,
`value_store_dropped`, `value_pointer_off_by_four`, `fourth_arg_is_not_zero`,
`last_arg_is_not_four`, `push_four_not_in_frame`, `call_ecx_is_not_the_table`),
the calls and their tests (`second_call_dropped`, `first_result_test_dropped`,
`second_result_test_dropped`, `result_test_inverted`, `result_test_is_strict`,
`second_call_keeps_the_object`, `callee_pops_none`), the flag and the return
value (`flag_store_dropped`, `flag_value_is_zero`, `flag_is_the_mode`,
`ret_on_success_is_zero`, `ret_on_failure_is_one`), the frame
(`saved_ebp_not_stored`, `pushed_ecx_not_stored`,
`callee_return_word_not_stored`), the registers (`eax_is_zero`,
`ecx_not_kept`, `edx_not_kept`, `ebx_not_kept`, `esi_not_kept`,
`edi_not_kept`, `ebp_not_restored`, `esp_off_by_four`) and the blocks that
keep their pattern (`below_written`, `above_written`, `heap_written`,
`objects_written`, `table_written`, `globals_written`, `flags_written`).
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
FUNC = 0x513BC0
NAME = "sound_3d_flag_set"
STOCK = bytes.fromhex(
    "558bec51a1d816880085c0742783f9016a047526d9ee8d55fc52d95dfc6a006a"
    "006a026880e46d008b08508b4110ffd085c07d4033c08be55dc38d55fc526a00"
    "6a006a02c745fcf0d8ffff8b086860e46d00508b4110ffd085c07cd8a1d81688"
    "006a048d55fc526a006a006a036860e46d00ebb4c7057817880001000000b801"
    "0000008be55dc3")
OBJECT_AT, FLAG_AT = 0x8816D8, 0x881778    # the object, the flag it sets
GLOBALS_AT, GLOBALS_BYTES = 0x8816C0, 0x20     # a block around the pointer
FLAGS_AT, FLAGS_BYTES = 0x881770, 0x10         # a block around the flag
OBJECT_OFFSET, FLAG_OFFSET = 0x18, 0x08
KEY_ONE, KEY_OTHER = 0x6DE480, 0x6DE460    # the two records the code pushes
KIND_FIRST, KIND_SECOND, LAST_WORD = 2, 3, 4
LOCAL_WORD = 0xFFFFD8F0                # the word the other arm stores
VTABLE_SLOT, METHOD_STACK = 0x10, 7         # the slot it calls, its argument count
RET_SHARED, RET_FIRST = 0x513BF0, 0x513C18  # what the CALL leaves on the stack
MODE_ONE = 1
MASK = 0xFFFFFFFF
CALL_LIMIT = 200000
OBJECT_BYTES, TABLE_BYTES, HEAP_BYTES = 0x20, 0x40, 0x40
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.call starts
ENTRY_ESP = SP_INIT - 4         # emu.call pushes RET_MAGIC and no argument
FRAME_EBP = ENTRY_ESP - 4       # the PUSH EBP of 0x513bc0
ESP_AFTER_RET = ENTRY_ESP + 4   # the plain RET over the return word
FRAME_LOW = FRAME_EBP - 0x24    # the deepest slot, the callee's return word
FRAME = 0x2C                    # through the saved EBP and the return word
CALL_ESP = FRAME_LOW            # the stub runs with the return word at ESP
BELOW, ABOVE = 0x20, 0x20
BELOW_LOW = FRAME_LOW - BELOW
ABOVE_LOW = ENTRY_ESP + 4
# the words of the frame, from FRAME_LOW
OFF_RETURN, OFF_OBJECT, OFF_KEY, OFF_KIND = 0x00, 0x04, 0x08, 0x0C
OFF_FOURTH, OFF_FIFTH, OFF_POINTER = 0x10, 0x14, 0x18
OFF_LAST, OFF_LOCAL = 0x1C, 0x20
OFF_SAVED_EBP, OFF_RETWORD = 0x24, 0x28
# the words the stub reads at one call, in its own order
CALL_FIELDS = ("index", "object", "record", "kind", "fourth", "fifth",
               "pointer", "last", "value", "esp", "return_word", "ecx", "edx",
               "ebp")
FIELDS = ("mode", "answers", "object", "ebx_in", "esi_in", "edi_in", "ebp_in",
          "edx_in", "seed")


def signed(value):
    """A 32-bit word as the signed value the TEST and the JGE/JL read."""
    return value - 0x100000000 if value & 0x80000000 else value


def dword(value):
    return struct.pack("<I", value & MASK)


def dword_at(data, offset):
    return struct.unpack("<I", data[offset:offset + 4])[0]


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def fields(case):
    """One case by name; the order of the tuple is written here once."""
    return dict(zip(FIELDS, case, strict=True))


def fixed_cases():
    """(mode, the two answers, the object planted, the four carried registers
    and EDX) per row: the mode 1 arm with each side of the sign test, the other
    arm with each of its two calls failing, the mode at the edges of the
    `CMP ECX,0x1`, and no object on both arms."""
    rows = (
        (MODE_ONE, (0x00000000, 0xFFFFFFFF), True, 0x11111111,
         0x22222222, 0x33333333, 0x44444444, 0x55555555),   # the mode 1 arm,
                                       # the call gives 0
        (MODE_ONE, (0xFFFFFFFF, 0x00000000), True, 0x0A0A0A0A, 0x0B0B0B0B,
         0x0C0C0C0C, 0x0D0D0D0D, 0x0E0E0E0E),   # the mode 1 arm, the call
                                       # gives -1
        (MODE_ONE, (0x00000001, 0x7FFFFFFF), True, 0x01010101, 0x02020202,
         0x03030303, 0x04040404, 0x05050505),   # the mode 1 arm, a positive
                                       # result
        (MODE_ONE, (0x7FFFFFFF, 0x80000000), True, 0x66666666, 0x77777777,
         0x88888888, 0x99999999, 0xAAAAAAAA),   # the largest positive result
        (MODE_ONE, (0x80000000, 0x00000001), True, 0xBBBBBBBB, 0xCCCCCCCC,
         0xDDDDDDDD, 0xEEEEEEEE, 0x12121212),  # the most negative result: the
                                       # JGE at 0x513bf2 fails
        (0, (0x00000000, 0x00000000), True, 0x13131313, 0x14141414,
         0x15151515, 0x16161616, 0x17171717),      # the other arm, both 0
        (0, (0xFFFFFFFF, 0x00000000), True, 0x18181818, 0x19191919,
         0x1A1A1A1A, 0x1B1B1B1B, 0x1C1C1C1C),      # its first call fails
        (0, (0x00000000, 0xFFFFFFFF), True, 0x1D1D1D1D, 0x1E1E1E1E,
         0x1F1F1F1F, 0x20202020, 0x21212121),      # its second call fails
        (0, (0x80000000, 0x7FFFFFFF), True, 0x22222222, 0x23232323,
         0x24242424, 0x25252525, 0x26262626),      # the first fails, signed
        (0, (0x00000000, 0x80000000), True, 0x27272727, 0x28282828,
         0x29292929, 0x2A2A2A2A, 0x2B2B2B2B),      # the second fails, signed
        (2, (0x00000000, 0x00000001), True, 0x2C2C2C2C, 0x2D2D2D2D,
         0x2E2E2E2E, 0x2F2F2F2F, 0x30303030),      # the other arm, mode 2
        (0xFFFFFFFF, (0x00000001, 0x00000001), True, 0x31313131,
         0x32323232, 0x33333333, 0x34343434, 0x35353535),     # the other arm,
                                       # the mode -1
        (0x80000000, (0x00000001, 0x00000000), True, 0x36363636, 0x37373737,
         0x38383838, 0x39393939, 0x3A3A3A3A),      # the other arm, the mode's
                                       # top bit set
        (0x7FFFFFFF, (0xFFFFFFFF, 0x00000000), True, 0x3B3B3B3B, 0x3C3C3C3C,
         0x3D3D3D3D, 0x3E3E3E3E, 0x3F3F3F3F),      # the other arm fails at once
        (MODE_ONE, (0x00000000, 0x00000000), False, 0x40404040, 0x41414141,
         0x42424242, 0x43434343, 0x44444444),      # no object, the mode 1 arm
        (0, (0x00000000, 0x00000000), False, 0x45454545, 0x46464646,
         0x47474747, 0x48484848, 0x49494949),      # no object, the other arm
        (MODE_ONE, (0x00000000, 0x00000000), True, 0x00000000, 0x00000000,
         0x00000000, 0x00000000, 0x00000000),      # the carried registers each 0
        (0, (0x00000000, 0x00000000), True, 0x80000000, 0x7FFFFFFF,
         0xFFFFFFFF, 0x00000001, 0x80000000),      # the carried registers at
                                       # their edges
    )
    return [(mode, answers, object_live, ebx_in, esi_in, edi_in, ebp_in, edx_in,
             index)
            for index, (mode, answers, object_live, ebx_in, esi_in, edi_in,
                        ebp_in, edx_in) in enumerate(rows)]


EDGE_ANSWERS = (0x00000000, 0x00000001, 0xFFFFFFFF, 0x80000000, 0x7FFFFFFF)


def random_case(rng):
    """One generated case: an object is planted seven runs in eight, the mode
    is 1 or one of the values the `CMP ECX,0x1` sends to the other arm, an
    answer is non-negative three runs in four so the success path stays the
    common one, and the carried registers are random words."""
    mode = (MODE_ONE if rng.random() < 0.5 else
            rng.choice((0, 2, 3, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)))
    answers = tuple(0x7FFFFFFF & rng.randrange(0x100000000)
                    if rng.random() < 0.75 else rng.choice(EDGE_ANSWERS)
                    for _ in range(2))
    return (mode, answers, rng.random() < 0.875,
            rng.randrange(0x100000000), rng.randrange(0x100000000),
            rng.randrange(0x100000000), rng.randrange(0x100000000),
            rng.randrange(0x100000000), rng.randrange(0x10000))


def call_record(index, obj, record, kind, value, table, shift, site,
                mutation=None):
    """What the stub reads at one call: its index, the seven words, the dword
    the value pointer holds, the ESP over the return word and the return word
    itself, then ECX, EDX and EBP."""
    pointer = FRAME_EBP - 0x4
    if mutation == "value_pointer_off_by_four":
        pointer = FRAME_EBP - 0x8
    return (index, obj, record, kind,
            1 if mutation == "fourth_arg_is_not_zero" else 0, 0, pointer,
            LAST_WORD - 1 if mutation == "last_arg_is_not_four" else LAST_WORD,
            value, CALL_ESP + shift - ENTRY_ESP, site,
            0 if mutation == "call_ecx_is_not_the_table" else table,
            pointer, FRAME_EBP)


def good(result, second=False, mutation=None):
    """TEST EAX,EAX then JGE (0x513bf2) or JL (0x513c1a): the call counts as
    good when its word is not negative."""
    if mutation == "result_test_inverted":
        return signed(result) < 0
    if mutation == "result_test_is_strict":
        return signed(result) > 0
    if not second and mutation == "first_result_test_dropped":
        return True
    if second and mutation == "second_result_test_dropped":
        return True
    return signed(result) >= 0


def model(case, places, mutation=None):
    """The disassembly transcribed: the calls it makes, the words it writes in
    its frame in the order it writes them, the flag and the registers the RET
    leaves."""
    object_a, object_b, table = places[:3]
    mode = case["mode"]
    planted = object_a if case["object"] else 0
    answers = case["answers"]
    frame = [(OFF_RETWORD, emu.RET_MAGIC), (OFF_SAVED_EBP, case["ebp_in"]),
             (OFF_LOCAL, mode)]
    calls = []
    outcome = {"ebx": case["ebx_in"], "esi": case["esi_in"],
               "edi": case["edi_in"], "ebp": case["ebp_in"],
               "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four"
               else ESP_AFTER_RET}

    def finish(store, flag, eax):
        """The whole expectation of one case: the calls, the frame, the flag
        and the registers, with the object the global ends on."""
        return {"calls": tuple(calls), "frame": frame, "store": store,
                "flag": flag, "objects": object_b if calls else planted,
                "eax": eax, "ecx": run_ecx(), "edx": run_edx(), **outcome}

    def run_ecx():
        # the MOV ECX,[EAX] of 0x513be8 / 0x513c0b leaves the vtable; the path
        # that returns at 0x513bf9 does not touch ECX, so it keeps the mode
        if not planted and mutation != "object_null_runs_the_calls":
            return mode
        return 0 if mutation == "ecx_not_kept" else table

    def run_edx():
        # the LEA EDX,[EBP-0x4] of 0x513bd6 / 0x513bfa / 0x513c23, or the EDX
        # the case brought when no arm ran
        if not planted and mutation != "object_null_runs_the_calls":
            return case["edx_in"]
        return 0 if mutation == "edx_not_kept" else FRAME_EBP - 0x4

    def flag_word():
        """0x513c34 stores 1 at DAT_00881778."""
        if mutation == "flag_value_is_zero":
            return 0
        if mutation == "flag_is_the_mode":
            return mode
        return 1

    def push(index, obj, record, kind, site):
        """The seven words of one call, in the order the code pushes them."""
        shift = -4 * METHOD_STACK if index and mutation == "callee_pops_none" \
            else 0
        frame.extend(((OFF_POINTER + shift, FRAME_EBP - 0x4),
                      (OFF_FIFTH + shift, 0), (OFF_FOURTH + shift, 0),
                      (OFF_KIND + shift, kind), (OFF_KEY + shift, record),
                      (OFF_OBJECT + shift, obj), (OFF_RETURN + shift, site)))
        calls.append(call_record(index, obj, record, kind, value, table, shift,
                                 site, mutation))

    if not planted and mutation != "object_null_runs_the_calls":
        # 0x513bcb JZ 0x513bf4: the CMP and the PUSH 0x4 of 0x513bcd..0x513bd2
        # do not run, no call is made and [ebp - 0x4] keeps the pushed mode
        return finish(False, flag_word(), 0)
    arm_one = mode == MODE_ONE
    if mutation == "mode_test_inverted":
        arm_one = not arm_one
    elif mutation == "mode_test_against_zero":
        arm_one = mode == 0
    elif mutation == "mode_test_off_by_one":
        arm_one = mode == 2
    value = 0 if arm_one else LOCAL_WORD
    if mutation == "value_is_zero_on_both_arms":
        value = 0
    # 0x513bda FSTP float ptr [ebp-0x4] on the mode 1 arm, 0x513c04 MOV dword
    # ptr [ebp-0x4],0xffffd8f0 on the other
    frame.append((OFF_LOCAL, value))
    if mutation == "value_store_dropped":
        frame.pop()
    # 0x513bd0 PUSH 0x4, the last argument word, on both arms
    frame.append((OFF_LAST, LAST_WORD - 1 if mutation == "last_arg_is_not_four"
                  else LAST_WORD))
    if mutation == "push_four_not_in_frame":
        frame.pop()
    record = KEY_ONE if arm_one else KEY_OTHER
    if mutation == "key_is_the_other_record":
        record = KEY_OTHER
    push(0, planted, record, KIND_FIRST,
          RET_SHARED if arm_one else RET_FIRST)
    if not good(answers[0], mutation=mutation):
        return finish(False, flag_word(),
                      1 if mutation == "ret_on_failure_is_one" else 0)
    if arm_one:
        return finish(not mutation == "flag_store_dropped", flag_word(),
                      0 if mutation == "ret_on_success_is_zero" else 1)
    # 0x513c1c: the other arm reads DAT_008816d8 again and calls the same slot
    # with the record 0x6de460 and the kind 3
    second_record = (KEY_ONE if mutation == "second_call_key_is_the_other"
                     else KEY_OTHER)
    second_kind = KIND_SECOND
    if mutation == "second_call_kind_is_two":
        second_kind = KIND_FIRST
    elif mutation == "second_call_kind_off_by_one":
        second_kind = KIND_SECOND + 1
    second_object = (planted if mutation == "second_call_keeps_the_object"
                     else object_b)
    if mutation != "second_call_dropped":
        push(1, second_object, second_record, second_kind, RET_SHARED)
    if len(calls) > 1 and not good(answers[1], second=True, mutation=mutation):
        return finish(False, flag_word(),
                      1 if mutation == "ret_on_failure_is_one" else 0)
    return finish(not mutation == "flag_store_dropped", flag_word(),
                  0 if mutation == "ret_on_success_is_zero" else 1)


def frame_image(case, run, mutation=None):
    """The stack as the call should leave it: the pattern with the words the
    code wrote, in the order it wrote them."""
    data = bytearray(pattern(FRAME, (case["seed"] + 3) & 0x7F))
    for offset, value in run["frame"]:
        if not 0 <= offset < len(data) - 3:
            continue
        if mutation == "saved_ebp_not_stored" and offset == OFF_SAVED_EBP:
            continue
        if (mutation == "pushed_ecx_not_stored" and offset == OFF_LOCAL
                and not case["object"]):
            continue
        if (mutation == "callee_return_word_not_stored"
                and offset == OFF_RETURN):
            continue
        data[offset:offset + 4] = dword(value)
    return bytes(data)


def flags_image(case, run, mutation=None):
    """The 0x10 bytes at 0x881770: the pattern with the flag when the store at
    0x513c34 ran."""
    data = bytearray(pattern(FLAGS_BYTES, (case["seed"] + 5) & 0x7F))
    if run["store"]:
        data[FLAG_OFFSET:FLAG_OFFSET + 4] = dword(run["flag"])
    if mutation == "flags_written":
        data[FLAG_OFFSET + 4] ^= 0x55
    return bytes(data)


def globals_image(case, run, mutation=None):
    """The 0x20 bytes at 0x8816c0 around DAT_008816d8: the pattern with the
    object the global ends on. The stub points the global at the second object
    on its first call, so a run that keeps the first one shows."""
    data = bytearray(pattern(GLOBALS_BYTES, (case["seed"] + 7) & 0x7F))
    data[OBJECT_OFFSET:OBJECT_OFFSET + 4] = dword(run["objects"])
    if mutation == "globals_written":
        data[OBJECT_OFFSET + 4] ^= 0x55
    return bytes(data)


def object_image(table, seed, bump, mutation=None):
    """One object block: the pattern with its vtable pointer."""
    data = bytearray(pattern(OBJECT_BYTES, (seed + bump) & 0x7F))
    data[0:4] = dword(table)
    if mutation == "objects_written":
        data[8] ^= 0x55
    return bytes(data)


def table_image(method, seed, mutation=None):
    """The vtable: the pattern with the stub in its slot +0x10."""
    data = bytearray(pattern(TABLE_BYTES, (seed + 11) & 0x7F))
    data[VTABLE_SLOT:VTABLE_SLOT + 4] = dword(method)
    if mutation == "table_written":
        data[VTABLE_SLOT + 4] ^= 0x55
    return bytes(data)


def heap_image(case, mutation=None):
    """The heap block nothing in the function may write."""
    data = bytearray(pattern(HEAP_BYTES, (case["seed"] + 2) & 0x7F))
    if mutation == "heap_written":
        data[0x08] ^= 0x55
    return bytes(data)


def plan(case, places, mutation=None):
    """Everything one case should leave, from the case's words and the
    disassembly: the calls, the frame, the blocks and the registers."""
    raw = fields(case)
    object_a, object_b, table, method = places
    run = model(raw, places, mutation)
    below = bytearray(pattern(BELOW, (raw["seed"] + 4) & 0x7F))
    if mutation == "below_written":
        below[0x10] ^= 0x55
    above = bytearray(pattern(ABOVE, (raw["seed"] + 6) & 0x7F))
    if mutation == "above_written":
        above[0x08] ^= 0x55
    flags = flags_image(raw, run, mutation)
    globals_block = globals_image(raw, run, mutation)
    return {
        "calls": run["calls"],
        "frame": frame_image(raw, run, mutation),
        "flags": bytes(flags),
        "globals": bytes(globals_block),
        "object_a": object_image(table, raw["seed"], 13, mutation),
        "object_b": object_image(table, raw["seed"], 17, mutation),
        "table": table_image(method, raw["seed"], mutation),
        "heap": bytes(heap_image(raw, mutation)),
        "below": bytes(below),
        "above": bytes(above),
        "flag": dword_at(flags, FLAG_OFFSET),
        "objects": dword_at(globals_block, OBJECT_OFFSET),
        "eax": 0 if mutation == "eax_is_zero" else run["eax"],
        "ecx": run["ecx"],
        "edx": run["edx"],
        "ebx": 0 if mutation == "ebx_not_kept" else run["ebx"],
        "esi": 0 if mutation == "esi_not_kept" else run["esi"],
        "edi": 0 if mutation == "edi_not_kept" else run["edi"],
        "ebp": 0 if mutation == "ebp_not_restored" else run["ebp"],
        "esp": run["esp"],
    }


OBSERVABLES = ("calls", "frame", "flags", "globals", "object_a", "object_b",
               "table", "heap", "below", "above", "flag", "objects", "eax",
               "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp")

MUTATIONS = ("object_null_runs_the_calls", "mode_test_inverted",
             "mode_test_against_zero", "mode_test_off_by_one",
             "key_is_the_other_record", "second_call_key_is_the_other",
             "second_call_kind_is_two", "second_call_kind_off_by_one",
             "value_is_zero_on_both_arms", "value_store_dropped",
             "value_pointer_off_by_four", "fourth_arg_is_not_zero",
             "last_arg_is_not_four", "push_four_not_in_frame",
             "call_ecx_is_not_the_table", "second_call_dropped",
             "first_result_test_dropped", "second_result_test_dropped",
             "result_test_inverted", "result_test_is_strict",
             "second_call_keeps_the_object", "callee_pops_none",
             "flag_store_dropped", "flag_value_is_zero", "flag_is_the_mode",
             "ret_on_success_is_zero", "ret_on_failure_is_one",
             "saved_ebp_not_stored", "pushed_ecx_not_stored",
             "callee_return_word_not_stored", "eax_is_zero", "ecx_not_kept",
             "edx_not_kept", "ebx_not_kept", "esi_not_kept", "edi_not_kept",
             "ebp_not_restored", "esp_off_by_four", "below_written",
             "above_written", "heap_written", "objects_written",
             "table_written", "globals_written", "flags_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("frame", "flags", "globals", "object_a", "object_b", "table",
               "heap", "below", "above"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"{key}[{i}]: got=0x{got[i]:02x} want=0x{want[i]:02x} "
                        f"(length {len(got)}/{len(want)})")
        return f"{key} length got={len(got)} want={len(want)}"
    if key == "calls":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                if left is None or right is None:
                    return f"calls[{i}]: got={left!r} want={right!r}"
                for name, a, b in zip(CALL_FIELDS, left, right, strict=True):
                    if a != b:
                        return f"calls[{i}].{name}: got={a!r} want={b!r}"
        return f"calls count got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the object's vtable slot hooked; each case plants the
    object, the two global blocks and the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes "
                             "the oracle rebuilds")
        self.method = machine.alloc(METHOD_STACK)
        self.table = machine.alloc(TABLE_BYTES)
        self.object_a = machine.alloc(OBJECT_BYTES)
        self.object_b = machine.alloc(OBJECT_BYTES)
        self.heap = machine.alloc(HEAP_BYTES)
        self.places = (self.object_a, self.object_b, self.table, self.method)
        machine.w32(self.table + VTABLE_SLOT, self.method)
        for obj in (self.object_a, self.object_b):
            machine.w32(obj, self.table)
        self.calls = ()
        self.answers = ()
        machine.hook(self.method, self.on_method, METHOD_STACK)

    def on_method(self, machine):
        """The slot +0x10 call: record the seven words, the value the pointer
        holds and the registers, answer the case's next value, and point
        DAT_008816d8 at the second object so a run that keeps the first one's
        pointer shows."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)          # the return word of the call
        index = len(self.calls)
        self.calls += ((index, machine.arg(0), machine.arg(1), machine.arg(2),
                        machine.arg(3), machine.arg(4), machine.arg(5),
                        machine.arg(6), machine.r32(machine.arg(5)),
                        esp - ENTRY_ESP, machine.r32(esp),
                        mu.reg_read(UC_X86_REG_ECX),
                        mu.reg_read(UC_X86_REG_EDX),
                        mu.reg_read(UC_X86_REG_EBP)),)
        if index == 0:
            machine.w32(OBJECT_AT, self.object_b)
        return self.answers[min(index, len(self.answers) - 1)]

    def run(self, case):
        """Plant the blocks and the frame, call the function with the mode in
        ECX and the case's registers, and return what it left behind."""
        case = fields(case)
        machine = self.machine
        mu = machine.mu
        seed = case["seed"]
        self.calls = ()
        self.answers = case["answers"]
        machine.mu.mem_write(GLOBALS_AT,
                             pattern(GLOBALS_BYTES, (seed + 7) & 0x7F))
        machine.mu.mem_write(FLAGS_AT, pattern(FLAGS_BYTES, (seed + 5) & 0x7F))
        machine.mu.mem_write(self.object_a,
                             pattern(OBJECT_BYTES, (seed + 13) & 0x7F))
        machine.mu.mem_write(self.object_b,
                             pattern(OBJECT_BYTES, (seed + 17) & 0x7F))
        machine.mu.mem_write(self.table, pattern(TABLE_BYTES, (seed + 11) & 0x7F))
        machine.mu.mem_write(self.heap, pattern(HEAP_BYTES, (seed + 2) & 0x7F))
        machine.w32(self.object_a, self.table)
        machine.w32(self.object_b, self.table)
        machine.w32(self.table + VTABLE_SLOT, self.method)
        machine.w32(OBJECT_AT, self.object_a if case["object"] else 0)
        machine.mu.mem_write(FRAME_LOW, pattern(FRAME, (seed + 3) & 0x7F))
        machine.mu.mem_write(BELOW_LOW, pattern(BELOW, (seed + 4) & 0x7F))
        machine.mu.mem_write(ABOVE_LOW, pattern(ABOVE, (seed + 6) & 0x7F))
        machine.call(FUNC, ecx=case["mode"], edx=case["edx_in"],
                     regs={"ebx": case["ebx_in"], "esi": case["esi_in"],
                           "edi": case["edi_in"], "ebp": case["ebp_in"]},
                     limit=CALL_LIMIT)
        return {
            "calls": self.calls,
            "frame": bytes(machine.read(FRAME_LOW, FRAME)),
            "flags": bytes(machine.read(FLAGS_AT, FLAGS_BYTES)),
            "globals": bytes(machine.read(GLOBALS_AT, GLOBALS_BYTES)),
            "object_a": bytes(machine.read(self.object_a, OBJECT_BYTES)),
            "object_b": bytes(machine.read(self.object_b, OBJECT_BYTES)),
            "table": bytes(machine.read(self.table, TABLE_BYTES)),
            "heap": bytes(machine.read(self.heap, HEAP_BYTES)),
            "below": bytes(machine.read(BELOW_LOW, BELOW)),
            "above": bytes(machine.read(ABOVE_LOW, ABOVE)),
            "flag": machine.r32(FLAG_AT),
            "objects": machine.r32(OBJECT_AT),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = plan(case, rig.places, mutation)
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