# Small string helpers with the null-string guard

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from
the disassembly of `0x413510..0x41354d`, `0x413ac0..0x413b2a` and
`0x413b30..0x413b7d` with the Ghidra `Disasm` script, 2026-12-04.  Three
nearby helpers of the runtime string set share one shape: a
`PUSH EBP` frame, a null test on the first stack argument (`MOV ECX,[EBP+8]` /
`NEG` / `SBB ECX,ECX` / `JNZ`), and on the null side `PUSH 0x57` /
`CALL FUN_0041c340` / `XOR EAX,EAX` — `FUN_0041c340` is Storm's
set-last-error (`unnamed-frontier.md`: 0x57 invalid parameter), which stores
its argument at `0x7790f4` and calls the pointer at `0x6cc2e4` (`RET 0x4`).
`FUN_00413490` is `str_find_char` and `FUN_00413550` is `str_ncmp`
(`unnamed-frontier.md`), the two neighbours in this address range.

```sh
cd tools/emu
.venv/bin/python str_find_char_pick.py --exe /path/to/game.exe --mutation-check
.venv/bin/python str_to_int_signed.py --exe /path/to/game.exe --mutation-check
.venv/bin/python str_to_int.py --exe /path/to/game.exe --mutation-check
```

d2d has no counterpart of the rows below (they reimplement C library
behaviour).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00413510` | `str_find_char_pick` | stdcall, three stack arguments (string `S`, byte `c`, selector `last`), `ret 0xc`: a null `S` calls `FUN_0041c340(0x57)` and returns 0; else `last` nonzero calls `FUN_004134d0(S, c)` and `last` zero calls `str_find_char(S, c)` — `c` is pushed first and `S` second, so the callee reads `S` at its first stack word and `c` at its second — and the callee's EAX is the result. The selector is compared with 0 and passed to neither callee. XrefsTo: 0 (2026-12-04) | no counterpart |
| `FUN_00413ac0` | `str_to_int_signed` | stdcall, one stack argument (string `S`), `ret 0x4`: a null `S` calls `FUN_0041c340(0x57)` and returns 0; else `ESI` is set when `byte [S]` equals `0x2d` and `EDX` skips that byte, then the run of ASCII digits from there (`MOVSX` of the byte minus `0x30`, unsigned below `0xa`) is accumulated as `value * 10 + digit` modulo 2^32 and negated when the `-` was there. A first character that is not a digit gives 0; a second character that is not a digit leaves the first digit's value. XrefsTo: 2 — `FUN_004144c0` and `FUN_004146f0` (2026-12-04) | no counterpart |
| `FUN_00413b30` | `str_to_int` | stdcall, one stack argument (string `S`), `ret 0x4`: a null `S` calls `FUN_0041c340(0x57)` and returns 0; else the run of ASCII digits at the start of `S` (`MOVSX` of the byte minus `0x30`, unsigned below `0xa`) accumulates as `value * 10 + digit` modulo 2^32. It is the twin of `str_to_int_signed` without that function's `0x2d` test and `NEG EAX`, so a leading `-` is an ordinary non-digit and the result stays unsigned. A first character that is not a digit gives 0; a second character that is not a digit leaves the first digit's value. XrefsTo: 0 (2026-12-04) | no counterpart |
| `FUN_0043cc00` | `str_find_char_reg_pick` | One stack argument (the selector at `[EBP + 0x8]`), read before the two pushes, `ret 0x4` (the callee cleaning it): selector 0 calls `str_find_char` (`FUN_00413490`) and any other value calls `FUN_004134d0` — `PUSH EDX` then `PUSH ECX` hand the incoming registers over, so the callee reads `ECX`'s value at its first stack word and `EDX`'s at its second, the pair `str_find_char_pick` builds from its own arguments. Both scanners pop those two words (`RET 0x8`) and the function gives their `EAX`. The selector reaches neither callee. XrefsTo: 0 (2026-12-05). Run: `cd tools/emu && .venv/bin/python str_find_char_reg_pick.py --exe /path/to/game.exe --mutation-check` | no counterpart |

## The disassembly of `FUN_00413510`

26 instructions, `0x413510..0x41354d`.

```text
00413510  PUSH EBP
00413511  MOV EBP,ESP
00413513  MOV ECX,dword ptr [EBP + 0x8]
00413516  MOV EAX,ECX
00413518  NEG EAX
0041351a  SBB EAX,EAX
0041351c  JNZ 0x0041352b
0041351e  PUSH 0x57
00413520  CALL 0x0041c340
00413525  XOR EAX,EAX
00413527  POP EBP
00413528  RET 0xc
0041352b  CMP dword ptr [EBP + 0x10],0x0
0041352f  JZ 0x0041353f
00413531  MOV EAX,dword ptr [EBP + 0xc]
00413534  PUSH EAX
00413535  PUSH ECX
00413536  CALL 0x004134d0
0041353b  POP EBP
0041353c  RET 0xc
0041353f  MOV EDX,dword ptr [EBP + 0xc]
00413542  PUSH EDX
00413543  PUSH ECX
00413544  CALL 0x00413490
00413549  POP EBP
0041354a  RET 0xc
```
## The disassembly of `FUN_00413ac0`

44 instructions, `0x413ac0..0x413b2a`.

```text
00413ac0  PUSH EBP
00413ac1  MOV EBP,ESP
00413ac3  MOV EDX,dword ptr [EBP + 0x8]
00413ac6  MOV EAX,EDX
00413ac8  NEG EAX
00413aca  SBB EAX,EAX
00413acc  JNZ 0x00413adb
00413ace  PUSH 0x57
00413ad0  CALL 0x0041c340
00413ad5  XOR EAX,EAX
00413ad7  POP EBP
00413ad8  RET 0x4
00413adb  XOR EAX,EAX
00413add  CMP byte ptr [EDX],0x2d
00413ae0  PUSH ESI
00413ae1  SETZ AL
00413ae4  MOV ESI,EAX
00413ae6  TEST ESI,ESI
00413ae8  JZ 0x00413aed
00413aea  ADD EDX,0x1
00413aed  MOVSX EAX,byte ptr [EDX]
00413af0  SUB EAX,0x30
00413af3  CMP EAX,0xa
00413af6  JNC 0x00413b1d
00413af8  MOVSX ECX,byte ptr [EDX + 0x1]
00413afc  ADD EDX,0x1
00413aff  SUB ECX,0x30
00413b02  CMP ECX,0xa
00413b05  JNC 0x00413b1f
00413b07  ADD EDX,0x1
00413b0a  LEA EAX,[EAX + EAX*0x4]
00413b0d  LEA EAX,[ECX + EAX*0x2]
00413b10  MOVSX ECX,byte ptr [EDX]
00413b13  SUB ECX,0x30
00413b16  CMP ECX,0xa
00413b19  JC 0x00413b07
00413b1b  JMP 0x00413b1f
00413b1d  XOR EAX,EAX
00413b1f  TEST ESI,ESI
00413b21  POP ESI
00413b22  JZ 0x00413b26
00413b24  NEG EAX
00413b26  POP EBP
00413b27  RET 0x4
```

## The disassembly of `FUN_00413b30`

30 instructions, `0x413b30..0x413b7d`.

```text
00413b30  PUSH EBP
00413b31  MOV EBP,ESP
00413b33  MOV EDX,dword ptr [EBP + 0x8]
00413b36  MOV EAX,EDX
00413b38  NEG EAX
00413b3a  SBB EAX,EAX
00413b3c  JNZ 0x00413b4b
00413b3e  PUSH 0x57
00413b40  CALL 0x0041c340
00413b45  XOR EAX,EAX
00413b47  POP EBP
00413b48  RET 0x4
00413b4b  MOVSX EAX,byte ptr [EDX]
00413b4e  SUB EAX,0x30
00413b51  CMP EAX,0xa
00413b54  JNC 0x00413b45
00413b56  MOVSX ECX,byte ptr [EDX + 0x1]
00413b5a  ADD EDX,0x1
00413b5d  SUB ECX,0x30
00413b60  CMP ECX,0xa
00413b63  JNC 0x00413b47
00413b65  ADD EDX,0x1
00413b68  LEA EAX,[EAX + EAX*0x4]
00413b6b  LEA EAX,[ECX + EAX*0x2]
00413b6e  MOVSX ECX,byte ptr [EDX]
00413b71  SUB ECX,0x30
00413b74  CMP ECX,0xa
00413b77  JC 0x00413b65
00413b79  POP EBP
00413b7a  RET 0x4
```
