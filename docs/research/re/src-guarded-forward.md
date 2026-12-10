# SOURCE: the guarded forward at `FUN_0051df90` — game.exe 1.14d

Rows of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`): `Disasm`
over the function's own range, `DumpBytes` for its bytes and `XrefsTo` over the
function and over its callee (`grep -nE '^0051d' build/gaps/functions.tsv` lists
the rows). One block guards a call with a null test on `ECX` and forwards two
words; neither this block nor its callee has a names.tsv row, and
`XrefsTo 0x51df90` on 2026-12-09 lists no reference, code or data, so the row
below claims the branch, the forwarded words and the answer. The **d2d** column
is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0051df90` | `guarded_forward` | 35 bytes, one callee, thiscall with two stack words and `RET 0x8`. `TEST ECX,ECX` / `JNZ`: the null branch answers 0 without calling. Otherwise `MOV EAX,[EBP+0xc]`, `PUSH EAX`, `PUSH EDX`, `MOV EDX,[EBP+0x8]`, `CALL 0x522ae0`, then `MOV EAX,0x1` — the answer is 1 whatever the callee gave. At the callee's entry `ECX` still holds the object, `EDX` holds the first argument, `[ESP+4]` is the incoming `EDX` and `[ESP+8]` the second argument. | not compared |

## `FUN_0051df90` (`guarded_forward`)

35 bytes, `558bec85c9750633c05dc20800 8b450c50528b5508e8364b0000 b801000000
5dc20800` with `cc` padding past the `RET` (`DumpBytes 0x51df90 0x51dfb4 0x10`):

```
0051df90  PUSH EBP
0051df91  MOV EBP,ESP
0051df93  TEST ECX,ECX
0051df95  JNZ 0x0051df9d
0051df97  XOR EAX,EAX              ; the null answer
0051df99  POP EBP
0051df9a  RET 0x8
0051df9d  MOV EAX,dword ptr [EBP + 0xc]
0051dfa0  PUSH EAX
0051dfa1  PUSH EDX
0051dfa2  MOV EDX,dword ptr [EBP + 0x8]
0051dfa5  CALL 0x00522ae0
0051dfaa  MOV EAX,0x1
0051dfaf  POP EBP
0051dfb0  RET 0x8
```

No `ADD ESP` follows the `CALL` and the function ends in `RET 0x8`, so the callee
cleans the two words it is given, which `FUN_00522ae0` does: it reads `[EBP+8]`
and `[EBP+0xc]` and returns through `RET 0x8` at `0x522ba7`. The callee is
`game-functions.tsv` row `00522ae0` and calls `FUN_00522650`, `FUN_005226d0`,
`FUN_00522980` and the import thunk at `0x681a48`
(`game-calls.tsv` rows 23269 to 23273). Its own meaning stays open here; `game-calls.tsv` lists
two other callers of it, `0051dfc0` and `0051e270`, and the packet senders of
[battlenet.md](../../design/battlenet.md) lines 51 to 70 name other addresses.

The oracle is `tools/emu/guarded_forward.py`, with `FUN_00522ae0` hooked:

```
cd tools/emu
.venv/bin/python guarded_forward.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
.venv/bin/python guarded_forward.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The observables of a case are the call the hook saw (address, the answer it was
told to give, the `ESP` delta from the entry, `ECX`, `EDX` and the two stack
words), the three registers the forward leaves besides those, the three object
buffers and a scratch buffer that stay put, the 0x40 bytes below and at the entry
`ESP` (the pushed `EBP`, the pushed pair and the `CALL` return word on the
non-null branch), and the `ESP` the `RET 0x8` leaves. The fixed cases combine
the null object with twelve argument triples and twelve callee answers; the
mutants cover the call record and its words, both answers, the registers, the
object and scratch buffers, the stack windows and the `ESP`. The `ok:` line
prints the fixed-case count and each mutant prints a `caught` line, so the totals
are the ones the commands above print, not a hand count.
