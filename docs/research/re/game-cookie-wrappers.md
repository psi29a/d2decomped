# GAME: the cookie wrappers at `FUN_00517874`, `FUN_005178e9` and `FUN_0051793e` — game.exe 1.14d

Rows of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`): `Disasm`
over each function's own range, `DumpBytes` for its bytes and `XrefsTo` over it
(`grep -nE '^005178|^005179' build/gaps/functions.tsv` lists the rows). The
wrappers at `FUN_005178e9` and `FUN_0051793e` have no names.tsv rows for their
callees and differ only in the function they run last; the wrapper at
`FUN_00517874` runs the report call at `0x6cc464` and branches on its answer.
The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00517874` | `cookie_wrapper_5173df` | 117 bytes, a plain `RET`, the same `0x404`-byte frame, the same prepare and the same indirect call at `0x6cc4ac`; instead of a tail function the four-word report call at `0x6cc464` runs — `0`, the first buffer, the word at `0x6cc848` (`0x6cc838`, `"Diablo 2.EXE"`) and `0x2215` — and its answer branches: `4` picks 1, any other answer runs `FUN_005173df` and picks 0. The cookie check is the last call, so its answer is what the registers end with. `XrefsTo` on 2026-12-11 lists no reference (cookie_wrapper_5173df.py) | not compared |
| `FUN_005178e9` | `cookie_wrapper_5173ef` | 85 bytes, a plain `RET`, a `0x404`-byte frame holding two `0x200`-byte buffers and the cookie at `[EBP-0x4]`. `FUN_00517804` takes the first stack word, the second buffer and a count of `0x200`; the pointer at `0x6cc4ac` then runs with the two buffers and the address of the caller's second stack word; `FUN_005173ef` runs on the first buffer; `FUN_00681a48` checks the cookie. `XrefsTo` on 2026-12-10 lists no reference (cookie_wrapper_5173ef.py) | not compared |
| `FUN_0051793e` | `cookie_wrapper_51740b` | 85 bytes, the same frame, the same four calls in the same order, and `FUN_0051740b` (24 bytes, a plain `RET` at `0x517422`) instead of `FUN_005173ef` as the last call before the cookie check. Callers `d2d_renderer_open_window`, `d2d_renderer_start` and `FUN_006b4c90` (`XrefsTo` on 2026-12-10) (cookie_wrapper_51740b.py) | not compared |

## `FUN_00517874` (`cookie_wrapper_5173df`)

117 bytes, `0x517874..0x5178e9` (`Disasm 0x517874 0x5178e9` on 2026-12-11).
The frame, the prepare and the indirect call are the ones under
`FUN_005178e9`; what differs is the report call that replaces the tail call
and the branch on its answer:

```
005178b2  PUSH 0x2215
005178b7  PUSH dword ptr [0x006cc848]      ; 0x6cc838, "Diablo 2.EXE"
005178bd  LEA EAX,[EBP - 0x404]
005178c3  PUSH EAX
005178c4  PUSH 0x0
005178c6  CALL dword ptr [0x006cc464]      ; the report: 0, buffer, word, const
005178cc  CMP EAX,0x4
005178cf  JNZ 0x005178d6
005178d1  XOR EAX,EAX
005178d3  INC EAX                          ; the 4 answer picks 1
005178d4  JMP 0x005178dd
005178d6  CALL 0x005173df                  ; the other answer runs it
005178db  XOR EAX,EAX                      ; ... and picks 0
```

The pointer at `0x6cc464` holds `0x303e48` in the file, so the oracle stores
its own stand-in there; the word at `0x6cc848` is the image's own `0x6cc838`,
the string `"Diablo 2.EXE"`, pushed as data. `FUN_005173df` (16 bytes) pushes
`-1`, calls the pointer at `0x6cc13c`, pushes its answer and calls the pointer
at `0x6cc274`. The report hook pops its four words, and the tail call and the
cookie check push their return words over the slot the constant `0x2215` used,
so that slot ends up holding `0x5178e7` on both paths; the 1 or 0 the branch
picks is gone by the time the cookie check answers, so the registers end with
the check's answer. `XrefsTo 0x517874` on 2026-12-11 lists no reference.

The oracle is `tools/emu/cookie_wrapper_5173df.py`, with the five callees
hooked:

```
cd tools/emu
.venv/bin/python cookie_wrapper_5173df.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
```

The observables of a case are the five call records and their words, the seven
registers the wrapper leaves, the `ESP` the `RET` leaves, the `0x42c` bytes
from below the frame up to the cookie, a scratch buffer that stays put, the
return word with the two stack words above the entry, and the case's two stack
words, cookie and report answer.

## `FUN_005178e9` (`cookie_wrapper_5173ef`)

85 bytes, `0x5178e9..0x51793e` (`DumpBytes 0x5178e9 0x51793e 85`):

```
005178e9  PUSH EBP
005178ea  MOV EBP,ESP
005178ec  SUB ESP,0x404
005178f2  MOV EAX,dword ptr [0x00749de0]   ; the cookie
005178f7  XOR EAX,EBP
005178f9  MOV dword ptr [EBP - 0x4],EAX
005178fc  MOV ECX,dword ptr [EBP + 0x8]
005178ff  PUSH 0x200
00517904  LEA EDX,[EBP - 0x204]
0051790a  CALL 0x00517804
0051790f  LEA EAX,[EBP + 0xc]
00517912  PUSH EAX
00517913  LEA EAX,[EBP - 0x204]
00517919  PUSH EAX
0051791a  LEA EAX,[EBP - 0x404]
00517920  PUSH EAX
00517921  CALL dword ptr [0x006cc4ac]
00517927  LEA ECX,[EBP - 0x404]
0051792d  CALL 0x005173ef
00517932  MOV ECX,dword ptr [EBP - 0x4]
00517935  XOR ECX,EBP
00517937  CALL 0x00681a48
0051793c  LEAVE
0051793d  RET
```

The frame is exactly the two buffers plus the cookie word: `0x200 + 0x200 + 4`
is the `0x404` the `SUB` reserves, and `[EBP-0x4]` sits at the top of it.
`[EBP+0xc]` is one word past the first stack word, so the third argument of the
indirect call is an address in the caller's frame. `FUN_00517804` returns through
`RET 0x4` at `0x517868`, so the count is gone before the three pushes that
follow; those three words and the indirect call's return word are what the window
below the frame shows. `FUN_005173ef` ends in a plain `RET` at `0x51740a`, and
the cookie check pushes over the same slot its return word used, so that slot
ends up holding `0x51793c`. `LEAVE` restores `ESP` from `EBP`, which is why the
wrapper needs no `ADD ESP` after any of the four calls. The pointer at `0x6cc4ac`
is filled by the loader; the file holds `0x303f78`, so the oracle stores its own
stand-in there and the wrapper's three stack words are the ones it pushed.

The oracle is `tools/emu/cookie_wrapper_5173ef.py`, with the four callees hooked:

```
cd tools/emu
.venv/bin/python cookie_wrapper_5173ef.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
```

The observables of a case are the four call records and their words, the seven
registers the wrapper leaves, the `ESP` the `RET` leaves, the `0x42c` bytes from
below the frame up to the cookie, a scratch buffer that stays put, and the
return word with the two stack words above the entry.

## `FUN_0051793e` (`cookie_wrapper_51740b`)

85 bytes, `0x51793e..0x517993` (`DumpBytes 0x51793e 0x517993 85`). The listing is
the one above with the addresses moved by `0x55` and one call changed:

```
0051795f  CALL 0x00517804                  ; the same prepare
00517976  CALL dword ptr [0x006cc4ac]      ; the same indirect call
00517982  CALL 0x0051740b                  ; instead of FUN_005173ef
0051798c  CALL 0x00681a48                  ; the cookie check
00517991  LEAVE
00517992  RET
```

`FUN_0051740b` is `PUSH 0x2010`, `PUSH [0x6cc848]`, `PUSH ECX`, `PUSH 0`,
`CALL dword ptr [0x6cc464]`, `XOR EAX,EAX`, `INC EAX`, `RET` — the same shape as
`FUN_005173ef` with a different constant, and it cleans nothing of its own, so the
hook takes no stack words. `XrefsTo 0x51793e` on 2026-12-10 lists
`004f5847` in `d2d_renderer_open_window`, `004f538b` in `d2d_renderer_start` and
`006b4d2e` in `FUN_006b4c90`.

The oracle is `tools/emu/cookie_wrapper_51740b.py`, with the same four observables
and the same 38 mutants as its twin.
