# Small string helpers with the null-string guard

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from
the disassembly of `0x413510..0x41354d`, `0x413ac0..0x413b2a`,
`0x413b30..0x413b7d` (Ghidra `Disasm`, 2026-12-04) and
`0x414370..0x41449e` (2026-12-13).  Three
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
.venv/bin/python str_to_int64.py --exe /path/to/game.exe --mutation-check
```

d2d has no counterpart of the rows below (they reimplement C library
behaviour).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00413510` | `str_find_char_pick` | stdcall, three stack arguments (string `S`, byte `c`, selector `last`), `ret 0xc`: a null `S` calls `FUN_0041c340(0x57)` and returns 0; else `last` nonzero calls `FUN_004134d0(S, c)` and `last` zero calls `str_find_char(S, c)` — `c` is pushed first and `S` second, so the callee reads `S` at its first stack word and `c` at its second — and the callee's EAX is the result. The selector is compared with 0 and passed to neither callee. XrefsTo: 0 (2026-12-04) | no counterpart |
| `FUN_00413ac0` | `str_to_int_signed` | stdcall, one stack argument (string `S`), `ret 0x4`: a null `S` calls `FUN_0041c340(0x57)` and returns 0; else `ESI` is set when `byte [S]` equals `0x2d` and `EDX` skips that byte, then the run of ASCII digits from there (`MOVSX` of the byte minus `0x30`, unsigned below `0xa`) is accumulated as `value * 10 + digit` modulo 2^32 and negated when the `-` was there. A first character that is not a digit gives 0; a second character that is not a digit leaves the first digit's value. XrefsTo: 2 — `FUN_004144c0` and `FUN_004146f0` (2026-12-04) | no counterpart |
| `FUN_00413b30` | `str_to_int` | stdcall, one stack argument (string `S`), `ret 0x4`: a null `S` calls `FUN_0041c340(0x57)` and returns 0; else the run of ASCII digits at the start of `S` (`MOVSX` of the byte minus `0x30`, unsigned below `0xa`) accumulates as `value * 10 + digit` modulo 2^32. It is the twin of `str_to_int_signed` without that function's `0x2d` test and `NEG EAX`, so a leading `-` is an ordinary non-digit and the result stays unsigned. A first character that is not a digit gives 0; a second character that is not a digit leaves the first digit's value. XrefsTo: 0 (2026-12-04) | no counterpart |
| `FUN_00414370` | `str_to_int64` | stdcall, one stack argument (string `S`), `ret 0x4`: a null `S` calls `FUN_0041c340(0x57)` and returns 0 in `EDX:EAX`; else `ESI` is set when `byte [S]` equals `0x2d` and that flag is stored over the argument word at `[EBP + 0x8]`, `EDI` skipping the byte, then the run of ASCII digits from there (`MOVSX` of the byte minus `0x30`, unsigned below `0xa`) accumulates as `value * 10 + digit` in the 32-bit `ESI`. Once `ESI` reaches `0x19999999` the partial is folded into the 64-bit `EBX:[EBP-4]` as `accumulator * 10**count + partial`, `count` being the digits since the last fold; `10**count` comes from the x87 squaring loop at `0x4143ff`, `FADD 0.5` and the truncation of `FUN_00683006`, then the product goes through `FUN_00684c60`, and a `count` of 19 or more gives the integer indefinite `0x8000000000000000`. At the end a non-zero accumulator takes one more fold whose power of ten comes from `FUN_00414260` (`int_pow_cdecl`) instead of that x87 loop, and a zero accumulator leaves `ESI` as the result; the pair is negated in `EDX:EAX` when the `-` was there. A first character that is not a digit gives 0; a second character that is not a digit leaves the first digit's value. XrefsTo: 0 (2026-12-13). Run: `cd tools/emu && .venv/bin/python str_to_int64.py --exe /path/to/game.exe --mutation-check` | no counterpart |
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

## The disassembly of `FUN_00414370`

125 instructions, `0x414370..0x41449e`.

```text
00414370  PUSH EBP
00414371  MOV EBP,ESP
00414373  SUB ESP,0x8
00414376  PUSH EBX
00414377  PUSH EDI
00414378  MOV EDI,dword ptr [EBP + 0x8]
0041437b  MOV EAX,EDI
0041437d  NEG EAX
0041437f  SBB EAX,EAX
00414381  XOR EBX,EBX
00414383  CMP EAX,EBX
00414385  JNZ 0x0041439a
00414387  PUSH 0x57
00414389  CALL 0x0041c340
0041438e  POP EDI
0041438f  XOR EAX,EAX
00414391  XOR EDX,EDX
00414393  POP EBX
00414394  MOV ESP,EBP
00414396  POP EBP
00414397  RET 0x4
0041439a  XOR EAX,EAX
0041439c  CMP byte ptr [EDI],0x2d
0041439f  SETZ AL
004143a2  CMP EAX,EBX
004143a4  MOV dword ptr [EBP + 0x8],EAX
004143a7  JZ 0x004143ac
004143a9  ADD EDI,0x1
004143ac  PUSH ESI
004143ad  MOVSX ESI,byte ptr [EDI]
004143b0  SUB ESI,0x30
004143b3  CMP ESI,0xa
004143b6  MOV dword ptr [EBP + -0x4],EBX ; MOV
004143b9  MOV EDX,EDI
004143bb  JNC 0x00414481
004143c1  MOVSX EAX,byte ptr [EDI + 0x1] ; MOVSX
004143c5  ADD EDI,0x1
004143c8  SUB EAX,0x30
004143cb  CMP EAX,0xa
004143ce  JNC 0x00414487
004143d4  FLD double ptr [0x006cd040]
004143da  FLD1
004143dc  FLD double ptr [0x006cef10]
004143e2  LEA ECX,[ESI + ESI*0x4]
004143e5  LEA ESI,[EAX + ECX*0x2]
004143e8  ADD EDI,0x1
004143eb  CMP ESI,0x19999999
004143f1  JC 0x0041443b
004143f3  MOV ECX,EDI
004143f5  FLD ST2
004143f7  SUB ECX,EDX
004143f9  MOV EAX,ECX
004143fb  JNS 0x004143ff
004143fd  NEG EAX
004143ff  FLD ST2
00414401  TEST AL,0x1
00414403  JZ 0x00414407
00414405  FMUL ST1
00414407  SHR EAX,0x1
00414409  JZ 0x00414411
0041440b  FLD ST1
0041440d  FMULP ST2
0041440f  JMP 0x00414401
00414411  TEST ECX,ECX
00414413  FSTP ST1
00414415  JGE 0x00414419
00414417  FDIVR ST0,ST2
00414419  FADD ST0,ST1
0041441b  CALL 0x00683006
00414420  MOV ECX,dword ptr [EBP + -0x4] ; MOV
00414423  PUSH ECX
00414424  PUSH EBX
00414425  PUSH EDX
00414426  PUSH EAX
00414427  CALL 0x00684c60
0041442c  XOR ECX,ECX
0041442e  ADD EAX,ESI
00414430  ADC EDX,ECX
00414432  MOV dword ptr [EBP + -0x4],EDX ; MOV
00414435  MOV EBX,EAX
00414437  XOR ESI,ESI
00414439  MOV EDX,EDI
0041443b  MOVSX EAX,byte ptr [EDI]
0041443e  SUB EAX,0x30
00414441  CMP EAX,0xa
00414444  JC 0x004143e2
00414446  MOV EAX,EBX
00414448  FSTP ST1
0041444a  OR EAX,dword ptr [EBP + -0x4]
0041444d  FSTP ST0
0041444f  JZ 0x00414485
00414451  SUB EDI,EDX
00414453  PUSH EDI
00414454  SUB ESP,0x8
00414457  FSTP double ptr [ESP]
0041445a  CALL 0x00414260
0041445f  FADD double ptr [0x006cef10]
00414465  ADD ESP,0xc
00414468  CALL 0x00683006
0041446d  MOV ECX,dword ptr [EBP + -0x4] ; MOV
00414470  PUSH ECX
00414471  PUSH EBX
00414472  PUSH EDX
00414473  PUSH EAX
00414474  CALL 0x00684c60
00414479  XOR ECX,ECX
0041447b  ADD EAX,ESI
0041447d  ADC EDX,ECX
0041447f  JMP 0x0041448b
00414481  XOR ESI,ESI
00414483  JMP 0x00414487
00414485  FSTP ST0
00414487  MOV EAX,ESI
00414489  XOR EDX,EDX
0041448b  CMP dword ptr [EBP + 0x8],0x0
0041448f  POP ESI
00414490  JZ 0x00414499
00414492  NEG EAX
00414494  ADC EDX,0x0
00414497  NEG EDX
00414499  POP EDI
0041449a  POP EBX
0041449b  MOV ESP,EBP
0041449d  POP EBP
0041449e  RET 0x4
```
