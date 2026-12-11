# SOURCE: the nonzero byte index — game.exe 1.14d

Rows of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`): `Disasm`
over the function's own range, `DumpBytes` for its bytes and `XrefsTo` over the
function. The **d2d** column is as in
[game-frontier.md](game-frontier.md). The two rows either side,
`FUN_0060b4b0` and `FUN_0060b530`, are in [frontier-ring.md](frontier-ring.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0060b5f0` | `nonzero_byte_index` | 65 bytes, no callee, one stack word, `RET 0x4`: `EDI` names a 0x104 byte destination and the incoming `EDX` a 256 byte source, and over 256 passes a nonzero source byte stores the running count at that index of the destination and the index at the running count of the stack word's list; `+0x100` of each takes 0x100 and the count. `XrefsTo 0x60b5f0` on 2026-12-10 lists no reference, call or data. `tools/emu/nonzero_byte_index.py` runs it | not compared |

## `FUN_0060b5f0` (`nonzero_byte_index`)

65 bytes, `0x60b5f0..0x60b630`, `55 8bec 53 8b5d08 56 8bf2 33c0 33c9 2bf7 …`
(`DumpBytes 0x60b5f0 0x60b634 0x10 /tmp/bk315-b.txt`; the `cc` bytes past the
`RET` are padding):

```
0060b5f0  PUSH EBP
0060b5f1  MOV EBP,ESP
0060b5f3  PUSH EBX
0060b5f4  MOV EBX,dword ptr [EBP + 0x8]    ; the stack word: the list
0060b5f7  PUSH ESI
0060b5f8  MOV ESI,EDX                       ; the source
0060b5fa  XOR EAX,EAX                       ; the index
0060b5fc  XOR ECX,ECX                       ; the count
0060b5fe  SUB ESI,EDI                       ; the source less the destination
0060b600  LEA EDX,[EAX + EDI*0x1]           ; the destination slot
0060b603  CMP byte ptr [ESI + EDX*0x1],0x0  ; the source byte
0060b607  JZ 0x0060b611
0060b609  MOV byte ptr [EDX],CL             ; the count at that index
0060b60b  MOV byte ptr [ECX + EBX*0x1],AL   ; the index at that count
0060b60e  ADD ECX,0x1
0060b611  ADD EAX,0x1
0060b614  CMP EAX,0x100
0060b619  JL 0x0060b600
0060b61b  MOV dword ptr [EDI + 0x100],0x100
0060b625  POP ESI
0060b626  MOV dword ptr [EBX + 0x100],ECX   ; the count
0060b62c  POP EBX
0060b62d  POP EBP
0060b62e  RET 0x4
```

The two buffers are walked by one index. `LEA EDX,[EAX + EDI*0x1]` forms the
destination slot, and the source load is `[ESI + EDX*0x1]` with `ESI` holding
`EDX - EDI` from the `SUB` at `0x60b5fe`, so that load lands on the incoming
`EDX` plus the index while the store lands on `EDI` plus it. A zero source byte
skips both stores and leaves the count alone, so the destination ends up holding
the position of each nonzero byte among the nonzero bytes before it, and the
list holds the index of each nonzero byte in order. The two dwords at `+0x100`
are the size of the destination's byte table and the count the list reached.

`XrefsTo 0x60b5f0` on 2026-12-10 lists no reference, call or data, so the entry
is reached from a table or from code Ghidra did not tie back.

The oracle is `tools/emu/nonzero_byte_index.py`:

```
cd tools/emu
.venv/bin/python nonzero_byte_index.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
.venv/bin/python nonzero_byte_index.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The case picks two buffers, one as the destination and one as the list, and
clears up to nine of the 256 source indices. The observables of a case are the
seven registers, `ESP`, the 0x20 bytes below and at the entry `ESP` (which hold
the saved `EBP`, `EBX` and `ESI` and the pushed stack word), the destination,
the list, the source and a guard buffer. The fixed cases walk a source with
no hole, one with no nonzero byte, the first and the last index, a middle run of
holes and a hole pattern that leaves 128 bytes set; the mutants cover the
pass count, the zero test, the two stores, the count, the two `+0x100` dwords,
the source base, the seven registers, the three saved registers, the `RET 0x4`
and the three buffers that must stay put. The two commands above print the case
and mutation totals.