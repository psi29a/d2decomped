# SOURCE: the reply-word dispatch — game.exe 1.14d

Rows of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`): `Disasm`
over each function's own range, `DumpBytes` for its bytes, `XrefsTo` for its
references and its callees (`grep -nE '^0051c3' build/gaps/functions.tsv` lists
the rows). Three functions in the `0x51c3xx` block take an object in `ECX`,
store a global into it and answer with an entry of the per-id reply array
`0x882128`, the choice made from the reply word `0x8818c0`. The table getter is
`bnet_table_882128` (names.tsv:1430) and the word comes from
`logon_reply_word_2_get` ([src-logon-reply-words.md](src-logon-reply-words.md)).
The **d2d** column is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0051c320` | `logon_reply_word_pick` | 43 bytes, three callees. `FUN_00520b10` answers with the global `0x8822a4` and the answer lands in `[ECX]`. `FUN_0051a570` then gives the reply word, and `SUB EAX,0` / `SUB EAX,1` decide: the word 0 tail-jumps to `bnet_table_882128` with `CL = 0x3d`, the word 1 with `CL = 0x52`, and any other word answers 0 through `XOR EAX,EAX ; RET`. `XrefsTo 0x51c320` on 2026-12-09 lists one reference, the data word at `0x72fb04`, which is the slot `+0x64` of the API table at `0x72faa0` ([bnclient.md](bnclient.md) line 12). | not compared |

## `FUN_0051c320` (`logon_reply_word_pick`)

43 bytes, `0x51c320..0x51c34a` (`DumpBytes 0x51c320 0x51c34c 0x2c`; the `cc`
byte past the last `RET` is padding):

```
0051c320  PUSH ESI                       ; 56
0051c321  MOV ESI,ECX                    ; 8b f1
0051c323  CALL 0x00520b10                ; e8 e8 47 00 00
0051c328  MOV dword ptr [ESI],EAX        ; 89 06
0051c32a  CALL 0x0051a570                ; e8 41 e2 ff ff
0051c32f  SUB EAX,0x0                    ; 83 e8 00
0051c332  POP ESI                        ; 5e
0051c333  JZ 0x0051c344                  ; 74 0f
0051c335  SUB EAX,0x1                    ; 83 e8 01
0051c338  JZ 0x0051c33d                  ; 74 03
0051c33a  XOR EAX,EAX                    ; 33 c0
0051c33c  RET                            ; c3
0051c33d  MOV CL,0x52                    ; b1 52
0051c33f  JMP 0x00520bf0                 ; e9 ac 48 00 00
0051c344  MOV CL,0x3d                    ; b1 3d
0051c346  JMP 0x00520bf0                 ; e9 a5 48 00 00
```

The three callees are `FUN_00520b10` (`MOV EAX,[0x8822a4] ; RET`, six bytes, no
names.tsv row), `FUN_0051a570` (`logon_reply_word_2_get`) and `FUN_00520bf0`
(`bnet_table_882128`: `MOVZX EAX,CL` then `MOV EAX,[EAX*4 + 0x882128]`, the
per-id reply arrays bnclient.md line 161 calls them). `MOV CL,imm` replaces the
low byte only, so `ECX` still carries the object above the index when the tail
`JMP` runs, and `POP ESI` puts the incoming `ESI` back before either branch.

The oracle is `tools/emu/logon_reply_word_pick.py`, with the three callees
hooked:

```
cd tools/emu
.venv/bin/python logon_reply_word_pick.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
.venv/bin/python logon_reply_word_pick.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The observables are the calls the hooks saw (address, return word, `ESP` delta
from the entry, `ECX`), the object `ECX` points at and the three other object
buffers plus a scratch buffer that stay put, the 0x40 bytes below and at the
entry `ESP` (the `PUSH ESI` word and the return word of the second `CALL`), the
seven registers and the `ESP` the tail `JMP` or the `RET` leaves. The 12 fixed
cases walk twelve reply words, the first four of which are the two picks and the
two words that answer 0; the 39 mutants cover the three call records, the two
picks and the `ECX` they run with, the object word, the registers, the stack
windows, the heap buffers and the `ESP`.