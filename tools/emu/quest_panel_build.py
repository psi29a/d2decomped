# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x5424f0 quest panel builder of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python quest_panel_build.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005424f0

`FUN_005424f0` (1210 bytes, 0x5424f0..0x5429aa) is the quest panel builder.
It takes one stack word, the quest record (one word at `[EBP + 8]`); the object
comes in ECX and is pre-set in EDI by the caller. The builder runs four entry
helpers (`FUN_00619730` on the stack buffer and the record, `FUN_0061a1b0` for
the room level id, `FUN_006427f0` for the act index, `FUN_00541d20` for the
record's quest lookup). When the lookup answers a node, its `+0xc` is the head
of a node chain; the builder walks that chain (each node's `+0x58` is the next)
after one more `FUN_0061a1b0` and, on a `0x6c` room level, `FUN_005b5210` (a
quest by id) which sets a flag the walk reads.

For each node the builder reads the node words (`+0`, `+4`, `+8`, `+0x14`,
`+0x18`, `+0x24`, `+0x28`, `+0x2c`, `+0x40`, `+0x44`, `+0x48`, `+0x54`) and the
`+0x18` flag bits pick a path: a `+0x14` bit `0x100` drops the room
(`FUN_00552f60`, `FUN_00554a30`, `FUN_0058f350`); a `+0x18` bit `0x400` with
`0x100` or the `+0x18` bit `0x80` marks the node done (the walk tail);
otherwise a
kind from the `+0x18` bits `0x20` and `0x1` reaches one of the panel helpers
(`FUN_005a46e0`, `FUN_005a4440`, `FUN_005b30e0`) and the builder lays the panel
out (`FUN_0058f4d0`, `FUN_00627260` three times, `FUN_005b0e00`, `FUN_00541e20`,
`FUN_005a0120`, `FUN_005543b0`, `FUN_0061a1b0`, `FUN_00547ed0`). The walk tail
runs `FUN_00666130` on a `+0x24` node word and `FUN_0040b480` on the record. A
`+0x18` bit `0x400` with a computed kind that is neither 1 nor 2 reaches the
internal-error path (`PUSH 0x691`, `FUN_00408090`, `FUN_00408a60` with
`&DAT_006cc837`, the call site `0x54288e` and `FUN_00681e09(-1)`,
runtime-support.md "The internal-error path"); the working path avoids it. The
builder answers what it answers.

Provenance: disassembled 2026-12-12 with Ghidra headless
(`Disasm 0x5424f0 0x5429b0`), one caller `FUN_00542b40`; the room-table global
at `[0x744304]` points at `0x96bc30`, which the oracle points at a HEAP table.

    005424f0  PUSH EBP
    005424f1  MOV EBP,ESP
    005424f3  SUB ESP,0x54
    005424f6  PUSH EBX
    005424f7  PUSH ESI
    005424f8  MOV ESI,dword ptr [EBP + 0x8]
    005424fb  LEA EAX,[EBP + -0x54]
    005424fe  PUSH EAX
    005424ff  PUSH ESI
    00542500  CALL 0x00619730
    00542505  PUSH ESI
    00542506  CALL 0x0061a1b0
    0054250b  PUSH EAX
    0054250c  CALL 0x006427f0
    00542511  MOV ECX,dword ptr [EBP + -0x50]
    00542514  MOV EBX,dword ptr [EBP + -0x54]
    00542517  PUSH 0x0
    00542519  MOVZX EAX,AL
    0054251c  PUSH ECX
    0054251d  PUSH EAX
    0054251e  PUSH EDI
    0054251f  CALL 0x00541d20
    00542524  TEST EAX,EAX
    00542526  JZ 0x00542553
    00542528  MOV EBX,dword ptr [EAX + 0xc]
    0054252b  PUSH ESI
    0054252c  MOV dword ptr [EBP + -0x18],0x0
    00542533  CALL 0x0061a1b0
    00542538  CMP EAX,0x6c
    0054253b  JNZ 0x0054254f
    0054253d  MOV ECX,EDI
    0054253f  CALL 0x005b5210
    00542544  TEST EAX,EAX
    00542546  JZ 0x0054254f
    00542548  MOV dword ptr [EBP + -0x18],0x1
    0054254f  TEST EBX,EBX
    00542551  JNZ 0x00542563
    00542553  POP ESI
    00542554  POP EBX
    00542555  MOV ESP,EBP
    00542557  POP EBP
    00542558  RET 0x4
    00542560  MOV EBX,dword ptr [EBP + -0x1c]
    00542563  MOV EDX,dword ptr [EBX + 0x58]
    00542566  MOV EAX,dword ptr [EBX]
    00542568  MOV ECX,dword ptr [EBX + 0x8]
    0054256b  MOV dword ptr [EBP + -0x1c],EDX
    0054256e  MOV EDX,dword ptr [EBX + 0x4]
    00542571  MOV dword ptr [EBP + -0x8],EAX
    00542574  MOV EAX,dword ptr [EBX + 0x18]
    00542577  TEST AL,0x4
    00542579  MOV dword ptr [EBP + -0xc],EDX
    0054257c  MOV EDX,0x1
    00542581  MOV dword ptr [EBP + -0x14],ECX
    00542584  MOV dword ptr [EBP + -0x10],EDX
    00542587  MOV dword ptr [EBP + -0x20],EAX
    0054258a  JZ 0x00542595
    0054258c  MOV dword ptr [EBP + -0x10],0xc
    00542593  JMP 0x005425a7
    00542595  CMP dword ptr [EBP + -0x18],0x0
    00542599  JZ 0x005425a7
    0054259b  CMP ECX,0xf3
    005425a1  JNZ 0x00542959
    005425a7  XOR ESI,ESI
    005425a9  TEST dword ptr [EBX + 0x14],0x100
    005425b0  JZ 0x005425e5
    005425b2  MOV EAX,dword ptr [EBX + 0xc]
    005425b5  PUSH EAX
    005425b6  MOV ECX,EDI
    005425b8  CALL 0x00552f60
    005425bd  TEST EAX,EAX
    005425bf  JZ 0x005425d6
    005425c1  MOV ECX,dword ptr [EBP + -0xc]
    005425c4  MOV EDX,dword ptr [EBP + -0x8]
    005425c7  PUSH ECX
    005425c8  MOV ECX,dword ptr [EBP + 0x8]
    005425cb  PUSH EDX
    005425cc  PUSH ECX
    005425cd  MOV EDX,EAX
    005425cf  MOV ECX,EDI
    005425d1  CALL 0x00554a30
    005425d6  MOV EDX,dword ptr [EBX + 0x20]
    005425d9  MOV ECX,EDI
    005425db  CALL 0x0058f350
    005425e0  JMP 0x00542959
    005425e5  TEST AL,0x40
    005425e7  MOV dword ptr [EBP + -0x4],0x62
    005425ee  JZ 0x005425f7
    005425f0  MOV dword ptr [EBP + -0x4],0x6a
    005425f7  TEST EAX,0x400
    005425fc  JZ 0x00542611
    005425fe  TEST EAX,0x100
    00542603  JNZ 0x00542959
    00542609  TEST AL,AL
    0054260b  JS 0x00542959
    00542611  TEST ECX,ECX
    00542613  JL 0x00542633
    00542615  MOV EDX,dword ptr [0x00744304]
    0054261b  CMP ECX,dword ptr [EDX + 0xa80]
    00542621  JGE 0x00542633
    00542623  MOV EAX,ECX
    00542625  IMUL EAX,EAX,0x1a8
    0054262b  ADD EAX,dword ptr [EDX + 0xa78]
    00542631  JMP 0x00542635
    00542633  XOR EAX,EAX
    00542635  MOV DL,byte ptr [0x006ce280]
    0054263b  TEST byte ptr [EAX + 0xd],DL
    0054263e  JZ 0x00542647
    00542640  OR dword ptr [EBP + -0x4],0x80
    00542647  MOV DL,byte ptr [EBP + -0x20]
    0054264a  XOR EAX,EAX
    0054264c  TEST DL,0x1
    0054264f  JZ 0x00542656
    00542651  MOV EAX,0x1
    00542656  TEST DL,0x20
    00542659  JZ 0x00542660
    0054265b  MOV EAX,0x2
    00542660  SUB EAX,0x0
    00542663  JZ 0x005426cd
    00542665  SUB EAX,0x1
    00542668  JZ 0x00542693
    0054266a  SUB EAX,0x1
    0054266d  JNZ 0x005427b8
    00542673  MOV EDX,dword ptr [EBX + 0xc]
    00542676  LEA EAX,[EBX + 0x32]
    00542679  PUSH EAX
    0054267a  MOV EAX,dword ptr [EBP + -0xc]
    0054267d  PUSH EDX
    0054267e  MOV EDX,dword ptr [EBP + 0x8]
    00542681  PUSH ECX
    00542682  MOV ECX,dword ptr [EBP + -0x8]
    00542685  PUSH EAX
    00542686  PUSH ECX
    00542687  MOV ECX,EDI
    00542689  CALL 0x005a46e0
    0054268e  JMP 0x005427b6
    00542693  MOV EAX,dword ptr [EBX + 0x18]
    00542696  LEA EDX,[EBX + 0x32]
    00542699  PUSH EDX
    0054269a  MOVZX EDX,word ptr [EBX + 0x3c]
    0054269e  PUSH EDX
    0054269f  MOV EDX,EAX
    005426a1  AND EDX,0x800
    005426a7  PUSH EDX
    005426a8  MOV EDX,dword ptr [EBX + 0xc]
    005426ab  AND EAX,0x2
    005426ae  PUSH EAX
    005426af  MOVZX EAX,word ptr [EBX + 0x30]
    005426b3  PUSH EAX
    005426b4  MOV EAX,dword ptr [EBP + -0xc]
    005426b7  PUSH EDX
    005426b8  MOV EDX,dword ptr [EBP + 0x8]
    005426bb  PUSH ECX
    005426bc  MOV ECX,dword ptr [EBP + -0x8]
    005426bf  PUSH EAX
    005426c0  PUSH ECX
    005426c1  MOV ECX,EDI
    005426c3  CALL 0x005a4440
    005426c8  JMP 0x005427b6
    005426cd  MOV EDX,dword ptr [EBP + -0x4]
    005426d0  MOV EAX,dword ptr [EBX + 0xc]
    005426d3  PUSH EDX
    005426d4  MOV EDX,dword ptr [EBP + -0x10]
    005426d7  PUSH -0x1
    005426d9  PUSH EAX
    005426da  MOV EAX,dword ptr [EBP + -0xc]
    005426dd  PUSH EDX
    005426de  MOV EDX,dword ptr [EBP + 0x8]
    005426e1  PUSH ECX
    005426e2  MOV ECX,dword ptr [EBP + -0x8]
    005426e5  PUSH EAX
    005426e6  PUSH ECX
    005426e7  MOV ECX,EDI
    005426e9  CALL 0x005b30e0
    005426ee  MOV ESI,EAX
    005426f0  TEST ESI,ESI
    005426f2  JNZ 0x005427b8
    005426f8  MOV EDX,dword ptr [EBP + -0x4]
    005426fb  MOV EAX,dword ptr [EBX + 0xc]
    005426fe  MOV ECX,dword ptr [EBP + -0x10]
    00542701  PUSH EDX
    00542702  MOV EDX,dword ptr [EBP + -0x14]
    00542705  PUSH 0x5
    00542707  PUSH EAX
    00542708  MOV EAX,dword ptr [EBP + -0xc]
    0054270b  PUSH ECX
    0054270c  MOV ECX,dword ptr [EBP + -0x8]
    0054270f  PUSH EDX
    00542710  MOV EDX,dword ptr [EBP + 0x8]
    00542713  PUSH EAX
    00542714  PUSH ECX
    00542715  MOV ECX,EDI
    00542717  CALL 0x005b30e0
    0054271c  MOV ESI,EAX
    0054271e  TEST ESI,ESI
    00542720  JNZ 0x005427b8
    00542726  MOV ECX,dword ptr [EBP + -0x14]
    00542729  PUSH EAX
    0054272a  LEA EDX,[EBP + -0x24]
    0054272d  PUSH EDX
    0054272e  MOV EDX,dword ptr [EBP + 0x8]
    00542731  LEA EAX,[EBP + -0x28]
    00542734  PUSH EAX
    00542735  PUSH ECX
    00542736  PUSH ESI
    00542737  MOV ECX,EDI
    00542739  CALL 0x0054dc40
    0054273e  TEST EAX,EAX
    00542740  JZ 0x0054276c
    00542742  MOV EDX,dword ptr [EBP + -0x4]
    00542745  MOV EAX,dword ptr [EBX + 0xc]
    00542748  MOV ECX,dword ptr [EBP + -0x10]
    0054274b  PUSH EDX
    0054274c  MOV EDX,dword ptr [EBP + -0x14]
    0054274f  PUSH -0x1
    00542751  PUSH EAX
    00542752  MOV EAX,dword ptr [EBP + -0x24]
    00542755  PUSH ECX
    00542756  MOV ECX,dword ptr [EBP + -0x28]
    00542759  PUSH EDX
    0054275a  MOV EDX,dword ptr [EBP + 0x8]
    0054275d  PUSH EAX
    0054275e  PUSH ECX
    0054275f  MOV ECX,EDI
    00542761  CALL 0x005b30e0
    00542766  MOV ESI,EAX
    00542768  TEST ESI,ESI
    0054276a  JNZ 0x005427b8
    0054276c  MOV EDX,dword ptr [EBP + -0x8]
    0054276f  MOV EAX,dword ptr [EBP + -0xc]
    00542772  LEA ECX,[EBP + -0x2c]
    00542775  PUSH ECX
    00542776  MOV ECX,dword ptr [EBP + 0x8]
    00542779  PUSH 0x3c01
    0054277e  MOV dword ptr [EBP + -0x34],EDX
    00542781  PUSH 0x1
    00542783  LEA EDX,[EBP + -0x34]
    00542786  MOV dword ptr [EBP + -0x30],EAX
    00542789  CALL 0x0064e840
    0054278e  MOV EDX,dword ptr [EBP + -0x2c]
    00542791  TEST EDX,EDX
    00542793  JZ 0x005427b8
    00542795  MOV EAX,dword ptr [EBP + -0x4]
    00542798  MOV ECX,dword ptr [EBX + 0xc]
    0054279b  PUSH EAX
    0054279c  MOV EAX,dword ptr [EBP + -0x10]
    0054279f  PUSH -0x1
    005427a1  PUSH ECX
    005427a2  MOV ECX,dword ptr [EBP + -0x14]
    005427a5  PUSH EAX
    005427a6  MOV EAX,dword ptr [EBP + -0x30]
    005427a9  PUSH ECX
    005427aa  MOV ECX,dword ptr [EBP + -0x34]
    005427ad  PUSH EAX
    005427ae  PUSH ECX
    005427af  MOV ECX,EDI
    005427b1  CALL 0x005b30e0
    005427b6  MOV ESI,EAX
    005427b8  MOV EAX,dword ptr [EBX + 0x18]
    005427bb  TEST EAX,0x100
    005427c0  MOV dword ptr [EBP + -0xc],0x0
    005427c7  JZ 0x005427d0
    005427c9  MOV dword ptr [EBP + -0xc],0x2
    005427d0  TEST AL,AL
    005427d2  JNS 0x005427db
    005427d4  MOV dword ptr [EBP + -0xc],0x1
    005427db  TEST ESI,ESI
    005427dd  MOV EDX,dword ptr [EBX + 0x20]
    005427e0  JZ 0x0054291e
    005427e6  PUSH EDX
    005427e7  MOV EDX,dword ptr [EBX + 0x1c]
    005427ea  MOV ECX,EAX
    005427ec  AND ECX,0x10
    005427ef  PUSH ECX
    005427f0  AND EAX,0x8
    005427f3  PUSH EAX
    005427f4  PUSH 0x1
    005427f6  PUSH EDX
    005427f7  MOV EDX,ESI
    005427f9  MOV ECX,EDI
    005427fb  CALL 0x0058f4d0
    00542800  MOV EAX,dword ptr [EBX + 0x40]
    00542803  PUSH 0x0
    00542805  PUSH EAX
    00542806  PUSH 0xd
    00542808  PUSH ESI
    00542809  CALL 0x00627260
    0054280e  MOV ECX,dword ptr [EDI + 0xa8]
    00542814  SUB ECX,dword ptr [EBX + 0x54]
    00542817  PUSH 0x0
    00542819  CMP ECX,0x1d4c
    0054281f  JC 0x00542835
    00542821  MOV EDX,dword ptr [EBX + 0x44]
    00542824  PUSH EDX
    00542825  PUSH 0x7
    00542827  PUSH ESI
    00542828  CALL 0x00627260
    0054282d  MOV EAX,dword ptr [EBX + 0x44]
    00542830  PUSH 0x0
    00542832  PUSH EAX
    00542833  JMP 0x00542847
    00542835  MOV ECX,dword ptr [EBX + 0x44]
    00542838  PUSH ECX
    00542839  PUSH 0x7
    0054283b  PUSH ESI
    0054283c  CALL 0x00627260
    00542841  MOV EDX,dword ptr [EBX + 0x48]
    00542844  PUSH 0x0
    00542846  PUSH EDX
    00542847  PUSH 0x6
    00542849  PUSH ESI
    0054284a  CALL 0x00627260
    0054284f  CMP dword ptr [ESI],0x1
    00542852  JNZ 0x00542860
    00542854  MOV EAX,dword ptr [ESI + 0x14]
    00542857  TEST EAX,EAX
    00542859  JZ 0x00542860
    0054285b  MOV EAX,dword ptr [EAX + 0x28]
    0054285e  JMP 0x00542862
    00542860  XOR EAX,EAX
    00542862  MOV ECX,dword ptr [EBX + 0x28]
    00542865  PUSH ECX
    00542866  PUSH EAX
    00542867  MOV EDX,ESI
    00542869  MOV ECX,EDI
    0054286b  CALL 0x005b0e00
    00542870  PUSH EDI
    00542871  CALL 0x00541e20
    00542876  TEST dword ptr [EBX + 0x18],0x400
    0054287d  JZ 0x005428a1
    0054287f  MOV EAX,dword ptr [EBP + -0xc]
    00542882  CMP EAX,0x2
    00542885  JNZ 0x0054288b
    00542887  PUSH 0x8
    00542889  JMP 0x00542896
    0054288b  CMP EAX,0x1
    0054288e  JNZ 0x00542990
    00542894  PUSH 0x9
    00542896  PUSH 0x0
    00542898  MOV EDX,ESI
    0054289a  MOV ECX,EDI
    0054289c  CALL 0x005b1990
    005428a1  LEA EDX,[EBX + 0x32]
    005428a4  MOV ECX,ESI
    005428a6  MOV dword ptr [EBP + -0x14],EDX
    005428a9  CALL 0x005a0120
    005428ae  TEST EAX,EAX
    005428b0  MOV dword ptr [EBP + -0x8],EAX
    005428b3  JZ 0x005428ed
    005428b5  MOV dword ptr [EBP + -0x4],0x9
    005428bc  LEA ESP,[ESP]
    005428c0  MOV ECX,dword ptr [EBP + -0x14]
    005428c3  MOV CL,byte ptr [ECX]
    005428c5  CMP byte ptr [EAX],CL
    005428c7  JZ 0x005428db
    005428c9  MOVZX EDX,CL
    005428cc  PUSH 0x0
    005428ce  PUSH EDX
    005428cf  MOV EDX,ESI
    005428d1  MOV ECX,EDI
    005428d3  CALL 0x005a4850
    005428d8  MOV EAX,dword ptr [EBP + -0x8]
    005428db  MOV ECX,0x1
    005428e0  ADD dword ptr [EBP + -0x14],ECX
    005428e3  ADD EAX,ECX
    005428e5  SUB dword ptr [EBP + -0x4],ECX
    005428e8  MOV dword ptr [EBP + -0x8],EAX
    005428eb  JNZ 0x005428c0
    005428ed  MOV DL,byte ptr [EBP + -0xc]
    005428f0  PUSH 0x1
    005428f2  MOV ECX,ESI
    005428f4  CALL 0x005543b0
    005428f9  MOV EAX,0x200
    005428fe  TEST dword ptr [EBX + 0x14],EAX
    00542901  JZ 0x00542909
    00542903  OR dword ptr [ESI + 0xc8],EAX
    00542909  MOV EAX,dword ptr [EBX + 0x10]
    0054290c  AND EAX,0x20000
    00542911  OR EAX,0x3000000
    00542916  OR dword ptr [ESI + 0xc4],EAX
    0054291c  JMP 0x00542925
    0054291e  MOV ECX,EDI
    00542920  CALL 0x0058f350
    00542925  MOV EDX,dword ptr [EBP + 0x8]
    00542928  MOV ECX,dword ptr [EBX + 0x2c]
    0054292b  PUSH EDX
    0054292c  MOV dword ptr [EBP + -0x20],ECX
    0054292f  CALL 0x0061a1b0
    00542934  MOV ECX,dword ptr [EBX + 0x18]
    00542937  AND ECX,0x40
    0054293a  XOR EDX,EDX
    0054293c  CMP dword ptr [EBP + -0x10],0xc
    00542940  PUSH ESI
    00542941  SETZ DL
    00542944  PUSH ECX
    00542945  MOV ECX,dword ptr [EBP + -0xc]
    00542948  PUSH EDX
    00542949  MOV EDX,dword ptr [EBP + -0x20]
    0054294c  PUSH ECX
    0054294d  PUSH EAX
    0054294e  LEA ECX,[EDI + 0xf0]
    00542954  CALL 0x00547ed0
    00542959  MOV EDX,dword ptr [EBX + 0x24]
    0054295c  TEST EDX,EDX
    0054295e  JZ 0x00542968
    00542960  MOV ECX,dword ptr [EDI + 0x1c]
    00542963  CALL 0x00666130
    00542968  MOV ECX,dword ptr [EDI + 0x1c]
    0054296b  PUSH 0x0
    0054296d  PUSH 0x8c
    00542972  PUSH 0x6e0bc8
    00542977  MOV EDX,EBX
    00542979  CALL 0x0040b480
    0054297e  CMP dword ptr [EBP + -0x1c],0x0
    00542982  JNZ 0x00542560
    00542988  POP ESI
    00542989  POP EBX
    0054298a  MOV ESP,EBP
    0054298c  POP EBP
    0054298d  RET 0x4
    00542990  PUSH 0x691
    00542995  CALL 0x00408090
    0054299a  PUSH EAX
    0054299b  PUSH 0x6cc837
    005429a0  CALL 0x00408a60
    005429a5  ADD ESP,0xc
    005429a8  PUSH -0x1
    005429aa  CALL 0x00681e09
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import emu
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_ESI, UC_X86_REG_EDI,
                               UC_X86_REG_EBP, UC_X86_REG_ESP, UC_X86_REG_EIP)

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5424F0
END = 0x5429AA
NAME = "quest_panel_build"

STOCK = bytes.fromhex(
    "558bec83ec545356"
    "8b75088d45ac5056"
    "e82b720d0056e8a5"
    "7c0d0050e8df0210"
    "008b4db08b5dac6a"
    "000fb6c0515057e8"
    "fcf7ffff85c0742b"
    "8b580c56c745e800"
    "000000e8787c0d00"
    "83f86c75128bcfe8"
    "cc2c070085c07407"
    "c745e80100000085"
    "db75105e5b8be55d"
    "c20400eb038d4900"
    "8b5de48b53588b03"
    "8b4b088955e48b53"
    "048945f88b4318a8"
    "048955f4ba010000"
    "00894dec8955f089"
    "45e07409c745f00c"
    "000000eb12837de8"
    "00740c81f9f30000"
    "000f85b203000033"
    "f6f7431400010000"
    "74338b430c508bcf"
    "e8a309010085c074"
    "158b4df48b55f851"
    "8b4d0852518bd08b"
    "cfe85a2401008b53"
    "208bcfe870cd0400"
    "e974030000a840c7"
    "45fc620000007407"
    "c745fc6a000000a9"
    "000400007413a900"
    "0100000f85500300"
    "0084c00f88480300"
    "0085c97c1e8b1504"
    "4374003b8a800a00"
    "007d108bc169c0a8"
    "0100000382780a00"
    "00eb0233c08a1580"
    "e26c0084500d7407"
    "814dfc800000008a"
    "55e033c0f6c20174"
    "05b801000000f6c2"
    "207405b802000000"
    "83e800746883e801"
    "742983e8010f8545"
    "0100008b530c8d43"
    "32508b45f4528b55"
    "08518b4df850518b"
    "cfe852200600e923"
    "0100008b43188d53"
    "32520fb7533c528b"
    "d081e20008000052"
    "8b530c83e002500f"
    "b74330508b45f452"
    "8b5508518b4df850"
    "518bcfe8781d0600"
    "e9e90000008b55fc"
    "8b430c528b55f06a"
    "ff508b45f4528b55"
    "08518b4df850518b"
    "cfe8f20907008bf0"
    "85f60f85c0000000"
    "8b55fc8b430c8b4d"
    "f0528b55ec6a0550"
    "8b45f4518b4df852"
    "8b550850518bcfe8"
    "c40907008bf085f6"
    "0f85920000008b4d"
    "ec508d55dc528b55"
    "088d45d85051568b"
    "cfe802b5000085c0"
    "742a8b55fc8b430c"
    "8b4df0528b55ec6a"
    "ff508b45dc518b4d"
    "d8528b550850518b"
    "cfe87a0907008bf0"
    "85f6754c8b55f88b"
    "45f48d4dd4518b4d"
    "0868013c00008955"
    "cc6a018d55cc8945"
    "d0e8b2c010008b55"
    "d485d274238b45fc"
    "8b4b0c508b45f06a"
    "ff518b4dec508b45"
    "d0518b4dcc50518b"
    "cfe82a0907008bf0"
    "8b4318a900010000"
    "c745f40000000074"
    "07c745f402000000"
    "84c07907c745f401"
    "00000085f68b5320"
    "0f8438010000528b"
    "531c8bc883e11051"
    "83e008506a01528b"
    "d68bcfe8d0cc0400"
    "8b43406a00506a0d"
    "56e8524a0e008b8f"
    "a80000002b4b546a"
    "0081f94c1d000072"
    "148b5344526a0756"
    "e8334a0e008b4344"
    "6a0050eb128b4b44"
    "516a0756e81f4a0e"
    "008b53486a00526a"
    "0656e8114a0e0083"
    "3e01750c8b461485"
    "c074058b4028eb02"
    "33c08b4b2851508b"
    "d68bcfe890e50600"
    "57e8aaf5fffff743"
    "180004000074228b"
    "45f483f80275046a"
    "08eb0b83f8010f85"
    "fc0000006a096a00"
    "8bd68bcfe8eff006"
    "008d53328bce8955"
    "ece872d8050085c0"
    "8945f87438c745fc"
    "090000008d642400"
    "8b4dec8a09380874"
    "120fb6d16a00528b"
    "d68bcfe8781f0600"
    "8b45f8b901000000"
    "014dec03c1294dfc"
    "8945f875d38a55f4"
    "6a018bcee8b71a01"
    "00b8000200008543"
    "1474060986c80000"
    "008b431025000002"
    "000d000000030986"
    "c4000000eb078bcf"
    "e82bca04008b5508"
    "8b4b2c52894de0e8"
    "7c780d008b4b1883"
    "e14033d2837df00c"
    "560f94c2518b4df4"
    "528b55e051508d8f"
    "f0000000e8775500"
    "008b532485d27408"
    "8b4f1ce8c8371200"
    "8b4f1c6a00688c00"
    "000068c80b6e008b"
    "d3e8028becff837d"
    "e4000f85d8fbffff"
    "5e5b8be55dc20400"
    "6891060000e8f656"
    "ecff506837c86c00"
    "e8bb60ecff83c40c"
    "6aff"
)
assert len(STOCK) == END - FUNC, (len(STOCK), END - FUNC)

# The game callees the builder runs, hooked so the oracle stays inside this
# function. Each returns a deterministic answer; the model records the call.
# nstack is the number of stack words the call site pushes (the callee's RET n).
BUF_INIT = 0x619730          # the stack buffer's first word (2 stack words)
ROOM_LEVEL = 0x61A1B0        # room_level_id, the current room's level id (1)
ACT_INDEX = 0x6427F0         # level_act_index (1)
QUEST_LOOKUP = 0x541D20      # the record's quest lookup, answers a node or 0 (4)
QUEST_BY_ID = 0x5B5210       # a quest by its id, on the 0x6c room check (0)
ROOM_DROP = 0x552F60         # the +0xc room drop, the +0x14 0x100 path (1)
ROOM_LINK = 0x554A30         # the room link after a non-null room drop (3)
LIST_DROP = 0x58F350         # drop the list head (0 stack words)
PANEL_A = 0x5A46E0           # the kind-2 panel builder (5)
PANEL_B = 0x5A4440           # the kind-1 panel builder (9)
PANEL_C = 0x5B30E0           # the generic panel builder, four call sites (7)
PANEL_D = 0x54DC40           # the panel's sub-builder, on a null kind (5)
PANEL_E = 0x64E840           # the panel's string builder (3)
LAYOUT = 0x58F4D0            # the panel layout (5)
LAYOUT_ITEM = 0x627260       # one layout item, three call sites (4)
PANEL_TAIL = 0x5B0E00        # the panel tail (2)
PANEL_FLAG = 0x541E20        # the panel flag setter (1)
NAME_FIND = 0x5A0120         # the name string find, answers 0 (0)
NAME_SET = 0x5A4850          # the name string set, on a find hit (2)
PANEL_DONE = 0x5543B0        # the panel done marker (1)
PANEL_FINAL = 0x547ED0       # the final panel assembly (5)
NODE_FREE = 0x666130         # free the node's +0x1c child, on +0x24 (0)
RECORD_FREE = 0x40B480       # the record's +0x8c free, the walk tail (3)
ASSERT_CALLER = 0x408090     # the internal-error path's caller stamp (1)
ASSERT_FORMAT = 0x408A60     # the internal-error path's format (2)
ASSERT_TRAP = 0x681E09       # the internal-error path's exit (1)

# The answers the hooks give. Distinct values so a wrong call order shows.
ANS = {
    BUF_INIT: 0x11110000, ROOM_LEVEL: 0x6C, ACT_INDEX: 0x22220000,
    QUEST_LOOKUP: 0x33330000, QUEST_BY_ID: 0x44440000, PANEL_A: 0x55550000,
    PANEL_B: 0x55550000, PANEL_C: 0x55550000, PANEL_D: 0x55550000,
    PANEL_E: 0x55550000, LAYOUT: 0x66660000, LAYOUT_ITEM: 0x77770000,
    PANEL_TAIL: 0x88880000, PANEL_FLAG: 0x99990000, NAME_FIND: 0,
    NAME_SET: 0xBBBB0000, PANEL_DONE: 0xCCCC0000, PANEL_FINAL: 0xDDDD0000,
    NODE_FREE: 0xEEEE0000, LIST_DROP: 0x12120000, ROOM_DROP: 0x23230000,
    ROOM_LINK: 0x34340000, RECORD_FREE: 0x45450000,
}

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4          # the entry's own return address slot
STACK_WINDOW = 0x40              # the frame the case seeds below the entry
MASK = 0xFFFFFFFF

# The room table the builder indexes by the node's +0x8: a base in HEAP and a
# row count, so a valid index reads a mapped byte at +0xd of its row.
TABLE_BASE = emu.HEAP + 0x800000
TABLE_ROWS = 0x1000

REGISTERS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX,
             "ecx": UC_X86_REG_ECX, "edx": UC_X86_REG_EDX,
             "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP}


def object_address(seed):
    """The object block a seed picks (the caller passes it in ECX and pre-sets
    EDI to it)."""
    rng = random.Random(seed)
    return emu.HEAP + 0x500000 + (rng.randrange(1 << 12) * 0x10)


def incoming_of(seed):
    """The incoming register values a seed picks (the object in ECX and EDI,
    the scratch registers the builder reads)."""
    obj = object_address(seed)
    return {"eax": 0, "ebx": 0, "ecx": obj, "edx": 0,
            "esi": 0, "edi": obj, "ebp": 0}


ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")


# The case builds a node list in HEAP. A node is 0x58 bytes of fields the
# builder reads; +0x58 is the next node. The model and the rig share one layout
# so the addresses line up.
NODE_SIZE = 0x58
NODE_FIELDS = (0x0, 0x4, 0x8, 0xc, 0x10, 0x14, 0x18, 0x1c, 0x20, 0x24, 0x28,
               0x2c, 0x30, 0x3c, 0x40, 0x44, 0x48, 0x54)


def model(case, mutation):
    """The record, the node chain and the seed in: the sequence of hooked
    callees the builder runs. The model walks the node chain the same way the
    disassembly does."""
    _record, nodes, lookup_node, _seed = case
    names = []

    def nf(addr, off):
        return nodes[addr].get(off, 0) if addr else 0

    # --- the entry (0x5424f0..0x54251f) ----------------------------------
    if mutation != "buf_init_skipped":
        names.append("buf_init")
    names.append("room_level")
    names.append("act_index")
    names.append("quest_lookup")
    if mutation == "quest_lookup_zero":
        return finish(names, 0)
    if not lookup_node:
        return finish(names, 0)
    # EBX = [lookup + 0xc]; ROOM_LEVEL() again; the 0x6c room check
    ebx = nf(lookup_node, 0xC)
    names.append("room_level")
    flag18 = 0
    if ANS[ROOM_LEVEL] == 0x6C:
        if mutation != "quest_by_id_skipped":
            names.append("quest_by_id")
        if ANS[QUEST_BY_ID]:
            flag18 = 1
    if not ebx:
        return finish(names, 0)

    # --- the walk over the node chain (0x542563..0x542982) ---------------
    cur = ebx
    guard = 0
    while cur and guard < 64:
        guard += 1
        nxt = nf(cur, 0x58)
        w8 = nf(cur, 0x8)
        w18 = nf(cur, 0x18)
        w14 = nf(cur, 0x14)
        w24 = nf(cur, 0x24)
        # 0x54258a: (w18 & 0x4) set -> the dispatch; else flag18 set and
        # w8 != 0xf3 -> the walk tail (no panel)
        skipped = (not (w18 & 0x4)) and flag18 and w8 != 0xF3
        if mutation == "loop_skip_ignored":
            skipped = False
        if not skipped:
            if w14 & 0x100:
                # the +0x14 0x100 path: ROOM_DROP then ROOM_LINK then LIST_DROP
                if mutation != "room_drop_skipped":
                    names.append("room_drop")
                    if ANS[ROOM_DROP]:
                        names.append("room_link")
                    names.append("list_drop")
            elif w18 & 0x400:
                # 0x5425fe/0x54260b: the done check on +0x100 and on the low
                # byte's sign bit (0x80)
                done_100 = bool(w18 & 0x100)
                done_neg = bool(w18 & 0x80)
                if mutation == "done_flag_ignored":
                    done_100 = False
                if mutation == "negative_flag_ignored":
                    done_neg = False
                if not (done_100 or done_neg):
                    build_panel(names, cur, w18, mutation)
            else:
                build_panel(names, cur, w18, mutation)
        # the walk tail (0x542959): node_free when +0x24 is set, record_free
        if w24:
            if mutation != "node_free_skipped":
                names.append("node_free")
        names.append("record_free")
        cur = nxt

    return finish(names, 0)


def build_panel(names, cur, w18, mutation=None):
    """The panel build for one node: the helper the kind dispatch reaches, then
    the layout and tail sequence the panel path runs."""
    kind_a = bool(w18 & 0x20)
    kind_b = bool(w18 & 0x1)
    if mutation == "panel_kind_a_is_c":
        kind_a = False
    if mutation == "panel_kind_b_is_c":
        kind_b = False
    if kind_a:
        names.append("panel_a")
    elif kind_b:
        names.append("panel_b")
    else:
        names.append("panel_c")
    # 0x5427fb: LAYOUT, then three LAYOUT_ITEM, then the tail and flag setters
    names.append("layout")
    items = 2 if mutation == "layout_item_count" else 3
    for _ in range(items):
        names.append("layout_item")
    if mutation != "panel_tail_skipped":
        names.append("panel_tail")
    names.append("panel_flag")
    # 0x5428a9: NAME_FIND answers 0, so the name-copy loop is skipped
    names.append("name_find")
    names.append("panel_done")
    names.append("room_level")
    names.append("panel_final")


def finish(names, answer):
    """The observable the rig compares: the callee-name sequence."""
    return {"names": tuple(names), "ended": "return"}


HOOKED = {
    BUF_INIT: ("buf_init", 2), ROOM_LEVEL: ("room_level", 1),
    ACT_INDEX: ("act_index", 1), QUEST_LOOKUP: ("quest_lookup", 4),
    QUEST_BY_ID: ("quest_by_id", 0), ROOM_DROP: ("room_drop", 1),
    ROOM_LINK: ("room_link", 3), LIST_DROP: ("list_drop", 0),
    PANEL_A: ("panel_a", 5), PANEL_B: ("panel_b", 9), PANEL_C: ("panel_c", 7),
    PANEL_D: ("panel_d", 5), PANEL_E: ("panel_e", 3), LAYOUT: ("layout", 5),
    LAYOUT_ITEM: ("layout_item", 4), PANEL_TAIL: ("panel_tail", 2),
    PANEL_FLAG: ("panel_flag", 1), NAME_FIND: ("name_find", 0),
    NAME_SET: ("name_set", 2), PANEL_DONE: ("panel_done", 1),
    PANEL_FINAL: ("panel_final", 5), NODE_FREE: ("node_free", 0),
    RECORD_FREE: ("record_free", 3),
}


class Rig:
    """One emulator with each game callee hooked and the node chain the case
    seeds in HEAP."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} "
                             f"body bytes the oracle rebuilds")
        self.calls = []
        self.overrides = {}
        for addr, (name, nstack) in HOOKED.items():
            machine.hook(addr, self._make_handler(name, nstack), nstack)
        # the internal-error path: a trap that stops the run
        machine.hook(ASSERT_TRAP, self._trap, 0)

    def _make_handler(self, name, nstack):
        def handler(current):
            self.calls.append(name)
            if name in self.overrides:
                return self.overrides[name]
            return ANS.get(_NAME_ADDR[name], 0)
        return handler

    def _trap(self, current):
        self.calls.append("trap")
        raise SystemExit("internal-error path reached")

    def run(self, case):
        _record, nodes, lookup_node, seed = case
        incoming = incoming_of(seed)
        machine = self.machine
        self.calls = []
        self.overrides = {"quest_lookup": lookup_node,
                          "quest_by_id": ANS[QUEST_BY_ID]}
        # the room table at [0x744304]: the builder indexes it by the node's
        # +0x8 and reads a byte at +0xd of the row. Point the table at HEAP and
        # give it a size so a valid index stays inside the mapping.
        table = machine.r32(0x744304)
        if table:
            machine.w32(table + 0xA78, TABLE_BASE)
            machine.w32(table + 0xA80, TABLE_ROWS)
        # write the node chain and the lookup node into HEAP
        for addr, fields in nodes.items():
            for off, value in fields.items():
                machine.w32(addr + off, value)
        # the record: a block whose +0 is the first node and +0x8c a counter
        record = emu.HEAP + 0x700000
        machine.w32(record + 0x0, chain_head(nodes))
        machine.w32(record + 0x8C, 1)
        machine.w32(record + 0x88, 0)
        machine.call(FUNC, record, ecx=incoming["ecx"],
                     regs=dict((n, incoming[n]) for n in ENTRY_REGISTERS),
                     limit=CALL_LIMIT)
        return {"names": tuple(self.calls), "ended": "return"}


def chain_head(nodes):
    """The head of the node chain: the lowest chain address (the lookup node at
    0x680000 is above the chain, so an empty chain answers 0)."""
    chain = [a for a in nodes if a != LOOKUP_NODE]
    return min(chain) if chain else 0


LOOKUP_NODE = emu.HEAP + 0x680000
_NAME_ADDR = dict((name, addr) for addr, (name, _n) in HOOKED.items())
CALL_LIMIT = 200000

MUTATIONS = ("buf_init_skipped", "quest_lookup_zero", "quest_by_id_skipped",
             "loop_skip_ignored", "panel_kind_a_is_c", "panel_kind_b_is_c",
             "room_drop_skipped", "done_flag_ignored", "negative_flag_ignored",
             "node_free_skipped", "layout_item_count", "panel_tail_skipped")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "names":
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"call {index}: got={got[index]!r} "
                        f"want={want[index]!r}")
        return f"got={len(got)} calls want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def _build_chain(rng, count, flags, over):
    """A chain of `count` nodes with the given (+0x18, +0x14) flag pairs and a
    field override `over`, plus a lookup node whose +0xc is the chain head.
    Returns (nodes, head, lookup_node)."""
    nodes = {}
    addrs = []
    for index in range(count):
        addr = emu.HEAP + 0x600000 + index * 0x100
        addrs.append(addr)
        fields = {}
        for off in NODE_FIELDS:
            fields[off] = rng.randrange(1 << 24)
        # +0x8 indexes the room table; the override keeps it a valid row
        fields[0x8] = rng.randrange(TABLE_ROWS)
        if flags and index < len(flags):
            fields[0x18], fields[0x14] = flags[index]
        else:
            fields[0x18] = rng.choice((0x0, 0x4, 0x40))
            fields[0x14] = rng.choice((0x0, 0x1))
        for off, value in (over or {}).items():
            fields[off] = value
        nodes[addr] = fields
    for index, addr in enumerate(addrs):
        nodes[addr][0x58] = addrs[index + 1] if index + 1 < len(addrs) else 0
    head = addrs[0] if addrs else 0
    nodes[LOOKUP_NODE] = {0xC: head}
    return nodes, head, LOOKUP_NODE


def make_case(count, flags=None, over=None):
    """A case: a chain of `count` nodes with the given (+0x18, +0x14) flag
    pairs, a field override, and a seed."""
    rng = random.Random(0x5424F0 + count)
    nodes, head, lookup_node = _build_chain(rng, count, flags, over)
    record = emu.HEAP + 0x700000
    return (record, nodes, lookup_node, rng.randrange(1 << 24))


def random_case(rng):
    """A chain of zero to four nodes with random flag pairs. The +0x18 words
    avoid the 0x400 bit, which on the panel path reaches the internal-error
    trap."""
    count = rng.randrange(0, 5)
    flags = tuple((rng.choice((0x0, 0x4, 0x5, 0x20, 0x24, 0x40, 0x44, 0x45,
                                0x84, 0x800, 0x804, 0x2, 0x100)),
                   rng.choice((0x0, 0x1, 0x100, 0x200)))
                  for _ in range(count))
    nodes, head, lookup_node = _build_chain(rng, count, flags,
                                            {0x8: 0x100, 0x24: 0})
    record = emu.HEAP + 0x700000
    return (record, nodes, lookup_node, rng.randrange(1 << 24))


def fixed_cases():
    """Shapes that exercise the entry, the walk skip, the three panel kinds,
    the room-drop path, the done flags and the node free."""
    # the base override: a valid room row and a zero +0x24
    base = {0x8: 0x100, 0x24: 0}
    cases = []
    # case 0: an empty chain (the entry and the 0x6c room check only)
    cases.append(make_case(0, over=base))
    # case 1: one node on the walk skip (+0x18 0, +0x8 != 0xf3)
    cases.append(make_case(1, flags=((0x0, 0x0),), over={**base}))
    # case 2: one node, the generic panel kind (+0x18 0x4)
    cases.append(make_case(1, flags=((0x4, 0x0),), over=base))
    # case 3: one node, the kind-1 panel (+0x18 0x5, the 0x1 bit)
    cases.append(make_case(1, flags=((0x5, 0x0),), over=base))
    # case 4: one node, the kind-2 panel (+0x18 0x24, the 0x20 bit)
    cases.append(make_case(1, flags=((0x24, 0x0),), over=base))
    # case 5: one node, the +0x14 0x100 room-drop path
    cases.append(make_case(1, flags=((0x4, 0x100),), over=base))
    # case 6: one node, the done flags (+0x400 with +0x100)
    cases.append(make_case(1, flags=((0x504, 0x0),), over=base))
    # case 7: one node, the +0x18 0x80 done flag (with +0x400, no +0x100)
    cases.append(make_case(1, flags=((0x484, 0x0),), over=base))
    # case 8: one node on the walk skip with +0x24 set (the node free)
    cases.append(make_case(1, flags=((0x0, 0x0),),
                           over={0x8: 0x100, 0x24: 0x1234}))
    # case 9: a three-node chain mixing the panel, room-drop and kind-2 paths
    cases.append(make_case(3, flags=((0x4, 0x0), (0x4, 0x100), (0x24, 0x0)),
                           over=base))
    return cases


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
                return (f"case {number} FUN_{FUNC:08x} {key}: "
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
