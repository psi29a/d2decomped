# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x6b39b0 Direct3D error name logger of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python d3d_error_log.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006b39b0

`FUN_006b39b0` (1251 bytes, 0x6b39b0..0x6b3e92) logs the name of a Direct3D
result code. No stack word: `EDX` carries the code and `ECX` the context
string, and the `RET` cleans nothing. `EDX` 0 logs "D3D_OK" (`0x6fb16c`); a
signed-negative `EDX` whose index `EDX + 0x7789fd44` passes `0x4b` unsigned
jumps through the table at `0x6b3e94` to one of 54 `D3DERR_*` names, the 22
table slots that hold the default and the codes outside that range tail-jump
to `FUN_006b20e0`. Each named case is the same 22 bytes: push `EDX`, push the
name, push `ECX`, push the format "***** Direct3D error: %s - %s (0x%x)"
(`0x6fb73c`), call `log_printf` (`FUN_00410610`, four stack words the caller
cleans with `ADD ESP,0x10`), then `RET`, so the answer is the one
`log_printf` gives. The oracle hooks both callees and reads the four words
back, plus the `ESP` the hook saw: 20 bytes below the entry for a named case
(the four pushes and the call's return address) and level for the tail jump.

Provenance: `Disasm 0x6b39b0 0x6b3ea0` and `XrefsTo 0x6b39b0` through Ghidra
headless on 2026-12-12, the jump table at `0x6b3e94` and the name strings read
from the exe bytes the same day. game-functions.tsv lists 1251 for this
address, which is the body length; the table follows the body at `0x6b3e94`.

    006b39b0  TEST EDX,EDX
    006b39b2  JG 0x006b3e8e
    006b39b8  JZ 0x006b3e78
    006b39be  LEA EAX,[EDX + 0x7789fd44]
    006b39c4  CMP EAX,0x4b
    006b39c7  JA 0x006b3e8e
    006b39cd  JMP dword ptr [EAX*0x4 + 0x6b3e94] ; JMP
    006b39d4  PUSH EDX
    006b39d5  MOV EAX,0x6fb764
    006b39da  PUSH EAX
    006b39db  PUSH ECX
    006b39dc  PUSH 0x6fb73c
    006b39e1  CALL 0x00410610
    006b39e6  ADD ESP,0x10
    006b39e9  RET
    006b39ea  PUSH EDX
    006b39eb  MOV EAX,0x6fb724
    006b39f0  PUSH EAX
    006b39f1  PUSH ECX
    006b39f2  PUSH 0x6fb73c
    006b39f7  CALL 0x00410610
    006b39fc  ADD ESP,0x10
    006b39ff  RET
    006b3a00  PUSH EDX
    006b3a01  MOV EAX,0x6fb70c
    006b3a06  PUSH EAX
    006b3a07  PUSH ECX
    006b3a08  PUSH 0x6fb73c
    006b3a0d  CALL 0x00410610
    006b3a12  ADD ESP,0x10
    006b3a15  RET
    006b3a16  PUSH EDX
    006b3a17  MOV EAX,0x6fb6f8
    006b3a1c  PUSH EAX
    006b3a1d  PUSH ECX
    006b3a1e  PUSH 0x6fb73c
    006b3a23  CALL 0x00410610
    006b3a28  ADD ESP,0x10
    006b3a2b  RET
    006b3a2c  PUSH EDX
    006b3a2d  MOV EAX,0x6fb6e0
    006b3a32  PUSH EAX
    006b3a33  PUSH ECX
    006b3a34  PUSH 0x6fb73c
    006b3a39  CALL 0x00410610
    006b3a3e  ADD ESP,0x10
    006b3a41  RET
    006b3a42  PUSH EDX
    006b3a43  MOV EAX,0x6fb6c0
    006b3a48  PUSH EAX
    006b3a49  PUSH ECX
    006b3a4a  PUSH 0x6fb73c
    006b3a4f  CALL 0x00410610
    006b3a54  ADD ESP,0x10
    006b3a57  RET
    006b3a58  PUSH EDX
    006b3a59  MOV EAX,0x6fb6a0
    006b3a5e  PUSH EAX
    006b3a5f  PUSH ECX
    006b3a60  PUSH 0x6fb73c
    006b3a65  CALL 0x00410610
    006b3a6a  ADD ESP,0x10
    006b3a6d  RET
    006b3a6e  PUSH EDX
    006b3a6f  MOV EAX,0x6fb684
    006b3a74  PUSH EAX
    006b3a75  PUSH ECX
    006b3a76  PUSH 0x6fb73c
    006b3a7b  CALL 0x00410610
    006b3a80  ADD ESP,0x10
    006b3a83  RET
    006b3a84  PUSH EDX
    006b3a85  MOV EAX,0x6fb664
    006b3a8a  PUSH EAX
    006b3a8b  PUSH ECX
    006b3a8c  PUSH 0x6fb73c
    006b3a91  CALL 0x00410610
    006b3a96  ADD ESP,0x10
    006b3a99  RET
    006b3a9a  PUSH EDX
    006b3a9b  MOV EAX,0x6fb64c
    006b3aa0  PUSH EAX
    006b3aa1  PUSH ECX
    006b3aa2  PUSH 0x6fb73c
    006b3aa7  CALL 0x00410610
    006b3aac  ADD ESP,0x10
    006b3aaf  RET
    006b3ab0  PUSH EDX
    006b3ab1  MOV EAX,0x6fb630
    006b3ab6  PUSH EAX
    006b3ab7  PUSH ECX
    006b3ab8  PUSH 0x6fb73c
    006b3abd  CALL 0x00410610
    006b3ac2  ADD ESP,0x10
    006b3ac5  RET
    006b3ac6  PUSH EDX
    006b3ac7  MOV EAX,0x6fb618
    006b3acc  PUSH EAX
    006b3acd  PUSH ECX
    006b3ace  PUSH 0x6fb73c
    006b3ad3  CALL 0x00410610
    006b3ad8  ADD ESP,0x10
    006b3adb  RET
    006b3adc  PUSH EDX
    006b3add  MOV EAX,0x6fb5f8
    006b3ae2  PUSH EAX
    006b3ae3  PUSH ECX
    006b3ae4  PUSH 0x6fb73c
    006b3ae9  CALL 0x00410610
    006b3aee  ADD ESP,0x10
    006b3af1  RET
    006b3af2  PUSH EDX
    006b3af3  MOV EAX,0x6fb5dc
    006b3af8  PUSH EAX
    006b3af9  PUSH ECX
    006b3afa  PUSH 0x6fb73c
    006b3aff  CALL 0x00410610
    006b3b04  ADD ESP,0x10
    006b3b07  RET
    006b3b08  PUSH EDX
    006b3b09  MOV EAX,0x6fb5bc
    006b3b0e  PUSH EAX
    006b3b0f  PUSH ECX
    006b3b10  PUSH 0x6fb73c
    006b3b15  CALL 0x00410610
    006b3b1a  ADD ESP,0x10
    006b3b1d  RET
    006b3b1e  PUSH EDX
    006b3b1f  MOV EAX,0x6fb59c
    006b3b24  PUSH EAX
    006b3b25  PUSH ECX
    006b3b26  PUSH 0x6fb73c
    006b3b2b  CALL 0x00410610
    006b3b30  ADD ESP,0x10
    006b3b33  RET
    006b3b34  PUSH EDX
    006b3b35  MOV EAX,0x6fb580
    006b3b3a  PUSH EAX
    006b3b3b  PUSH ECX
    006b3b3c  PUSH 0x6fb73c
    006b3b41  CALL 0x00410610
    006b3b46  ADD ESP,0x10
    006b3b49  RET
    006b3b4a  PUSH EDX
    006b3b4b  MOV EAX,0x6fb560
    006b3b50  PUSH EAX
    006b3b51  PUSH ECX
    006b3b52  PUSH 0x6fb73c
    006b3b57  CALL 0x00410610
    006b3b5c  ADD ESP,0x10
    006b3b5f  RET
    006b3b60  PUSH EDX
    006b3b61  MOV EAX,0x6fb544
    006b3b66  PUSH EAX
    006b3b67  PUSH ECX
    006b3b68  PUSH 0x6fb73c
    006b3b6d  CALL 0x00410610
    006b3b72  ADD ESP,0x10
    006b3b75  RET
    006b3b76  PUSH EDX
    006b3b77  MOV EAX,0x6fb528
    006b3b7c  PUSH EAX
    006b3b7d  PUSH ECX
    006b3b7e  PUSH 0x6fb73c
    006b3b83  CALL 0x00410610
    006b3b88  ADD ESP,0x10
    006b3b8b  RET
    006b3b8c  PUSH EDX
    006b3b8d  MOV EAX,0x6fb510
    006b3b92  PUSH EAX
    006b3b93  PUSH ECX
    006b3b94  PUSH 0x6fb73c
    006b3b99  CALL 0x00410610
    006b3b9e  ADD ESP,0x10
    006b3ba1  RET
    006b3ba2  PUSH EDX
    006b3ba3  MOV EAX,0x6fb4f4
    006b3ba8  PUSH EAX
    006b3ba9  PUSH ECX
    006b3baa  PUSH 0x6fb73c
    006b3baf  CALL 0x00410610
    006b3bb4  ADD ESP,0x10
    006b3bb7  RET
    006b3bb8  PUSH EDX
    006b3bb9  MOV EAX,0x6fb4d4
    006b3bbe  PUSH EAX
    006b3bbf  PUSH ECX
    006b3bc0  PUSH 0x6fb73c
    006b3bc5  CALL 0x00410610
    006b3bca  ADD ESP,0x10
    006b3bcd  RET
    006b3bce  PUSH EDX
    006b3bcf  MOV EAX,0x6fb4b8
    006b3bd4  PUSH EAX
    006b3bd5  PUSH ECX
    006b3bd6  PUSH 0x6fb73c
    006b3bdb  CALL 0x00410610
    006b3be0  ADD ESP,0x10
    006b3be3  RET
    006b3be4  PUSH EDX
    006b3be5  MOV EAX,0x6fb498
    006b3bea  PUSH EAX
    006b3beb  PUSH ECX
    006b3bec  PUSH 0x6fb73c
    006b3bf1  CALL 0x00410610
    006b3bf6  ADD ESP,0x10
    006b3bf9  RET
    006b3bfa  PUSH EDX
    006b3bfb  MOV EAX,0x6fb478
    006b3c00  PUSH EAX
    006b3c01  PUSH ECX
    006b3c02  PUSH 0x6fb73c
    006b3c07  CALL 0x00410610
    006b3c0c  ADD ESP,0x10
    006b3c0f  RET
    006b3c10  PUSH EDX
    006b3c11  MOV EAX,0x6fb458
    006b3c16  PUSH EAX
    006b3c17  PUSH ECX
    006b3c18  PUSH 0x6fb73c
    006b3c1d  CALL 0x00410610
    006b3c22  ADD ESP,0x10
    006b3c25  RET
    006b3c26  PUSH EDX
    006b3c27  MOV EAX,0x6fb438
    006b3c2c  PUSH EAX
    006b3c2d  PUSH ECX
    006b3c2e  PUSH 0x6fb73c
    006b3c33  CALL 0x00410610
    006b3c38  ADD ESP,0x10
    006b3c3b  RET
    006b3c3c  PUSH EDX
    006b3c3d  MOV EAX,0x6fb418
    006b3c42  PUSH EAX
    006b3c43  PUSH ECX
    006b3c44  PUSH 0x6fb73c
    006b3c49  CALL 0x00410610
    006b3c4e  ADD ESP,0x10
    006b3c51  RET
    006b3c52  PUSH EDX
    006b3c53  MOV EAX,0x6fb3fc
    006b3c58  PUSH EAX
    006b3c59  PUSH ECX
    006b3c5a  PUSH 0x6fb73c
    006b3c5f  CALL 0x00410610
    006b3c64  ADD ESP,0x10
    006b3c67  RET
    006b3c68  PUSH EDX
    006b3c69  MOV EAX,0x6fb3e0
    006b3c6e  PUSH EAX
    006b3c6f  PUSH ECX
    006b3c70  PUSH 0x6fb73c
    006b3c75  CALL 0x00410610
    006b3c7a  ADD ESP,0x10
    006b3c7d  RET
    006b3c7e  PUSH EDX
    006b3c7f  MOV EAX,0x6fb3c8
    006b3c84  PUSH EAX
    006b3c85  PUSH ECX
    006b3c86  PUSH 0x6fb73c
    006b3c8b  CALL 0x00410610
    006b3c90  ADD ESP,0x10
    006b3c93  RET
    006b3c94  PUSH EDX
    006b3c95  MOV EAX,0x6fb3ac
    006b3c9a  PUSH EAX
    006b3c9b  PUSH ECX
    006b3c9c  PUSH 0x6fb73c
    006b3ca1  CALL 0x00410610
    006b3ca6  ADD ESP,0x10
    006b3ca9  RET
    006b3caa  PUSH EDX
    006b3cab  MOV EAX,0x6fb38c
    006b3cb0  PUSH EAX
    006b3cb1  PUSH ECX
    006b3cb2  PUSH 0x6fb73c
    006b3cb7  CALL 0x00410610
    006b3cbc  ADD ESP,0x10
    006b3cbf  RET
    006b3cc0  PUSH EDX
    006b3cc1  MOV EAX,0x6fb36c
    006b3cc6  PUSH EAX
    006b3cc7  PUSH ECX
    006b3cc8  PUSH 0x6fb73c
    006b3ccd  CALL 0x00410610
    006b3cd2  ADD ESP,0x10
    006b3cd5  RET
    006b3cd6  PUSH EDX
    006b3cd7  MOV EAX,0x6fb34c
    006b3cdc  PUSH EAX
    006b3cdd  PUSH ECX
    006b3cde  PUSH 0x6fb73c
    006b3ce3  CALL 0x00410610
    006b3ce8  ADD ESP,0x10
    006b3ceb  RET
    006b3cec  PUSH EDX
    006b3ced  MOV EAX,0x6fb32c
    006b3cf2  PUSH EAX
    006b3cf3  PUSH ECX
    006b3cf4  PUSH 0x6fb73c
    006b3cf9  CALL 0x00410610
    006b3cfe  ADD ESP,0x10
    006b3d01  RET
    006b3d02  PUSH EDX
    006b3d03  MOV EAX,0x6fb314
    006b3d08  PUSH EAX
    006b3d09  PUSH ECX
    006b3d0a  PUSH 0x6fb73c
    006b3d0f  CALL 0x00410610
    006b3d14  ADD ESP,0x10
    006b3d17  RET
    006b3d18  PUSH EDX
    006b3d19  MOV EAX,0x6fb2f4
    006b3d1e  PUSH EAX
    006b3d1f  PUSH ECX
    006b3d20  PUSH 0x6fb73c
    006b3d25  CALL 0x00410610
    006b3d2a  ADD ESP,0x10
    006b3d2d  RET
    006b3d2e  PUSH EDX
    006b3d2f  MOV EAX,0x6fb2d4
    006b3d34  PUSH EAX
    006b3d35  PUSH ECX
    006b3d36  PUSH 0x6fb73c
    006b3d3b  CALL 0x00410610
    006b3d40  ADD ESP,0x10
    006b3d43  RET
    006b3d44  PUSH EDX
    006b3d45  MOV EAX,0x6fb2b8
    006b3d4a  PUSH EAX
    006b3d4b  PUSH ECX
    006b3d4c  PUSH 0x6fb73c
    006b3d51  CALL 0x00410610
    006b3d56  ADD ESP,0x10
    006b3d59  RET
    006b3d5a  PUSH EDX
    006b3d5b  MOV EAX,0x6fb2a0
    006b3d60  PUSH EAX
    006b3d61  PUSH ECX
    006b3d62  PUSH 0x6fb73c
    006b3d67  CALL 0x00410610
    006b3d6c  ADD ESP,0x10
    006b3d6f  RET
    006b3d70  PUSH EDX
    006b3d71  MOV EAX,0x6fb288
    006b3d76  PUSH EAX
    006b3d77  PUSH ECX
    006b3d78  PUSH 0x6fb73c
    006b3d7d  CALL 0x00410610
    006b3d82  ADD ESP,0x10
    006b3d85  RET
    006b3d86  PUSH EDX
    006b3d87  MOV EAX,0x6fb268
    006b3d8c  PUSH EAX
    006b3d8d  PUSH ECX
    006b3d8e  PUSH 0x6fb73c
    006b3d93  CALL 0x00410610
    006b3d98  ADD ESP,0x10
    006b3d9b  RET
    006b3d9c  PUSH EDX
    006b3d9d  MOV EAX,0x6fb250
    006b3da2  PUSH EAX
    006b3da3  PUSH ECX
    006b3da4  PUSH 0x6fb73c
    006b3da9  CALL 0x00410610
    006b3dae  ADD ESP,0x10
    006b3db1  RET
    006b3db2  PUSH EDX
    006b3db3  MOV EAX,0x6fb234
    006b3db8  PUSH EAX
    006b3db9  PUSH ECX
    006b3dba  PUSH 0x6fb73c
    006b3dbf  CALL 0x00410610
    006b3dc4  ADD ESP,0x10
    006b3dc7  RET
    006b3dc8  PUSH EDX
    006b3dc9  MOV EAX,0x6fb218
    006b3dce  PUSH EAX
    006b3dcf  PUSH ECX
    006b3dd0  PUSH 0x6fb73c
    006b3dd5  CALL 0x00410610
    006b3dda  ADD ESP,0x10
    006b3ddd  RET
    006b3dde  PUSH EDX
    006b3ddf  MOV EAX,0x6fb200
    006b3de4  PUSH EAX
    006b3de5  PUSH ECX
    006b3de6  PUSH 0x6fb73c
    006b3deb  CALL 0x00410610
    006b3df0  ADD ESP,0x10
    006b3df3  RET
    006b3df4  PUSH EDX
    006b3df5  MOV EAX,0x6fb1f0
    006b3dfa  PUSH EAX
    006b3dfb  PUSH ECX
    006b3dfc  PUSH 0x6fb73c
    006b3e01  CALL 0x00410610
    006b3e06  ADD ESP,0x10
    006b3e09  RET
    006b3e0a  PUSH EDX
    006b3e0b  MOV EAX,0x6fb1dc
    006b3e10  PUSH EAX
    006b3e11  PUSH ECX
    006b3e12  PUSH 0x6fb73c
    006b3e17  CALL 0x00410610
    006b3e1c  ADD ESP,0x10
    006b3e1f  RET
    006b3e20  PUSH EDX
    006b3e21  MOV EAX,0x6fb1c8
    006b3e26  PUSH EAX
    006b3e27  PUSH ECX
    006b3e28  PUSH 0x6fb73c
    006b3e2d  CALL 0x00410610
    006b3e32  ADD ESP,0x10
    006b3e35  RET
    006b3e36  PUSH EDX
    006b3e37  MOV EAX,0x6fb1ac
    006b3e3c  PUSH EAX
    006b3e3d  PUSH ECX
    006b3e3e  PUSH 0x6fb73c
    006b3e43  CALL 0x00410610
    006b3e48  ADD ESP,0x10
    006b3e4b  RET
    006b3e4c  PUSH EDX
    006b3e4d  MOV EAX,0x6fb190
    006b3e52  PUSH EAX
    006b3e53  PUSH ECX
    006b3e54  PUSH 0x6fb73c
    006b3e59  CALL 0x00410610
    006b3e5e  ADD ESP,0x10
    006b3e61  RET
    006b3e62  PUSH EDX
    006b3e63  MOV EAX,0x6fb174
    006b3e68  PUSH EAX
    006b3e69  PUSH ECX
    006b3e6a  PUSH 0x6fb73c
    006b3e6f  CALL 0x00410610
    006b3e74  ADD ESP,0x10
    006b3e77  RET
    006b3e78  PUSH EDX
    006b3e79  MOV EAX,0x6fb16c
    006b3e7e  PUSH EAX
    006b3e7f  PUSH ECX
    006b3e80  PUSH 0x6fb73c
    006b3e85  CALL 0x00410610
    006b3e8a  ADD ESP,0x10
    006b3e8d  RET
    006b3e8e  JMP 0x006b20e0

"""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import emu                                             # noqa: E402
from unicorn.x86_const import (UC_X86_REG_EAX,         # noqa: E402
                               UC_X86_REG_EBX,
                               UC_X86_REG_EBP,
                               UC_X86_REG_ECX,
                               UC_X86_REG_EDX,
                               UC_X86_REG_EDI,
                               UC_X86_REG_EIP,
                               UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x6B39B0
END = 0x6B3E93                        # the body ends 0x6b3e92, the table follows
NAME = "d3d_error_log"

LOG_PRINTF = 0x410610                 # log_printf: names.tsv, four stack words
DEFAULT_TARGET = 0x6B20E0             # the tail jump of the default arm
FORMAT = 0x6FB73C                     # "***** Direct3D error: %s - %s (0x%x)"
OK_NAME = 0x6FB16C                    # "D3D_OK"
TABLE = 0x6B3E94                      # the 76 dwords the JMP at 0x6b39cd reads
INDEX_BIAS = 0x7789FD44               # the LEA at 0x6b39be
INDEX_LIMIT = 0x4B                    # the CMP at 0x6b39c4
CODE_BASE = 0x887602BC                # the code of table slot 0
MASK = 0xFFFFFFFF

LOG_ANSWER = 0x5A5A5A5A               # what the log_printf hook answers
DEFAULT_ANSWER = 0xA5A5A5A5           # what the FUN_006b20e0 hook answers

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4               # no stack word: only the return address
STACK_WINDOW = 0x40
ABOVE_WIN = 0x10
CALL_LIMIT = 20000

REGISTERS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX,
             "ecx": UC_X86_REG_ECX, "edx": UC_X86_REG_EDX,
             "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP}

STOCK = bytes.fromhex(
    "85" "d2" "0f" "8f" "d6" "04" "00" "00"
    "0f" "84" "ba" "04" "00" "00" "8d" "82"
    "44" "fd" "89" "77" "83" "f8" "4b" "0f"
    "87" "c1" "04" "00" "00" "ff" "24" "85"
    "94" "3e" "6b" "00" "52" "b8" "64" "b7"
    "6f" "00" "50" "51" "68" "3c" "b7" "6f"
    "00" "e8" "2a" "cc" "d5" "ff" "83" "c4"
    "10" "c3" "52" "b8" "24" "b7" "6f" "00"
    "50" "51" "68" "3c" "b7" "6f" "00" "e8"
    "14" "cc" "d5" "ff" "83" "c4" "10" "c3"
    "52" "b8" "0c" "b7" "6f" "00" "50" "51"
    "68" "3c" "b7" "6f" "00" "e8" "fe" "cb"
    "d5" "ff" "83" "c4" "10" "c3" "52" "b8"
    "f8" "b6" "6f" "00" "50" "51" "68" "3c"
    "b7" "6f" "00" "e8" "e8" "cb" "d5" "ff"
    "83" "c4" "10" "c3" "52" "b8" "e0" "b6"
    "6f" "00" "50" "51" "68" "3c" "b7" "6f"
    "00" "e8" "d2" "cb" "d5" "ff" "83" "c4"
    "10" "c3" "52" "b8" "c0" "b6" "6f" "00"
    "50" "51" "68" "3c" "b7" "6f" "00" "e8"
    "bc" "cb" "d5" "ff" "83" "c4" "10" "c3"
    "52" "b8" "a0" "b6" "6f" "00" "50" "51"
    "68" "3c" "b7" "6f" "00" "e8" "a6" "cb"
    "d5" "ff" "83" "c4" "10" "c3" "52" "b8"
    "84" "b6" "6f" "00" "50" "51" "68" "3c"
    "b7" "6f" "00" "e8" "90" "cb" "d5" "ff"
    "83" "c4" "10" "c3" "52" "b8" "64" "b6"
    "6f" "00" "50" "51" "68" "3c" "b7" "6f"
    "00" "e8" "7a" "cb" "d5" "ff" "83" "c4"
    "10" "c3" "52" "b8" "4c" "b6" "6f" "00"
    "50" "51" "68" "3c" "b7" "6f" "00" "e8"
    "64" "cb" "d5" "ff" "83" "c4" "10" "c3"
    "52" "b8" "30" "b6" "6f" "00" "50" "51"
    "68" "3c" "b7" "6f" "00" "e8" "4e" "cb"
    "d5" "ff" "83" "c4" "10" "c3" "52" "b8"
    "18" "b6" "6f" "00" "50" "51" "68" "3c"
    "b7" "6f" "00" "e8" "38" "cb" "d5" "ff"
    "83" "c4" "10" "c3" "52" "b8" "f8" "b5"
    "6f" "00" "50" "51" "68" "3c" "b7" "6f"
    "00" "e8" "22" "cb" "d5" "ff" "83" "c4"
    "10" "c3" "52" "b8" "dc" "b5" "6f" "00"
    "50" "51" "68" "3c" "b7" "6f" "00" "e8"
    "0c" "cb" "d5" "ff" "83" "c4" "10" "c3"
    "52" "b8" "bc" "b5" "6f" "00" "50" "51"
    "68" "3c" "b7" "6f" "00" "e8" "f6" "ca"
    "d5" "ff" "83" "c4" "10" "c3" "52" "b8"
    "9c" "b5" "6f" "00" "50" "51" "68" "3c"
    "b7" "6f" "00" "e8" "e0" "ca" "d5" "ff"
    "83" "c4" "10" "c3" "52" "b8" "80" "b5"
    "6f" "00" "50" "51" "68" "3c" "b7" "6f"
    "00" "e8" "ca" "ca" "d5" "ff" "83" "c4"
    "10" "c3" "52" "b8" "60" "b5" "6f" "00"
    "50" "51" "68" "3c" "b7" "6f" "00" "e8"
    "b4" "ca" "d5" "ff" "83" "c4" "10" "c3"
    "52" "b8" "44" "b5" "6f" "00" "50" "51"
    "68" "3c" "b7" "6f" "00" "e8" "9e" "ca"
    "d5" "ff" "83" "c4" "10" "c3" "52" "b8"
    "28" "b5" "6f" "00" "50" "51" "68" "3c"
    "b7" "6f" "00" "e8" "88" "ca" "d5" "ff"
    "83" "c4" "10" "c3" "52" "b8" "10" "b5"
    "6f" "00" "50" "51" "68" "3c" "b7" "6f"
    "00" "e8" "72" "ca" "d5" "ff" "83" "c4"
    "10" "c3" "52" "b8" "f4" "b4" "6f" "00"
    "50" "51" "68" "3c" "b7" "6f" "00" "e8"
    "5c" "ca" "d5" "ff" "83" "c4" "10" "c3"
    "52" "b8" "d4" "b4" "6f" "00" "50" "51"
    "68" "3c" "b7" "6f" "00" "e8" "46" "ca"
    "d5" "ff" "83" "c4" "10" "c3" "52" "b8"
    "b8" "b4" "6f" "00" "50" "51" "68" "3c"
    "b7" "6f" "00" "e8" "30" "ca" "d5" "ff"
    "83" "c4" "10" "c3" "52" "b8" "98" "b4"
    "6f" "00" "50" "51" "68" "3c" "b7" "6f"
    "00" "e8" "1a" "ca" "d5" "ff" "83" "c4"
    "10" "c3" "52" "b8" "78" "b4" "6f" "00"
    "50" "51" "68" "3c" "b7" "6f" "00" "e8"
    "04" "ca" "d5" "ff" "83" "c4" "10" "c3"
    "52" "b8" "58" "b4" "6f" "00" "50" "51"
    "68" "3c" "b7" "6f" "00" "e8" "ee" "c9"
    "d5" "ff" "83" "c4" "10" "c3" "52" "b8"
    "38" "b4" "6f" "00" "50" "51" "68" "3c"
    "b7" "6f" "00" "e8" "d8" "c9" "d5" "ff"
    "83" "c4" "10" "c3" "52" "b8" "18" "b4"
    "6f" "00" "50" "51" "68" "3c" "b7" "6f"
    "00" "e8" "c2" "c9" "d5" "ff" "83" "c4"
    "10" "c3" "52" "b8" "fc" "b3" "6f" "00"
    "50" "51" "68" "3c" "b7" "6f" "00" "e8"
    "ac" "c9" "d5" "ff" "83" "c4" "10" "c3"
    "52" "b8" "e0" "b3" "6f" "00" "50" "51"
    "68" "3c" "b7" "6f" "00" "e8" "96" "c9"
    "d5" "ff" "83" "c4" "10" "c3" "52" "b8"
    "c8" "b3" "6f" "00" "50" "51" "68" "3c"
    "b7" "6f" "00" "e8" "80" "c9" "d5" "ff"
    "83" "c4" "10" "c3" "52" "b8" "ac" "b3"
    "6f" "00" "50" "51" "68" "3c" "b7" "6f"
    "00" "e8" "6a" "c9" "d5" "ff" "83" "c4"
    "10" "c3" "52" "b8" "8c" "b3" "6f" "00"
    "50" "51" "68" "3c" "b7" "6f" "00" "e8"
    "54" "c9" "d5" "ff" "83" "c4" "10" "c3"
    "52" "b8" "6c" "b3" "6f" "00" "50" "51"
    "68" "3c" "b7" "6f" "00" "e8" "3e" "c9"
    "d5" "ff" "83" "c4" "10" "c3" "52" "b8"
    "4c" "b3" "6f" "00" "50" "51" "68" "3c"
    "b7" "6f" "00" "e8" "28" "c9" "d5" "ff"
    "83" "c4" "10" "c3" "52" "b8" "2c" "b3"
    "6f" "00" "50" "51" "68" "3c" "b7" "6f"
    "00" "e8" "12" "c9" "d5" "ff" "83" "c4"
    "10" "c3" "52" "b8" "14" "b3" "6f" "00"
    "50" "51" "68" "3c" "b7" "6f" "00" "e8"
    "fc" "c8" "d5" "ff" "83" "c4" "10" "c3"
    "52" "b8" "f4" "b2" "6f" "00" "50" "51"
    "68" "3c" "b7" "6f" "00" "e8" "e6" "c8"
    "d5" "ff" "83" "c4" "10" "c3" "52" "b8"
    "d4" "b2" "6f" "00" "50" "51" "68" "3c"
    "b7" "6f" "00" "e8" "d0" "c8" "d5" "ff"
    "83" "c4" "10" "c3" "52" "b8" "b8" "b2"
    "6f" "00" "50" "51" "68" "3c" "b7" "6f"
    "00" "e8" "ba" "c8" "d5" "ff" "83" "c4"
    "10" "c3" "52" "b8" "a0" "b2" "6f" "00"
    "50" "51" "68" "3c" "b7" "6f" "00" "e8"
    "a4" "c8" "d5" "ff" "83" "c4" "10" "c3"
    "52" "b8" "88" "b2" "6f" "00" "50" "51"
    "68" "3c" "b7" "6f" "00" "e8" "8e" "c8"
    "d5" "ff" "83" "c4" "10" "c3" "52" "b8"
    "68" "b2" "6f" "00" "50" "51" "68" "3c"
    "b7" "6f" "00" "e8" "78" "c8" "d5" "ff"
    "83" "c4" "10" "c3" "52" "b8" "50" "b2"
    "6f" "00" "50" "51" "68" "3c" "b7" "6f"
    "00" "e8" "62" "c8" "d5" "ff" "83" "c4"
    "10" "c3" "52" "b8" "34" "b2" "6f" "00"
    "50" "51" "68" "3c" "b7" "6f" "00" "e8"
    "4c" "c8" "d5" "ff" "83" "c4" "10" "c3"
    "52" "b8" "18" "b2" "6f" "00" "50" "51"
    "68" "3c" "b7" "6f" "00" "e8" "36" "c8"
    "d5" "ff" "83" "c4" "10" "c3" "52" "b8"
    "00" "b2" "6f" "00" "50" "51" "68" "3c"
    "b7" "6f" "00" "e8" "20" "c8" "d5" "ff"
    "83" "c4" "10" "c3" "52" "b8" "f0" "b1"
    "6f" "00" "50" "51" "68" "3c" "b7" "6f"
    "00" "e8" "0a" "c8" "d5" "ff" "83" "c4"
    "10" "c3" "52" "b8" "dc" "b1" "6f" "00"
    "50" "51" "68" "3c" "b7" "6f" "00" "e8"
    "f4" "c7" "d5" "ff" "83" "c4" "10" "c3"
    "52" "b8" "c8" "b1" "6f" "00" "50" "51"
    "68" "3c" "b7" "6f" "00" "e8" "de" "c7"
    "d5" "ff" "83" "c4" "10" "c3" "52" "b8"
    "ac" "b1" "6f" "00" "50" "51" "68" "3c"
    "b7" "6f" "00" "e8" "c8" "c7" "d5" "ff"
    "83" "c4" "10" "c3" "52" "b8" "90" "b1"
    "6f" "00" "50" "51" "68" "3c" "b7" "6f"
    "00" "e8" "b2" "c7" "d5" "ff" "83" "c4"
    "10" "c3" "52" "b8" "74" "b1" "6f" "00"
    "50" "51" "68" "3c" "b7" "6f" "00" "e8"
    "9c" "c7" "d5" "ff" "83" "c4" "10" "c3"
    "52" "b8" "6c" "b1" "6f" "00" "50" "51"
    "68" "3c" "b7" "6f" "00" "e8" "86" "c7"
    "d5" "ff" "83" "c4" "10" "c3" "e9" "4d"
    "e2" "ff" "ff"
)
assert len(STOCK) == END - FUNC, f"STOCK is {len(STOCK)} bytes"

# The jump table at 0x6b3e94: the name string of each slot, 0 for the slots
# that hold the default. Slot i answers the code CODE_BASE + i.
NAMES = (
    0x6fb764,     # 0x887602bc  D3DERR_BADMAJORVERSION
    0x6fb724,     # 0x887602bd  D3DERR_BADMINORVERSION
    0,          # 0x887602be  the default
    0,          # 0x887602bf  the default
    0,          # 0x887602c0  the default
    0x6fb70c,     # 0x887602c1  D3DERR_INVALID_DEVICE
    0x6fb6f8,     # 0x887602c2  D3DERR_INITFAILED
    0x6fb6e0,     # 0x887602c3  D3DERR_DEVICEAGGREGATED
    0,          # 0x887602c4  the default
    0,          # 0x887602c5  the default
    0x6fb6c0,     # 0x887602c6  D3DERR_EXECUTE_CREATE_FAILED
    0x6fb6a0,     # 0x887602c7  D3DERR_EXECUTE_DESTROY_FAILED
    0x6fb684,     # 0x887602c8  D3DERR_EXECUTE_LOCK_FAILED
    0x6fb664,     # 0x887602c9  D3DERR_EXECUTE_UNLOCK_FAILED
    0x6fb64c,     # 0x887602ca  D3DERR_EXECUTE_LOCKED
    0x6fb630,     # 0x887602cb  D3DERR_EXECUTE_NOT_LOCKED
    0x6fb618,     # 0x887602cc  D3DERR_EXECUTE_FAILED
    0x6fb5f8,     # 0x887602cd  D3DERR_EXECUTE_CLIPPED_FAILED
    0,          # 0x887602ce  the default
    0,          # 0x887602cf  the default
    0x6fb5dc,     # 0x887602d0  D3DERR_TEXTURE_NO_SUPPORT
    0x6fb5bc,     # 0x887602d1  D3DERR_TEXTURE_CREATE_FAILED
    0x6fb59c,     # 0x887602d2  D3DERR_TEXTURE_DESTROY_FAILED
    0x6fb580,     # 0x887602d3  D3DERR_TEXTURE_LOCK_FAILED
    0x6fb560,     # 0x887602d4  D3DERR_TEXTURE_UNLOCK_FAILED
    0x6fb544,     # 0x887602d5  D3DERR_TEXTURE_LOAD_FAILED
    0x6fb528,     # 0x887602d6  D3DERR_TEXTURE_SWAP_FAILED
    0x6fb510,     # 0x887602d7  D3DERR_TEXTURE_LOCKED
    0x6fb4f4,     # 0x887602d8  D3DERR_TEXTURE_NOT_LOCKED
    0x6fb4d4,     # 0x887602d9  D3DERR_TEXTURE_GETSURF_FAILED
    0x6fb4b8,     # 0x887602da  D3DERR_MATRIX_CREATE_FAILED
    0x6fb498,     # 0x887602db  D3DERR_MATRIX_DESTROY_FAILED
    0x6fb478,     # 0x887602dc  D3DERR_MATRIX_SETDATA_FAILED
    0x6fb458,     # 0x887602dd  D3DERR_MATRIX_GETDATA_FAILED
    0x6fb438,     # 0x887602de  D3DERR_SETVIEWPORTDATA_FAILED
    0x6fb418,     # 0x887602df  D3DERR_INVALIDCURRENTVIEWPORT
    0x6fb3fc,     # 0x887602e0  D3DERR_INVALIDPRIMITIVETYPE
    0x6fb3e0,     # 0x887602e1  D3DERR_INVALIDVERTEXTYPE
    0x6fb3c8,     # 0x887602e2  D3DERR_TEXTURE_BADSIZE
    0x6fb3ac,     # 0x887602e3  D3DERR_INVALIDRAMPTEXTURE
    0x6fb38c,     # 0x887602e4  D3DERR_MATERIAL_CREATE_FAILED
    0x6fb36c,     # 0x887602e5  D3DERR_MATERIAL_DESTROY_FAILED
    0x6fb34c,     # 0x887602e6  D3DERR_MATERIAL_SETDATA_FAILED
    0x6fb32c,     # 0x887602e7  D3DERR_MATERIAL_GETDATA_FAILED
    0x6fb314,     # 0x887602e8  D3DERR_INVALIDPALETTE
    0x6fb2f4,     # 0x887602e9  D3DERR_ZBUFF_NEEDS_SYSTEMMEMORY
    0x6fb2d4,     # 0x887602ea  D3DERR_ZBUFF_NEEDS_VIDEOMEMORY
    0x6fb2b8,     # 0x887602eb  D3DERR_SURFACENOTINVIDMEM
    0,          # 0x887602ec  the default
    0,          # 0x887602ed  the default
    0x6fb2a0,     # 0x887602ee  D3DERR_LIGHT_SET_FAILED
    0x6fb288,     # 0x887602ef  D3DERR_LIGHTHASVIEWPORT
    0x6fb268,     # 0x887602f0  D3DERR_LIGHTNOTINTHISVIEWPORT
    0,          # 0x887602f1  the default
    0,          # 0x887602f2  the default
    0,          # 0x887602f3  the default
    0,          # 0x887602f4  the default
    0,          # 0x887602f5  the default
    0,          # 0x887602f6  the default
    0,          # 0x887602f7  the default
    0x6fb250,     # 0x887602f8  D3DERR_SCENE_IN_SCENE
    0x6fb234,     # 0x887602f9  D3DERR_SCENE_NOT_IN_SCENE
    0x6fb218,     # 0x887602fa  D3DERR_SCENE_BEGIN_FAILED
    0x6fb200,     # 0x887602fb  D3DERR_SCENE_END_FAILED
    0,          # 0x887602fc  the default
    0,          # 0x887602fd  the default
    0,          # 0x887602fe  the default
    0,          # 0x887602ff  the default
    0,          # 0x88760300  the default
    0,          # 0x88760301  the default
    0x6fb1f0,     # 0x88760302  D3DERR_INBEGIN
    0x6fb1dc,     # 0x88760303  D3DERR_NOTINBEGIN
    0x6fb1c8,     # 0x88760304  D3DERR_NOVIEWPORTS
    0x6fb1ac,     # 0x88760305  D3DERR_VIEWPORTDATANOTSET
    0x6fb190,     # 0x88760306  D3DERR_VIEWPORTHASNODEVICE
    0x6fb174,     # 0x88760307  D3DERR_NOCURRENTVIEWPORT
)
assert len(NAMES) == INDEX_LIMIT + 1, f"NAMES holds {len(NAMES)} slots"

# The same table read as case blocks: the 22 bytes each slot jumps to, 0 for
# the default slots. A block pushes four words and calls at +13, so the call
# leaves +18 on the stack.
BLOCKS = (
    0x6b39d4,     # 0x887602bc
    0x6b39ea,     # 0x887602bd
    0,          # 0x887602be  the default
    0,          # 0x887602bf  the default
    0,          # 0x887602c0  the default
    0x6b3a00,     # 0x887602c1
    0x6b3a16,     # 0x887602c2
    0x6b3a2c,     # 0x887602c3
    0,          # 0x887602c4  the default
    0,          # 0x887602c5  the default
    0x6b3a42,     # 0x887602c6
    0x6b3a58,     # 0x887602c7
    0x6b3a6e,     # 0x887602c8
    0x6b3a84,     # 0x887602c9
    0x6b3a9a,     # 0x887602ca
    0x6b3ab0,     # 0x887602cb
    0x6b3ac6,     # 0x887602cc
    0x6b3adc,     # 0x887602cd
    0,          # 0x887602ce  the default
    0,          # 0x887602cf  the default
    0x6b3af2,     # 0x887602d0
    0x6b3b08,     # 0x887602d1
    0x6b3b1e,     # 0x887602d2
    0x6b3b34,     # 0x887602d3
    0x6b3b4a,     # 0x887602d4
    0x6b3b60,     # 0x887602d5
    0x6b3b76,     # 0x887602d6
    0x6b3b8c,     # 0x887602d7
    0x6b3ba2,     # 0x887602d8
    0x6b3bb8,     # 0x887602d9
    0x6b3bce,     # 0x887602da
    0x6b3be4,     # 0x887602db
    0x6b3bfa,     # 0x887602dc
    0x6b3c10,     # 0x887602dd
    0x6b3c26,     # 0x887602de
    0x6b3c3c,     # 0x887602df
    0x6b3c52,     # 0x887602e0
    0x6b3c68,     # 0x887602e1
    0x6b3c7e,     # 0x887602e2
    0x6b3c94,     # 0x887602e3
    0x6b3caa,     # 0x887602e4
    0x6b3cc0,     # 0x887602e5
    0x6b3cd6,     # 0x887602e6
    0x6b3cec,     # 0x887602e7
    0x6b3d02,     # 0x887602e8
    0x6b3d18,     # 0x887602e9
    0x6b3d2e,     # 0x887602ea
    0x6b3d44,     # 0x887602eb
    0,          # 0x887602ec  the default
    0,          # 0x887602ed  the default
    0x6b3d5a,     # 0x887602ee
    0x6b3d70,     # 0x887602ef
    0x6b3d86,     # 0x887602f0
    0,          # 0x887602f1  the default
    0,          # 0x887602f2  the default
    0,          # 0x887602f3  the default
    0,          # 0x887602f4  the default
    0,          # 0x887602f5  the default
    0,          # 0x887602f6  the default
    0,          # 0x887602f7  the default
    0x6b3d9c,     # 0x887602f8
    0x6b3db2,     # 0x887602f9
    0x6b3dc8,     # 0x887602fa
    0x6b3dde,     # 0x887602fb
    0,          # 0x887602fc  the default
    0,          # 0x887602fd  the default
    0,          # 0x887602fe  the default
    0,          # 0x887602ff  the default
    0,          # 0x88760300  the default
    0,          # 0x88760301  the default
    0x6b3df4,     # 0x88760302
    0x6b3e0a,     # 0x88760303
    0x6b3e20,     # 0x88760304
    0x6b3e36,     # 0x88760305
    0x6b3e4c,     # 0x88760306
    0x6b3e62,     # 0x88760307
)
assert len(BLOCKS) == INDEX_LIMIT + 1, f"BLOCKS holds {len(BLOCKS)} slots"
ZERO_BLOCK = 0x6B3E78                # the block of the code 0 ("D3D_OK")


def incoming_of(seed):
    """Recognisable incoming registers: the seed in the low word of each."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x99990000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A byte pattern that a stray write shows up in."""
    return bytes(((seed >> (index % 24)) ^ (index * 7 + 3)) & 0xFF
                 for index in range(size))


def model(case, mutation):
    """The code, the context string and the seed in: the calls the entry makes
    and the state it leaves."""
    code, ctx, seed = case
    registers = dict(incoming_of(seed))
    registers["ecx"] = ctx                          # the two register arguments
    registers["edx"] = code
    calls = []
    below = bytearray(pattern(STACK_WINDOW, seed))
    above = bytearray(pattern(ABOVE_WIN, seed))
    # the entry's own return address sits at the foot of the upper window
    struct.pack_into("<I", above, 0, emu.RET_MAGIC)

    def finish(answer, esp, block=0, name=0, fmt=0):
        registers["eax"] = answer
        if mutation == "registers_clobbered":
            registers["ecx"] = 0
        if mutation == "above_written":
            above[0] = 0x7F
        if block:
            # the case block pushes EDX, the name, ECX and the format, then
            # the call leaves its return address on top
            for offset, value in ((-20, block + 18), (-16, fmt), (-12, ctx),
                                  (-8, name), (-4, code)):
                struct.pack_into("<I", below, STACK_WINDOW + offset,
                                 value & MASK)
        return {"calls": tuple(calls), "ended": "return",
                "registers": dict(registers), "esp": esp,
                "below": bytes(below), "above": bytes(above)}

    def default():
        """The tail jump to FUN_006b20e0: the entry's own return address is
        on top, so the hook sees ESP level with the entry."""
        delta = -20 if mutation == "tail_call_pushes" else 0
        if mutation == "default_is_ok":
            calls.append(("log", (FORMAT, ctx, OK_NAME, code, -20)))
        elif mutation != "default_tail_missing":
            calls.append(("default", (ctx, code, delta)))
        answer = 0 if mutation == "default_answer_is_zero" else DEFAULT_ANSWER
        esp = ENTRY_ESP if mutation == "final_esp_is_entry" else ENTRY_ESP + 4
        return finish(answer, esp)

    # TEST EDX,EDX sets the flags: the JG at 0x6b39b2 takes the signed
    # positive codes, the JZ at 0x6b39b8 the zero
    if mutation == "signed_test_is_unsigned":
        positive = code != 0
    else:
        positive = 0 < code < 0x80000000
    if positive:
        return default()

    if code == 0:
        if mutation == "zero_goes_to_default":
            return default()
        name = NAMES[0] if mutation == "ok_name_is_first" else OK_NAME
        block = ZERO_BLOCK
    else:
        index = (code + INDEX_BIAS) & MASK
        if mutation == "index_bias_off_by_one":
            index = (index + 1) & MASK
        limit = (INDEX_LIMIT - 1 if mutation == "index_limit_is_0x4a"
                 else INDEX_LIMIT)
        if index > limit:
            return default()
        name = NAMES[index]
        block = BLOCKS[index]
        if not name:
            return default()                       # a slot holding the default
    if mutation == "name_is_format":
        name = FORMAT

    fmt = 0x6FB16C if mutation == "format_is_other" else FORMAT
    passed_ctx = 0 if mutation == "ctx_not_passed" else ctx
    passed_code = 0 if mutation == "code_not_passed" else code
    if mutation == "log_args_swapped":
        calls.append(("log", (fmt, name, passed_ctx, passed_code, -20)))
    else:
        calls.append(("log", (fmt, passed_ctx, name, passed_code, -20)))
    if mutation == "stack_not_popped":
        calls[-1] = ("log", calls[-1][1][:4] + (-24,))
    answer = 0 if mutation == "log_answer_is_zero" else LOG_ANSWER
    esp = ENTRY_ESP if mutation == "final_esp_is_entry" else ENTRY_ESP + 4
    return finish(answer, esp, block=block, name=name, fmt=fmt)


MUTATIONS = ("zero_goes_to_default", "ok_name_is_first",
             "signed_test_is_unsigned", "index_bias_off_by_one",
             "index_limit_is_0x4a", "name_is_format", "format_is_other",
             "log_args_swapped", "code_not_passed", "ctx_not_passed",
             "log_answer_is_zero", "default_answer_is_zero", "default_is_ok",
             "default_tail_missing", "stack_not_popped", "tail_call_pushes",
             "final_esp_is_entry", "registers_clobbered", "above_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} "
                        f"want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if key == "calls":
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"record {index}: got={got[index]!r} "
                        f"want={want[index]!r}")
        return f"got={len(got)} records want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: "
                        f"got=0x{got[index]:02x} want=0x{want[index]:02x} "
                        f"(length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with log_printf and FUN_006b20e0 hooked and the two stack
    windows the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} "
                             f"body bytes the oracle rebuilds")
        self.calls = []
        machine.hook(LOG_PRINTF, self.on_log, 0)
        machine.hook(DEFAULT_TARGET, self.on_default, 0)

    def on_log(self, current):
        """log_printf: the format, the context, the name and the code, four
        stack words the caller cleans."""
        self.calls.append(("log", tuple(current.arg(index)
                                        for index in range(4))
                           + (current.mu.reg_read(UC_X86_REG_ESP) - ENTRY_ESP,)))
        return LOG_ANSWER

    def on_default(self, current):
        """FUN_006b20e0: reached by the tail jump, so the entry's return
        address is on top and the registers carry the call."""
        self.calls.append(("default", (
            current.mu.reg_read(UC_X86_REG_ECX),
            current.mu.reg_read(UC_X86_REG_EDX),
            current.mu.reg_read(UC_X86_REG_ESP) - ENTRY_ESP)))
        return DEFAULT_ANSWER

    def run(self, case):
        """The code, the context string and the seed in: the calls, the
        registers, the stack and the two windows out."""
        _code, _ctx, seed = case
        incoming = incoming_of(seed)
        machine = self.machine
        mu = machine.mu
        self.calls = []
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(ABOVE_WIN, seed))
        machine.call(FUNC, ecx=case[1], edx=case[0],
                     regs=dict((name, incoming[name])
                                for name in ENTRY_REGISTERS),
                     limit=CALL_LIMIT)
        return {"calls": tuple(self.calls), "ended": "return",
                "registers": dict((name, mu.reg_read(REGISTERS[name]))
                                   for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, ABOVE_WIN))}


def fixed_cases():
    """Ten shapes: the zero code, the first and the last table slot, the slot
    past the table, a positive code, the signed range edges and two mid
    cases with a context string of their own."""
    return [(0, 0x6FB77C, 101),
            (CODE_BASE, 0x6FB77C, 103),
            (CODE_BASE + INDEX_LIMIT, 0x6FB790, 107),
            (CODE_BASE + INDEX_LIMIT + 1, 0x6FB77C, 109),
            (1, 0x6FB7A4, 113),
            (0x7FFFFFFF, 0x6FB77C, 127),
            (0x80000000, 0x6FB7B8, 131),
            (CODE_BASE - 1, 0x6FB77C, 137),
            (CODE_BASE + 0x29, 0x6FB7CC, 139),
            (0x88760864, 0x6FB77C, 149)]


def random_case(rng):
    """A code: the zero, a table slot, a slot past the table, a positive code
    or a code outside the signed range, with a context string."""
    pick = rng.randrange(6)
    if pick == 0:
        code = 0
    elif pick == 1:
        code = CODE_BASE + rng.randrange(INDEX_LIMIT + 1)
    elif pick == 2:
        code = CODE_BASE + INDEX_LIMIT + 1 + rng.randrange(0x40)
    elif pick == 3:
        code = rng.randrange(1, 0x7FFFFFFF)
    elif pick == 4:
        code = 0x80000000 + rng.randrange(0x1000000)
    else:
        code = CODE_BASE - 1 - rng.randrange(0x1000000)
    ctx = rng.choice((0x6FB77C, 0x6FB790, 0x6FB7A4, 0x6FB7B8, 0x6FB7CC,
                      emu.HEAP + 0x410000, emu.HEAP + 0x411000))
    return (code, ctx, rng.randrange(1 << 24))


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
                return (f"case {number} FUN_{FUNC:08x} code={case[0]:#x} "
                        f"ctx={case[1]:#x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if want["ended"] == "return":
            eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
            if eip != emu.RET_MAGIC:
                return (f"case {number} FUN_{FUNC:08x} did not return: "
                        f"eip=0x{eip:08x}")
    return None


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