# SOURCE: the local time stamp append — game.exe 1.14d

Rows of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`): `Disasm`
over the function's own range, `DumpBytes` for its bytes and `XrefsTo` over the
function (`grep -nE '^006247' build/gaps/functions.tsv` lists the rows). The
formatted write it ends on is the one [runtime-support.md](runtime-support.md)
line 121 names. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00624740` | `localtime_stamp_append` | 61 bytes, two callees, two stack words, `RET 0x8`: `GetLocalTime` fills a 16-byte local, the four words of its upper half become hours, minutes, seconds and milliseconds, and `FUN_00413a40` takes the two stack words, the format `"%02u:%02u:%02u.%03u\t"` at `0x6e8fec` and those four fields. `XrefsTo 0x624740` on 2026-12-10 lists no reference, call or data. `tools/emu/localtime_stamp_append.py` replaces `GetLocalTime` and the formatted write | not compared |

## `FUN_00624740` (`localtime_stamp_append`)

61 bytes, `0x624740..0x62477c`, `55 8bec 83ec10 8d45f0 50 ff15d4c16c00 …`
(`DumpBytes 0x624740 0x624780 0x10 /tmp/bk314-b.txt`; the `cc` byte past the
`RET` is padding):

```
00624740  PUSH EBP
00624741  MOV EBP,ESP
00624743  SUB ESP,0x10
00624746  LEA EAX,[EBP - 0x10]        ; the local the time lands in
00624749  PUSH EAX
0062474a  CALL dword ptr [0x006cc1d4] ; GetLocalTime
00624750  MOVZX ECX,word ptr [EBP - 0x2]   ; milliseconds
00624754  MOVZX EDX,word ptr [EBP - 0x4]   ; seconds
00624758  MOVZX EAX,word ptr [EBP - 0x6]   ; minutes
0062475c  PUSH ECX
0062475d  MOVZX ECX,word ptr [EBP - 0x8]   ; hours
00624761  PUSH EDX
00624762  MOV EDX,dword ptr [EBP + 0xc]    ; the second stack word
00624765  PUSH EAX
00624766  MOV EAX,dword ptr [EBP + 0x8]    ; the first stack word
00624769  PUSH ECX
0062476a  PUSH 0x6e8fec                    ; "%02u:%02u:%02u.%03u\t"
0062476f  PUSH EDX
00624770  PUSH EAX
00624771  CALL 0x00413a40                  ; the formatted write
00624776  ADD ESP,0x1c
00624779  MOV ESP,EBP
0062477b  POP EBP
0062477c  RET 0x8
```

`[0x6cc1d4]` is kernel32 `GetLocalTime`, so the local is a `SYSTEMTIME`: its
fields sit at `+0` year, `+2` month, `+4` day of week, `+6` day, `+8` hour,
`+10` minute, `+12` second and `+14` millisecond, which is why the four
`MOVZX` reads sit at `[EBP - 0x8]` down to `[EBP - 0x2]` and come out in the
order hours, minutes, seconds, milliseconds. The date half is never read.

`FUN_00413a40` is the formatted write: it takes a buffer, a size, a format and
the varargs, answers 0 through `FUN_0041c340` when either of the first two words
is zero, and otherwise runs `FUN_00413a00` (`vsnprintf_cut`, names.tsv) on the
buffer. The string at `0x6e8fec` is `"%02u:%02u:%02u.%03u\t"`, so the two stack
words are the buffer and its size and the result is a timestamp line with a
trailing tab. `XrefsTo 0x624740` on 2026-12-10 lists no reference, call or data,
so the entry is reached from a table or from code Ghidra did not tie back.

The oracle is `tools/emu/localtime_stamp_append.py`:

```
cd tools/emu
.venv/bin/python localtime_stamp_append.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
.venv/bin/python localtime_stamp_append.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

`GetLocalTime` is replaced in place and writes the date half plus the four
fields the case picks; the formatted write is hooked and records the seven words
it was handed. The observables of a case are those two calls, the seven
registers, `ESP`, the 0x40 bytes below and at the entry `ESP` (which hold the
pushed arguments, the local and the saved `EBP`), the buffer the first stack
word names and a guard buffer. The six fixed cases walk the two buffers, a zero
size, a full size and field values that put a zero byte where a written byte
would show; the 23 mutants cover the two calls, the field order, the format
word, the pushed first argument, the answer, the seven registers, the saved
`EBP`, the `RET 0x8` and the three buffers that must stay put.