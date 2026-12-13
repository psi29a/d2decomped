# FUN_00552840 — `object_row_populate`

One objects.txt row, placed through the row's own PopulateFn. ECX and EDX come in
as registers and one stack word (`ret 4`) carries the row index.

XrefsTo on 0x552840 gives no reference, and a byte scan of game.exe for the
little-endian address finds no pointer either (measured 2026-12-13), so nothing in
1.14d reaches it. `FUN_005528e0`, the function that follows it, has the same shape
and the same empty result. What it mirrors is `FUN_00552610`, the random object
group picker objects.md documents: that one takes the param from the objgroup
entry's byte at +0x20+j and requires it below 0x80, this one takes it from the byte
at `0x731bbd`.

## The disassembly (0x552840..0x5528d0)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x552840..0x55284b | `PUSH ECX` / `PUSH EBX` / `MOV EBX,EDX` / `PUSH EBX` / `MOV [EBP-4],ECX` | EDX kept in EBX, ECX kept in a local |
| 0x55284b..0x552852 | `CALL FUN_0061A1F0` / `TEST EAX,EAX` / `JZ 0x5528cc` | the real-level check objects.md reads in `FUN_00552560`'s eligibility; a 0 answer leaves with EAX 0 |
| 0x552854..0x55285f | `PUSH ESI` / `PUSH EDI` / `MOV EDI,[EBP+8]` / `PUSH EDI` / `CALL FUN_00640E90` / `MOV ESI,EAX` | the stack word is the row index; `objects_row` gives the row |
| 0x552861..0x552885 | `MOV AL,[ESI+0x1b2]` / `CMP AL,0xa` / `JC 0x55288a` / `PUSH 0xc7d` / `CALL FUN_00408090` / `PUSH EAX` / `PUSH 0x6cc837` / `CALL FUN_00408a60` / `ADD ESP,0xc` / `PUSH -0x1` / `CALL FUN_00681e09` | the row's PopulateFn index must sit below 0xa, unsigned; otherwise the error id 0xc7d |
| 0x55288a..0x552896 | `MOVZX EAX,AL` / `MOV EAX,[EAX*4+0x731d00]` / `TEST EAX,EAX` / `JZ 0x5528ca` | the ten-entry table function-ids.md line 55 tabulates; a null entry leaves with EAX 0 |
| 0x552898..0x5528a8 | `PUSH EAX` / `CALL dword ptr [0x6cc34c]` / `TEST EAX,EAX` / `JZ 0x5528aa` / `PUSH 0xc80` / `JMP 0x552870` | `IsBadCodePtr` on the entry; a non-zero answer takes the error id 0xc80 |
| 0x5528aa..0x5528c8 | `MOVZX ECX,byte ptr [0x731bbd]` / `MOVZX EAX,byte ptr [ESI+0x1b2]` / `MOV EAX,[EAX*4+0x731d00]` / `PUSH 0x64` / `PUSH EDI` / `PUSH ECX` / `MOV ECX,[EBP-4]` / `MOV EDX,EBX` / `CALL EAX` | the PopulateFn: ECX and EDX as they came in, and the stack words param, row index, density 0x64 |
| 0x5528ca..0x5528d0 | `POP EDI` / `POP ESI` / `POP EBX` / `MOV ESP,EBP` / `POP EBP` / `RET 0x4` | the PopulateFn's answer, or 0 when nothing ran |

The index byte is read twice, once for the bound test at 0x552867 and once for the
table lookup at 0x5528b8; nothing between the two writes the row, so the two reads
agree. The callee pops its three words, as the loop in `FUN_00552610` after its own
`CALL EAX` at 0x5527ee requires.

```sh
cd tools/emu
.venv/bin/python object_row_populate.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00552840` | `object_row_populate` | ECX and EDX in registers, one stack word the objects.txt row index (`ret 4`). `FUN_0061a1f0(EDX)` must answer non-zero, else 0 comes back; `objects_row` gives the row, whose byte at +0x1b2 must sit below 0xa (error id 0xc7d). The table at 0x731d00 then gives the PopulateFn: a null entry answers 0, `IsBadCodePtr` non-zero takes the error id 0xc80, and otherwise the entry runs with ECX and EDX as they came in and the stack words the byte at 0x731bbd, the row index and 0x64. No xref and no pointer in the file (measured 2026-12-13) | `components/game/objgroups.cpp` replays the PopulateFn picks of `FUN_00552610`; this row-index shape has no counterpart |

## What belongs to it

The three calls around the PopulateFn are the same three `FUN_00552610` makes, in
the same order, with the same bound test and the same two error ids offset by 0x3a
(0xc7d against 0xc43, 0xc80 against 0xc46). The difference is where the param
comes from: the objgroup entry's byte there, the global byte at 0x731bbd here.
`0x731bbc`, the byte beside it, is the level-gate value `FUN_00552610` compares
the row's +0x172 against (objects.md step 3c); the byte at 0x731bbd is read by
neither function that documents it.

The oracle hooks `FUN_0061a1f0`, `objects_row` and the `IsBadCodePtr` import slot,
plants a stub in the table entry and seeds 0x731bbd, then compares the answer, the
log of the four calls with their arguments and the error id taken. Eight fixed
shapes cover the level check at 0, the row bytes 0x80 and 0xa, an empty table
entry, `IsBadCodePtr` non-zero, a zero param with a zero row index and the last
slot with a negative answer; 13 planted model defects are caught by each of those,
so `--count 1` proves the same ground as the default run.