# ItemTbls: the runes row address — game.exe 1.14d

Rows of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`): `Disasm`
over the function's own range, `DumpBytes` for its bytes and `XrefsTo` over the
function. The runes table itself is the one [datatbls.md](datatbls.md) line 345
describes; the **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00639d60` | `runes_row_address` | 65 bytes, three callees on the error path, one stack word, `RET 0x4`: the word is a row number, and a number above zero and below the runes count at `0x96ca98` answers the runes rows at `0x96ca9c` plus that number times `0x120`; any other number pushes line `0x972`, runs the internal error path and ends with `FUN_00681e09(-1)`. `XrefsTo 0x639d60` on 2026-12-10 lists no reference, call or data. `tools/emu/runes_row_address.py` runs it | not compared |

## `FUN_00639d60` (`runes_row_address`)

65 bytes, `0x639d60..0x639da0`, `55 8bec 8b4508 85c0 7e18 3b0598ca9600 …`
(`DumpBytes 0x639d60 0x639da4 0x10 /tmp/bk316-b.txt`; the `cc` bytes past the
last `CALL` are padding):

```
00639d60  PUSH EBP
00639d61  MOV EBP,ESP
00639d63  MOV EAX,dword ptr [EBP + 0x8]    ; the stack word: the row number
00639d66  TEST EAX,EAX
00639d68  JLE 0x00639d82                   ; 0 or less: the error path
00639d6a  CMP EAX,dword ptr [0x0096ca98]   ; the runes count
00639d70  JGE 0x00639d82                   ; at or past it: the error path
00639d72  LEA EAX,[EAX + EAX*0x8]          ; the number * 9
00639d75  SHL EAX,0x5                      ; * 32, so the number * 0x120
00639d78  ADD EAX,dword ptr [0x0096ca9c]   ; + the runes rows
00639d7e  POP EBP
00639d7f  RET 0x4
00639d82  PUSH 0x972                       ; the line
00639d87  CALL 0x00408090                  ; the call site
00639d8c  PUSH EAX
00639d8d  PUSH 0x6cc837                    ; the empty file name
00639d92  CALL 0x00408a60                  ; the diagnostic
00639d97  ADD ESP,0xc
00639d9a  PUSH -0x1
00639d9c  CALL 0x00681e09                  ; the fatal exit
```

Both tests are signed, so the numbers that answer are 1 through count − 1 and
row 0 does not. `LEA` and `SHL` together scale the number by 9 then 32, which
is `0x120`, the row size [datatbls.md](datatbls.md) line 346 gives for
`FUN_00639cc0`; the sum wraps at 32 bits like the rest of the entry. The two
globals are the runes table: `FUN_00639cb0` hands out `&0x96ca98` and
`FUN_00639c90` frees `0x96ca9c` (names.tsv), so the count sits immediately
before the rows pointer.

The error path is the internal-error path [runtime-support.md](runtime-support.md)
describes for `FUN_00408090`: the line `0x972` goes to `FUN_00408090`, whose
four bytes hand back the call site `0x639d8c`, those two words plus the empty
string at `0x6cc837` go to the diagnostic `FUN_00408a60`, and `FUN_00681e09(-1)`
ends the run. `XrefsTo 0x639d60` on 2026-12-10 lists no reference, call or data,
so the entry is reached from a table or from code Ghidra did not tie back.

The oracle is `tools/emu/runes_row_address.py`:

```
cd tools/emu
.venv/bin/python runes_row_address.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
.venv/bin/python runes_row_address.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

`FUN_00408090`, `FUN_00408a60` and `FUN_00681e09` are hooked, the last raising
so the run stops where the real code would exit. The case picks a row number, a
count and a rows base; four of the seven row-number choices sit on a bound or
past it, so the error path runs often. The observables of a case are those three
calls, whether the run returned or exited, the seven registers, `ESP`, the 0x20
bytes below and at the entry `ESP` and the two globals. The fixed cases walk the
first and a middle row, the number zero, a negative number, the count itself,
past the count, an empty table, a number whose product wraps 32 bits and a count
whose signed reading is negative; the mutants cover the two tests, the bound's
source, the error path, the three words of the diagnostic, the row scale, the
rows base, the seven registers, the saved `EBP`, the `RET 0x4` and the two
globals that must stay put. The two commands above print the case and mutation
totals.