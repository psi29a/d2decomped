# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00513ed0 on game.exe 1.14d, against a model from its disassembly.

Run: cd tools/emu && .venv/bin/python ds_error_tag.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00513ed0

The reading (Disasm 0x513ed0 0x513fbe, DumpBytes 0x513fc0 0x514034 4,
DumpBytes 0x513ed0 0x513fbe 8 and DumpBytes 0x6de4e8 0x6de640 16, all
2026-12-08; build/gaps/functions.tsv on that date gives size 238, 1 caller
and 0 callees):

    00513ed0  CMP ECX,0x8878000a             ; 81 f9 0a 00 78 88
    00513ed6  JG 0x00513f3e                  ; 7f 66
    00513ed8  JZ 0x00513f38                  ; 74 5e
    00513eda  CMP ECX,0x80040110             ; 81 f9 10 01 04 80
    00513ee0  JG 0x00513f18                  ; 7f 36
    00513ee2  JZ 0x00513f12                  ; 74 2e
    00513ee4  CMP ECX,0x80004001             ; 81 f9 01 40 00 80
    00513eea  JZ 0x00513f0c                  ; 74 20
    00513eec  CMP ECX,0x80004002             ; 81 f9 02 40 00 80
    00513ef2  JZ 0x00513f06                  ; 74 12
    00513ef4  CMP ECX,0x80004005             ; 81 f9 05 40 00 80
    00513efa  JNZ 0x00513fb5                 ; 0f 85 b5 00 00 00
    00513f00  MOV EAX,0x6de624               ; b8 24 e6 6d 00
    00513f05  RET                            ; c3
    00513f06  MOV EAX,0x6de610               ; b8 10 e6 6d 00
    00513f0b  RET                            ; c3
    00513f0c  MOV EAX,0x6de5fc               ; b8 fc e5 6d 00
    00513f11  RET                            ; c3
    00513f12  MOV EAX,0x6de5e8               ; b8 e8 e5 6d 00
    00513f17  RET                            ; c3
    00513f18  CMP ECX,0x8007000e             ; 81 f9 0e 00 07 80
    00513f1e  JZ 0x00513f32                  ; 74 12
    00513f20  CMP ECX,0x80070057             ; 81 f9 57 00 07 80
    00513f26  JNZ 0x00513fb5                 ; 0f 85 89 00 00 00
    00513f2c  MOV EAX,0x6de5d4               ; b8 d4 e5 6d 00
    00513f31  RET                            ; c3
    00513f32  MOV EAX,0x6de5c0               ; b8 c0 e5 6d 00
    00513f37  RET                            ; c3
    00513f38  MOV EAX,0x6de5b0               ; b8 b0 e5 6d 00
    00513f3d  RET                            ; c3
    00513f3e  CMP ECX,0x88780082             ; 81 f9 82 00 78 88
    00513f44  JG 0x00513f85                  ; 7f 3f
    00513f46  JZ 0x00513f7f                  ; 74 37
    00513f48  LEA EAX,[ECX + 0x7787ffe2]     ; 8d 81 e2 ff 87 77
    00513f4e  CMP EAX,0x5a                   ; 83 f8 5a
    00513f51  JA 0x00513fb5                  ; 77 62
    00513f53  MOVZX EAX,byte ptr [EAX + 0x513fd8] ; 0f b6 80 d8 3f 51 00
    00513f5a  JMP dword ptr [EAX*0x4 + 0x513fc0] ; ff 24 85 c0 3f 51 00
    00513f61  MOV EAX,0x6de5a0               ; b8 a0 e5 6d 00
    00513f66  RET                            ; c3
    00513f67  MOV EAX,0x6de588               ; b8 88 e5 6d 00
    00513f6c  RET                            ; c3
    00513f6d  MOV EAX,0x6de574               ; b8 74 e5 6d 00
    00513f72  RET                            ; c3
    00513f73  MOV EAX,0x6de564               ; b8 64 e5 6d 00
    00513f78  RET                            ; c3
    00513f79  MOV EAX,0x6de54c               ; b8 4c e5 6d 00
    00513f7e  RET                            ; c3
    00513f7f  MOV EAX,0x6de530               ; b8 30 e5 6d 00
    00513f84  RET                            ; c3
    00513f85  CMP ECX,0x887800aa             ; 81 f9 aa 00 78 88
    00513f8b  JG 0x00513fb1                  ; 7f 24
    00513f8d  JZ 0x00513fab                  ; 74 1c
    00513f8f  CMP ECX,0x88780096             ; 81 f9 96 00 78 88
    00513f95  JZ 0x00513fa5                  ; 74 0e
    00513f97  CMP ECX,0x887800a0             ; 81 f9 a0 00 78 88
    00513f9d  JNZ 0x00513fb5                 ; 75 16
    00513f9f  MOV EAX,0x6de518               ; b8 18 e5 6d 00
    00513fa4  RET                            ; c3
    00513fa5  MOV EAX,0x6de504               ; b8 04 e5 6d 00
    00513faa  RET                            ; c3
    00513fab  MOV EAX,0x6de4f0               ; b8 f0 e4 6d 00
    00513fb0  RET                            ; c3
    00513fb1  TEST ECX,ECX                   ; 85 c9
    00513fb3  JZ 0x00513fb8                  ; 74 03
    00513fb5  XOR EAX,EAX                    ; 33 c0
    00513fb7  RET                            ; c3
    00513fb8  MOV EAX,0x6de4e8               ; b8 e8 e4 6d 00
    00513fbd  RET                            ; c3

No stack argument and no frame: the result code is in `ECX`, the answer goes
out in `EAX` and the plain `RET`s of 0x513f05 .. 0x513fbd leave the entry
ESP + 4. The function is a chain of signed `CMP`s on `ECX` that picks one of
seventeen `MOV EAX,<tag>` blocks or falls to the `XOR EAX,EAX` of 0x513fb5
for a code it does not know. The chain, in the order the code tests them:

* `CMP ECX,0x8878000a`: above it (signed) the 0x513f3e arm, equal it the
  `DSERR_ALLOCATED` of 0x6de5b0, below it the 0x513eda arm.
* 0x513eda: `CMP ECX,0x80040110`: above it the 0x513f18 arm, equal it
  `DSERR_NOAGGREGATION` (0x6de5e8); then `CMP ECX,0x80004001` equal it
  `DSERR_UNSUPPORTED` (0x6de5fc), `CMP ECX,0x80004002` equal it
  `DSERR_NOINTERFACE` (0x6de610), `CMP ECX,0x80004005` equal it
  `DSERR_GENERIC` (0x6de624), anything else 0.
* 0x513f18: `CMP ECX,0x8007000e` equal it `DSERR_OUTOFMEMORY` (0x6de5c0),
  `CMP ECX,0x80070057` equal it `DSERR_INVALIDPARAM` (0x6de5d4), else 0.
* 0x513f3e: `CMP ECX,0x88780082`: above it the 0x513f85 arm, equal it
  `DSERR_ALREADYINITIALIZED` (0x6de530); otherwise
  `LEA EAX,[ECX + 0x7787ffe2]` is `ECX - 0x8878001e` mod 2^32, `CMP EAX,0x5a`
  with `JA` to the 0 for an index above 0x5a (unsigned, so a negative
  difference is out too), else the byte at `[EAX + 0x513fd8]` indexes the
  six-dword table at 0x513fc0 and `JMP dword ptr [EAX*4 + 0x513fc0]` runs
  its target. The byte table (DumpBytes 0x513fd8, indices 0..0x5a) holds 00
  at index 0x00, 01 at 0x14, 02 at 0x28, 03 at 0x46 and 04 at 0x5a, and 05
  in the other 86 bytes; the table (DumpBytes 0x513fc0) holds 0x513f67,
  0x513f6d, 0x513f79, 0x513f61, 0x513f73 and 0x513fb5. So the five codes
  0x8878001e, 0x88780032, 0x88780046, 0x88780064 and 0x88780078 answer
  `DSERR_CONTROLUNAVAIL` (0x6de588), `DSERR_INVALIDCALL` (0x6de574),
  `DSERR_PRIOLEVELNEEDED` (0x6de54c), `DSERR_BADFORMAT` (0x6de5a0) and
  `DSERR_NODRIVER` (0x6de564), and the rest of the span answers 0 through
  entry 5.
* 0x513f85: `CMP ECX,0x887800aa`: above it the 0x513fb1 arm, equal it
  `DSERR_UNINITIALIZED` (0x6de4f0), `CMP ECX,0x88780096` equal it
  `DSERR_BUFFERLOST` (0x6de504), `CMP ECX,0x887800a0` equal it
  `DSERR_OTHERAPPHASPRIO` (0x6de518), else 0.
* 0x513fb1: `TEST ECX,ECX` / `JZ 0x513fb8`: only the code 0 reaches here
  with the zero flag set (0 is signed above 0x887800aa), so `ECX` = 0
  answers `DS_OK` (0x6de4e8) and any other code above 0x887800aa answers 0.

The tags are the NUL-terminated strings the pointers name in the image
(DumpBytes 0x6de4e8 0x6de640, 2026-12-08): `DS_OK`, `DSERR_UNINITIALIZED`,
`DSERR_BUFFERLOST`, `DSERR_OTHERAPPHASPRIO`, `DSERR_ALREADYINITIALIZED`,
`DSERR_PRIOLEVELNEEDED`, `DSERR_NODRIVER`, `DSERR_INVALIDCALL`,
`DSERR_CONTROLUNAVAIL`, `DSERR_BADFORMAT`, `DSERR_ALLOCATED`,
`DSERR_OUTOFMEMORY`, `DSERR_INVALIDPARAM`, `DSERR_NOAGGREGATION`,
`DSERR_UNSUPPORTED`, `DSERR_NOINTERFACE` and `DSERR_GENERIC`, laid out from
0x6de4e8 to 0x6de631 (the NUL after DSERR_GENERIC). The function writes no
memory: it reads its own code
section tables and returns a pointer into that string block.

The caller is `FUN_005140d0` (`XrefsTo 0x513ed0`, 2026-12-08: the five
`CALL`s at 0x51413c, 0x51417b, 0x5141e7, 0x514227 and 0x5142c3, which has
no names.tsv row): each site follows a DirectSound call whose result the
site tests (`TEST EAX,EAX` / `JGE`), moves the negative result into `ECX`
with `MOV ECX,EAX`, calls this function and pushes the tag together with
the format string `DirectSound error: %s returned on DirectSoundCreate`
(0x6de7d8) into `log_printf` (`FUN_00410610`, names.tsv).

The observables of one case: the return value `EAX`, the NUL-terminated tag
string at the returned pointer (none for 0), the registers the `RET` leaves
(`ECX` keeps the code, `EDX`, `EBX`, `ESI`, `EDI` and `EBP` keep what the
case brought), the `ESP` the plain `RET` leaves, the 0x20 bytes under the
return word, the 0x20 bytes above it, a heap block and the 0x74 bytes of
the two code-section tables at 0x513fc0 (read before the call, read again
after), then `EIP == emu.RET_MAGIC`. The fixed cases cover the seventeen
mapped codes, both sides of every `CMP` constant (0x88780009/0b,
0x8878001d/1f, 0x88780031/33, 0x88780045/47, 0x88780063/65, 0x88780077/79,
0x88780081/83, 0x88780095/97, 0x8878009f/a1, 0x887800a9/ab, 0x8004010f/11,
0x8007000d/0f, 0x80070056/58, 0x80004000/03/04/06) plus the code 0 and the
edges 1, 0x7fffffff, 0x80000000 and 0xffffffff, each with four carried
register sets (patterned, all zero, at their edges, and mixed). The random
cases take a mapped code six runs in ten, a fixed edge code otherwise, and
a random word, a random code of the 0x8878000b..0x88780081 LEA span or a
neighbour of a mapped code the rest of the time, so the unknown arms, the
LEA span and the equality arms all run. `--mutation-check` plants one
defect at a time in the model: the arms (`ds_ok_dropped`,
`ds_ok_maps_to_uninitialized`, `first_jg_unsigned`,
`allocated_test_off_by_one`, `allocated_dropped`, `middle_cmp_off_by_one`,
`noaggregation_dropped`, `com_codes_swapped`, `generic_dropped`,
`out_of_memory_swapped`, `invalidparam_dropped`, `already_init_dropped`,
`buffer_lost_swapped`, `other_app_dropped`, `uninitialized_dropped`), the
LEA dispatch (`lea_base_off_by_one`, `lea_bound_rejects_top`,
`byte_table_shifted`, `jump_targets_swapped`), the unknown answer
(`unknown_returns_generic`), the tag text (`tag_text_typo`), the registers
(`ecx_clobbered`, `edx_clobbered`, `ebx_clobbered`, `esi_clobbered`,
`edi_clobbered`, `ebp_clobbered`), the ESP (`ret_word_kept`) and the blocks
that keep their pattern (`below_written`, `above_written`, `heap_written`,
`tables_written`).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x513ED0
NAME = "ds_error_tag"
STOCK = bytes.fromhex(
    "81f90a0078887f66745e81f9100104807f36742e81f901400080742081f90240"
    "0080741281f9054000800f85b5000000b824e66d00c3b810e66d00c3b8fce56d"
    "00c3b8e8e56d00c381f90e000780741281f9570007800f8589000000b8d4e56d"
    "00c3b8c0e56d00c3b8b0e56d00c381f9820078887f3f74378d81e2ff877783f8"
    "5a77620fb680d83f5100ff2485c03f5100b8a0e56d00c3b888e56d00c3b874e5"
    "6d00c3b864e56d00c3b84ce56d00c3b830e56d00c381f9aa0078887f24741c81"
    "f996007888740e81f9a00078887516b818e56d00c3b804e56d00c3b8f0e46d00"
    "c385c9740333c0c3b8e8e46d00c3")
# the two code-section tables the LEA arm reads (DumpBytes 0x513fc0 0x514034)
TABLES_AT, TABLES_LEN = 0x513FC0, 0x74
JUMP = (0x513F67, 0x513F6D, 0x513F79, 0x513F61, 0x513F73, 0x513FB5)
# what each jump-table target block loads into EAX (0x513fb5 XORs it to 0)
BLOCK = {0x513F61: 0x6DE5A0, 0x513F67: 0x6DE588, 0x513F6D: 0x6DE574,
         0x513F73: 0x6DE564, 0x513F79: 0x6DE54C, 0x513FB5: 0}
# the byte table at 0x513fd8: these indices, 05 in the other 86 bytes
SPECIAL = {0x00: 0, 0x14: 1, 0x28: 2, 0x46: 3, 0x5A: 4}
# the tags at the pointers the blocks load (DumpBytes 0x6de4e8 0x6de640)
TAGS = {0x6DE4E8: "DS_OK", 0x6DE4F0: "DSERR_UNINITIALIZED",
        0x6DE504: "DSERR_BUFFERLOST", 0x6DE518: "DSERR_OTHERAPPHASPRIO",
        0x6DE530: "DSERR_ALREADYINITIALIZED",
        0x6DE54C: "DSERR_PRIOLEVELNEEDED", 0x6DE564: "DSERR_NODRIVER",
        0x6DE574: "DSERR_INVALIDCALL", 0x6DE588: "DSERR_CONTROLUNAVAIL",
        0x6DE5A0: "DSERR_BADFORMAT", 0x6DE5B0: "DSERR_ALLOCATED",
        0x6DE5C0: "DSERR_OUTOFMEMORY", 0x6DE5D4: "DSERR_INVALIDPARAM",
        0x6DE5E8: "DSERR_NOAGGREGATION", 0x6DE5FC: "DSERR_UNSUPPORTED",
        0x6DE610: "DSERR_NOINTERFACE", 0x6DE624: "DSERR_GENERIC"}
TAG_DS_OK = 0x6DE4E8
TAG_UNINITIALIZED = 0x6DE4F0
TAG_BUFFERLOST = 0x6DE504
TAG_OTHERAPP = 0x6DE518
TAG_ALREADY_INIT = 0x6DE530
TAG_PRIOLEVEL = 0x6DE54C
TAG_NODRIVER = 0x6DE564
TAG_INVALIDCALL = 0x6DE574
TAG_CONTROLUNAVAIL = 0x6DE588
TAG_BADFORMAT = 0x6DE5A0
TAG_ALLOCATED = 0x6DE5B0
TAG_OUTOFMEMORY = 0x6DE5C0
TAG_INVALIDPARAM = 0x6DE5D4
TAG_NOAGGREGATION = 0x6DE5E8
TAG_UNSUPPORTED = 0x6DE5FC
TAG_NOINTERFACE = 0x6DE610
TAG_GENERIC = 0x6DE624
# the codes the chain tests
DS_OK_CODE = 0
ALLOCATED, CONTROLUNAVAIL = 0x8878000A, 0x8878001E
INVALIDCALL, PRIOLEVEL = 0x88780032, 0x88780046
BADFORMAT, NODRIVER = 0x88780064, 0x88780078
ALREADY_INIT = 0x88780082
BUFFERLOST, OTHERAPP, UNINITIALIZED = 0x88780096, 0x887800A0, 0x887800AA
UNSUPPORTED, NOINTERFACE, GENERIC = 0x80004001, 0x80004002, 0x80004005
NOAGGREGATION = 0x80040110
OUTOFMEMORY, INVALIDPARAM = 0x8007000E, 0x80070057
LEA_ADD = 0x7787FFE2                # the LEA of 0x513f48: -0x8878001e
LEA_LIMIT = 0x5A
MASK = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.call starts
ENTRY_ESP = SP_INIT - 4             # emu.call pushes RET_MAGIC, no argument
ESP_AFTER_RET = SP_INIT             # the plain RET over the return word
BELOW, ABOVE = 0x20, 0x20
BELOW_LOW = ENTRY_ESP - BELOW       # under the return word
ABOVE_LOW = SP_INIT                 # above it
HEAP_BYTES = 0x40
CALL_LIMIT = 100000
FIELDS = ("code", "ebx_in", "esi_in", "edi_in", "ebp_in", "edx_in", "seed")


def signed(value):
    """A 32-bit word as the signed value the CMP and the JG read."""
    return value - 0x100000000 if value & 0x80000000 else value


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def fields(case):
    """One case by name; the order of the tuple is written here once."""
    return dict(zip(FIELDS, case, strict=True))


def model(code, mutation=None):
    """The disassembly transcribed: the tag pointer the code in ECX answers."""
    def zero():
        """The XOR EAX,EAX of 0x513fb5 the unknown codes run."""
        return TAG_GENERIC if mutation == "unknown_returns_generic" else 0

    # 0x513ed0 CMP ECX,0x8878000a / 0x513ed6 JG 0x513f3e
    high = (code > ALLOCATED if mutation == "first_jg_unsigned"
            else signed(code) > signed(ALLOCATED))
    if high:
        # 0x513f3e CMP ECX,0x88780082 / JG 0x513f85 / JZ 0x513f7f
        if signed(code) > signed(ALREADY_INIT):
            # 0x513f85 CMP ECX,0x887800aa / JG 0x513fb1 / JZ 0x513fab
            if signed(code) > signed(UNINITIALIZED):
                # 0x513fb1 TEST ECX,ECX / JZ 0x513fb8: only the code 0 lands
                # here with the zero flag set (0 is signed above the constant)
                if code == DS_OK_CODE:
                    if mutation == "ds_ok_maps_to_uninitialized":
                        return TAG_UNINITIALIZED
                    return 0 if mutation == "ds_ok_dropped" else TAG_DS_OK
                return zero()
            if code == UNINITIALIZED:
                return (0 if mutation == "uninitialized_dropped"
                        else TAG_UNINITIALIZED)
            if code == BUFFERLOST:
                return (TAG_OTHERAPP if mutation == "buffer_lost_swapped"
                        else TAG_BUFFERLOST)
            if code == OTHERAPP:
                return (0 if mutation == "other_app_dropped"
                        else TAG_OTHERAPP)
            return zero()
        if code == ALREADY_INIT:
            return (0 if mutation == "already_init_dropped"
                    else TAG_ALREADY_INIT)
        # 0x513f48 LEA EAX,[ECX + 0x7787ffe2] = ECX - 0x8878001e mod 2^32,
        # 0x513f4e CMP EAX,0x5a / JA, the byte table at 0x513fd8 and the
        # jump table at 0x513fc0
        index = (code + LEA_ADD) & MASK
        if mutation == "lea_base_off_by_one":
            index = (index + 1) & MASK
        limit = (LEA_LIMIT - 1 if mutation == "lea_bound_rejects_top"
                 else LEA_LIMIT)
        if index > limit:
            return zero()
        at = index + 1 if mutation == "byte_table_shifted" else index
        byte = SPECIAL.get(at, 5)
        jump = JUMP
        if mutation == "jump_targets_swapped":
            jump = (JUMP[1], JUMP[0], JUMP[2], JUMP[3], JUMP[4], JUMP[5])
        return BLOCK[jump[byte]]
    # 0x513ed8 JZ 0x513f38, then 0x513eda CMP ECX,0x80040110 / JG / JZ
    allocated_at = (ALLOCATED - 1
                    if mutation == "allocated_test_off_by_one" else ALLOCATED)
    if code == allocated_at:
        return 0 if mutation == "allocated_dropped" else TAG_ALLOCATED
    noagg_at = (NOAGGREGATION + 1
                if mutation == "middle_cmp_off_by_one" else NOAGGREGATION)
    if signed(code) > signed(NOAGGREGATION):
        # 0x513f18 CMP ECX,0x8007000e / JZ / CMP ECX,0x80070057 / JNZ
        if code == noagg_at:
            return (0 if mutation == "noaggregation_dropped"
                    else TAG_NOAGGREGATION)
        if code == OUTOFMEMORY:
            return (TAG_INVALIDPARAM if mutation == "out_of_memory_swapped"
                    else TAG_OUTOFMEMORY)
        if code == INVALIDPARAM:
            return (0 if mutation == "invalidparam_dropped"
                    else TAG_INVALIDPARAM)
        return zero()
    if code == noagg_at:
        return (0 if mutation == "noaggregation_dropped"
                else TAG_NOAGGREGATION)
    if code == UNSUPPORTED:
        return (TAG_NOINTERFACE if mutation == "com_codes_swapped"
                else TAG_UNSUPPORTED)
    if code == NOINTERFACE:
        return (TAG_UNSUPPORTED if mutation == "com_codes_swapped"
                else TAG_NOINTERFACE)
    if code == GENERIC:
        return 0 if mutation == "generic_dropped" else TAG_GENERIC
    return zero()


MAPPED_CODES = (DS_OK_CODE, UNSUPPORTED, NOINTERFACE, GENERIC, NOAGGREGATION,
                OUTOFMEMORY, INVALIDPARAM, ALLOCATED, CONTROLUNAVAIL,
                INVALIDCALL, PRIOLEVEL, BADFORMAT, NODRIVER, ALREADY_INIT,
                BUFFERLOST, OTHERAPP, UNINITIALIZED)
EDGE_CODES = (ALLOCATED - 1, ALLOCATED + 1, CONTROLUNAVAIL - 1,
              CONTROLUNAVAIL + 1, INVALIDCALL - 1, INVALIDCALL + 1,
              PRIOLEVEL - 1, PRIOLEVEL + 1, BADFORMAT - 1, BADFORMAT + 1,
              NODRIVER - 1, NODRIVER + 1, ALREADY_INIT - 1, ALREADY_INIT + 1,
              BUFFERLOST - 1, BUFFERLOST + 1, OTHERAPP - 1, OTHERAPP + 1,
              UNINITIALIZED - 1, UNINITIALIZED + 1, NOAGGREGATION - 1,
              NOAGGREGATION + 1, OUTOFMEMORY - 1, OUTOFMEMORY + 1,
              INVALIDPARAM - 1, INVALIDPARAM + 1, UNSUPPORTED - 1,
              UNSUPPORTED + 1, NOINTERFACE - 1, NOINTERFACE + 1,
              GENERIC - 1, GENERIC + 1, 0x00000001, 0x7FFFFFFF, 0x80000000,
              0xFFFFFFFF)
REG_SETS = (
    (0x11111111, 0x22222222, 0x33333333, 0x44444444, 0x55555555),
    (0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000),
    (0x80000000, 0x7FFFFFFF, 0xFFFFFFFF, 0x00000001, 0x6BADF00D),
    (0x0A0B0C0D, 0xE0E1E2E3, 0x44556677, 0x88990011, 0x22334455),
)


def fixed_cases():
    """(code, the five carried registers, seed) per row: the seventeen mapped
    codes and a code on each side of every CMP constant, the code 0 and the
    word edges, each with the four carried register sets in turn."""
    rows = []
    for index, code in enumerate(MAPPED_CODES + EDGE_CODES):
        ebx, esi, edi, ebp, edx = REG_SETS[index % len(REG_SETS)]
        rows.append((code, ebx, esi, edi, ebp, edx, index))
    return rows


def random_case(rng):
    """One generated case: a mapped code six runs in ten so the arms with a
    tag stay the common path, a fixed edge code or a random word, a random
    code of the LEA span 0x8878000b..0x88780081 or a neighbour of a mapped
    code the rest of the time, and the carried registers random or zero."""
    pick = rng.random()
    if pick < 0.6:
        code = rng.choice(MAPPED_CODES)
    elif pick < 0.7:
        code = rng.choice(EDGE_CODES)
    elif pick < 0.8:
        code = 0x8878000B + rng.randrange(0x77)
    elif pick < 0.9:
        code = rng.choice(MAPPED_CODES) + rng.choice((-1, 1))
    else:
        code = rng.randrange(0x100000000)
    if rng.random() < 0.125:
        regs = (0, 0, 0, 0, 0)
    else:
        regs = tuple(rng.randrange(0x100000000) for _ in range(5))
    return (code & MASK, *regs, rng.randrange(0x10000))


def plan(case, tables, mutation=None):
    """Everything one case should leave, from the case's words and the
    disassembly: the pointer, its tag, the registers, the ESP and the blocks
    that keep their pattern."""
    raw = fields(case)
    pointer = model(raw["code"], mutation)
    tag = None if pointer == 0 else TAGS[pointer]
    if mutation == "tag_text_typo" and pointer == TAG_ALLOCATED:
        tag = "DSERR_ALLOCATD"
    below = bytearray(pattern(BELOW, (raw["seed"] + 4) & 0x7F))
    if mutation == "below_written":
        below[0x10] ^= 0x55
    above = bytearray(pattern(ABOVE, (raw["seed"] + 6) & 0x7F))
    if mutation == "above_written":
        above[0x08] ^= 0x55
    heap = bytearray(pattern(HEAP_BYTES, (raw["seed"] + 2) & 0x7F))
    if mutation == "heap_written":
        heap[0x08] ^= 0x55
    tables_want = bytearray(tables)
    if mutation == "tables_written":
        tables_want[0x10] ^= 0x55
    return {
        "eax": pointer, "tag": tag,
        "ecx": 0 if mutation == "ecx_clobbered" else raw["code"],
        "edx": 0 if mutation == "edx_clobbered" else raw["edx_in"],
        "ebx": 0 if mutation == "ebx_clobbered" else raw["ebx_in"],
        "esi": 0 if mutation == "esi_clobbered" else raw["esi_in"],
        "edi": 0 if mutation == "edi_clobbered" else raw["edi_in"],
        "ebp": 0 if mutation == "ebp_clobbered" else raw["ebp_in"],
        "esp": ENTRY_ESP if mutation == "ret_word_kept" else ESP_AFTER_RET,
        "below": bytes(below), "above": bytes(above),
        "heap": bytes(heap), "tables": bytes(tables_want),
    }


OBSERVABLES = ("eax", "tag", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp",
               "below", "above", "heap", "tables")

MUTATIONS = ("ds_ok_dropped", "ds_ok_maps_to_uninitialized",
             "first_jg_unsigned", "allocated_test_off_by_one",
             "allocated_dropped", "middle_cmp_off_by_one",
             "noaggregation_dropped", "com_codes_swapped", "generic_dropped",
             "out_of_memory_swapped", "invalidparam_dropped",
             "already_init_dropped", "buffer_lost_swapped",
             "other_app_dropped", "uninitialized_dropped",
             "lea_base_off_by_one", "lea_bound_rejects_top",
             "byte_table_shifted", "jump_targets_swapped",
             "unknown_returns_generic", "tag_text_typo", "ecx_clobbered",
             "edx_clobbered", "ebx_clobbered", "esi_clobbered",
             "edi_clobbered", "ebp_clobbered", "ret_word_kept",
             "below_written", "above_written", "heap_written",
             "tables_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, bytes) or isinstance(want, bytes):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"{key}[{i}]: got=0x{got[i]:02x} want=0x{want[i]:02x} "
                        f"(length {len(got)}/{len(want)})")
        return f"{key} length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; the function has no callees and writes no memory, so
    each case only plants the pattern blocks and calls it with the code in
    ECX."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes "
                             "the oracle rebuilds")
        self.heap = machine.alloc(HEAP_BYTES)
        # the two tables as the image holds them, read before any call
        self.tables = bytes(machine.read(TABLES_AT, TABLES_LEN))

    def run(self, case):
        """Plant the blocks, call the function with the code in ECX and the
        case's registers, and return what it left behind."""
        case = fields(case)
        machine = self.machine
        mu = machine.mu
        seed = case["seed"]
        machine.mu.mem_write(BELOW_LOW, pattern(BELOW, (seed + 4) & 0x7F))
        machine.mu.mem_write(ABOVE_LOW, pattern(ABOVE, (seed + 6) & 0x7F))
        machine.mu.mem_write(self.heap,
                             pattern(HEAP_BYTES, (seed + 2) & 0x7F))
        machine.call(FUNC, ecx=case["code"], edx=case["edx_in"],
                     regs={"ebx": case["ebx_in"], "esi": case["esi_in"],
                           "edi": case["edi_in"], "ebp": case["ebp_in"]},
                     limit=CALL_LIMIT)
        eax = mu.reg_read(UC_X86_REG_EAX)
        return {
            "eax": eax,
            "tag": None if eax == 0 else machine.cstr(eax),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "below": bytes(machine.read(BELOW_LOW, BELOW)),
            "above": bytes(machine.read(ABOVE_LOW, ABOVE)),
            "heap": bytes(machine.read(self.heap, HEAP_BYTES)),
            "tables": bytes(machine.read(TABLES_AT, TABLES_LEN)),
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
        want = plan(case, rig.tables, mutation)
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