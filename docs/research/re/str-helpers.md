# Small string helpers with the null-string guard

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from
the disassembly of `0x413510..0x41354d` with the Ghidra `Disasm` script,
2026-12-04.  Three nearby helpers of the runtime string set share one shape: a
`PUSH EBP` frame, a null test on the first stack argument (`MOV ECX,[EBP+8]` /
`NEG` / `SBB ECX,ECX` / `JNZ`), and on the null side `PUSH 0x57` /
`CALL FUN_0041c340` / `XOR EAX,EAX` — `FUN_0041c340` is Storm's
set-last-error (`unnamed-frontier.md`: 0x57 invalid parameter), which stores
its argument at `0x7790f4` and calls the pointer at `0x6cc2e4` (`RET 0x4`).
`FUN_00413490` is `str_find_char` and `FUN_00413550` is `str_ncmp`
(`unnamed-frontier.md`), the two neighbours in this address range.

```sh
cd tools/emu && .venv/bin/python str_find_char_pick.py --exe /path/to/game.exe --mutation-check
```

d2d has no counterpart of the rows below (they reimplement C library
behaviour).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00413510` | `str_find_char_pick` | stdcall, three stack arguments (string `S`, byte `c`, selector `last`), `ret 0xc`: a null `S` calls `FUN_0041c340(0x57)` and returns 0; else `last` nonzero calls `FUN_004134d0(S, c)` and `last` zero calls `str_find_char(S, c)` — `c` is pushed first and `S` second, so the callee reads `S` at its first stack word and `c` at its second — and the callee's EAX is the result. The selector is compared with 0 and passed to neither callee. XrefsTo: 0 (2026-12-04) | no counterpart |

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