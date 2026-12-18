# SOURCE: inactive unit remove — game.exe 1.14d

Row of `build/gaps/functions.tsv` that carried status `cited` on 2026-12-17
(`python3 tools/gaps.py`): `00543140` (175 bytes) — source column UNIT,
`UNIT/SUnitInactive.cpp`, cited at collision.md:5212 ("Callers: FUN_00541c50
from FUN_00543140"), quests-act1.md:467 ("if !+0x61: FUN_00543140(game, 1,
0x92, 0)") and quests-act1.md:1103 ("FUN_00543140 drops the stored inactive
monster 0x92"). The queue item that brought it here is BK737. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x543140 0x5431f0 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00543140` | `inactive_unit_remove` | 175 bytes, `RET 8`: the game in ECX, the unit type word in DX, two stack words, the class id then the act. Type word 1 delegates to the monster-record drop `FUN_00541c50` (AL act, EDI game, BX class) and nothing else runs; any other type walks the act's inactive list at `game+0xd8` — nodes through +0x14, each node's unit-record chain at +0x10, records through +0x30 — and unlinks the first record whose +8 equals the type word and +0xc equals the class id (head or the previous record's +0x30), then frees it through the wrapper `FUN_0040b480` (pool at game+0x1c, file literal `0x6e0bc8`, line `0x324`); one record per call. `XrefsTo 0x543140` on 2026-12-17 lists five call sites in four callers, each passing type 1. `tools/emu/inactive_unit_remove.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md).

## `FUN_00543140` (`inactive_unit_remove`)

175 bytes, `0x543140..0x5431ee`, `55 8b ec 83 ec 08 53 57 66 8b fa 66 83 ff
01 66 89 7d fc 89 4d f8 75 15 8a 45 0c 8b 5d 08 8b f9 e8 eb ea ff ff 5f 5b
8b e5 5d c2 08 00 0f b6 45 …` (read from the PE image at the file offset of
`0x543140`, 2026-12-17):

```
00543140  PUSH EBP                       ; the frame base
00543141  MOV EBP,ESP
00543143  SUB ESP,0x8                    ; the two saved words
00543146  PUSH EBX
00543147  PUSH EDI
00543148  MOV DI,DX                      ; the type word
0054314b  CMP DI,0x1
0054314f  MOV word ptr [EBP + -0x4],DI   ; the saved type word
00543153  MOV dword ptr [EBP + -0x8],ECX ; the saved game
00543156  JNZ 0x0054316d                 ; type != 1: the scan
00543158  MOV AL,byte ptr [EBP + 0xc]    ; the act byte
0054315b  MOV EBX,dword ptr [EBP + 0x8]  ; the class id
0054315e  MOV EDI,ECX                    ; the game
00543160  CALL 0x00541c50                ; the monster-record drop
00543165  POP EDI
00543166  POP EBX
00543167  MOV ESP,EBP
00543169  POP EBP
0054316a  RET 0x8                        ; the delegation epilogue
0054316d  MOVZX EAX,byte ptr [EBP + 0xc] ; the act byte
00543171  PUSH ESI
00543172  MOV ESI,dword ptr [ECX + EAX*0x4 + 0xd8] ; pInactiveUnitList[act]
00543179  TEST ESI,ESI
0054317b  JZ 0x005431e6                  ; a null head skips the scan
0054317d  MOV EDX,dword ptr [EBP + 0x8]  ; the class, reloaded once
00543180  MOV EAX,dword ptr [ESI + 0x10] ; the node's record chain head
00543183  XOR EBX,EBX                    ; the previous, none yet
00543185  TEST EAX,EAX
00543187  JZ 0x005431aa                  ; empty chain: the next node
00543189  MOVZX ECX,DI                   ; the type key, once per chain
0054318c  LEA ESP,[ESP]                  ; the no-op the frame leaves in
00543190  CMP dword ptr [EAX + 0x8],ECX  ; the record type, whole dword
00543193  JNZ 0x0054319d
00543195  MOVZX EDI,DX                   ; the class key, zero-extended
00543198  CMP dword ptr [EAX + 0xc],EDI
0054319b  JZ 0x005431ba                  ; both keys hit: the unlink
0054319d  MOV EBX,EAX
0054319f  MOV EAX,dword ptr [EAX + 0x30]
005431a2  TEST EAX,EAX
005431a4  JNZ 0x00543190                 ; the loop re-enters at the CMP
005431a6  MOV DI,word ptr [EBP + -0x4]   ; the saved word restored
005431aa  MOV ESI,dword ptr [ESI + 0x14] ; the next node
005431ad  TEST ESI,ESI
005431af  JNZ 0x00543180
005431b1  POP ESI
005431b2  POP EDI
005431b3  POP EBX
005431b4  MOV ESP,EBP
005431b6  POP EBP
005431b7  RET 0x8                        ; the scan epilogue, no record gone
005431ba  CMP EAX,dword ptr [ESI + 0x10] ; the chain head?
005431bd  JNZ 0x005431c7
005431bf  MOV ECX,dword ptr [EAX + 0x30]
005431c2  MOV dword ptr [ESI + 0x10],ECX ; the head takes the record's next
005431c5  JMP 0x005431cd
005431c7  MOV EDX,dword ptr [EAX + 0x30]
005431ca  MOV dword ptr [EBX + 0x30],EDX ; the previous takes the next
005431cd  PUSH 0x0
005431cf  MOV EDX,EAX                    ; EDX = the record
005431d1  MOV EAX,dword ptr [EBP + -0x8] ; the saved game
005431d4  MOV ECX,dword ptr [EAX + 0x1c] ; the pool
005431d7  PUSH 0x324                     ; the source line
005431dc  PUSH 0x6e0bc8                  ; ".\UNIT\SUnitInactive.cpp"
005431e1  CALL 0x0040b480                ; the free wrapper
005431e6  POP ESI
005431e7  POP EDI
005431e8  POP EBX
005431e9  MOV ESP,EBP
005431eb  POP EBP
005431ec  RET 0x8                        ; the scan epilogue, one record gone
```

The two compares read different widths. The type key loads once per chain
(`0x543189`, zero-extended DI) and the back edge at `0x5431a4` re-enters at
the CMP, so the `MOVZX EDI,DX` at `0x543195` rewrites DI with the class key
and nothing inside the chain reads it back; `0x5431a6` restores the saved
word before the next node loads. The record type at +8 compares against the
zero-extended type word as a whole dword, so a record carrying `0x00020002`
does not match type 2; the class at +0xc compares against the zero-extended
DX, so a class carrying bits above the word still matches a record holding
the low word.

## Helpers

- The drop (`FUN_00541c50`, no names.tsv row; collision.md batch 28,
  `0x541c50`..`0x541cca`): server side, **AL** act, **EDI** game, **BX**
  class id, plain `RET`. It walks each node of the act's list
  (`game+0xd8+act*4`, `node+0x14` next) and in each node its monster chain;
  the first record whose `+8` equals the zero-extended `BX` is unlinked (head
  or previous `+0x58`), its minion list and spawn-point list clear, and the
  record is freed (line `0x8c`). One record leaves per call. The delegation
  hands over the act byte in AL, the class in EBX and the game in EDI, as
  read at `0x543158`..`0x54315e`.
- The free wrapper (`FUN_0040b480`, no names.tsv row; the `00543080`
  `inactive_unit_lists_free` row describes the same wrapper): the pool in ECX
  (`[game+0x1c]`, loaded at `0x5431d4`), the target in EDX (the record,
  `0x5431cf`) and three stack words — 0, the line `0x324` and the file
  literal `0x6e0bc8` (`.\UNIT\SUnitInactive.cpp`; the oracle reads the string
  back at run time).

## Globals

The scan reads `pInactiveUnitList[act]` from `game+0xd8` (the table
collision.md:5205 and the `00543080` row cite) and the pool from `game+0x1c`;
the file literal sits at `0x6e0bc8`. The walk reads node +0x10 and +0x14 and
record +8, +0xc and +0x30. The writes are the unlink (the head node's +0x10
or the previous record's +0x30) and the frame slots; the records and nodes
themselves stay where the lists point.

## Registers at the `RET`

EAX: the drop's answer on the delegation (hooked, see Reproducing), the free
wrapper's answer when the scan drops a record, the act byte when the list
head is null — `0x54316d` loads it and `0x54317b` jumps past the reload —
and 0 when the walk ran to its end, the chain walk leaving the null next in
EAX. ECX: the game on the delegation and the null-head path, the pool
(`[game+0x1c]`) when a record was dropped, and the zero-extended type word
when the walk ran — `0x543189` is the last write, and no chain visited
leaves the game in place. EDX: the type word on the delegation and the
null-head path (the class reload at `0x54317d` sits behind the null jump),
the class id when the walk ran, and the dropped record when the free ran
(`0x5431cf` is the last write). EBX, ESI, EDI and EBP come back as they went
in: the pushes at `0x543146`/`0x543147` and the scan's `0x543171` are the
pops at the epilogues `0x5431b1` and `0x5431e6`. ESP lands on the entry
value plus 12 (the `RET 8` pops the return word and the two stack words).

## The callers

`XrefsTo 0x543140` on 2026-12-17 lists five sites in four callers; no names.tsv
row names the four, so they are described by address and by the docs that cite
them:

- `FUN_0058c000` (the Ancient sweep; quests-act5.md:235 "a portal open
  (+0xc > 0) puts it back instead (`FUN_0058c000`)" and quests-act5.md:404
  "the Ancients still made are removed"): window `0x58c036..0x58c048` — the
  word at `[EBP-4]` plus `0x21c` pushed as the class, 4 pushed as the act,
  EDX = 1 and ECX = EBX, the game; the call at `0x58c048`.
- `FUN_00596ca0` (Tristram Cain; quests-act1.md:459 "**FUN_00596ca0(resolve,
  removeTristCain)**, EDI = rec" and quests-act1.md:1103 "drops the stored
  inactive monster 0x92"): window `0x596d44..0x596d50` — `[EDI+4]`, the game,
  in ECX, 0 pushed as the act and `0x92` as the class, EDX = EBX = 1; the
  call at `0x596d50`.
- `FUN_005893e0` (town Anya and Nihlathak removed; quests-act5.md:154 "town
  Anya removed unless home, town Nihlathak removed" and town-npcs.md:276
  "Nihlathak's leave FUN_00589340 / FUN_005893e0"): two sites — `0x58949c`
  pushes 4 as the act and `0x200` as the class, `0x589515` pushes 4 and
  `0x202`, both with `[EDI+4]` in ECX and EDX = 1.
- `FUN_00589580` (Malah's resistance scroll; quests.md:1101 "Malah gives the
  resistance scroll before Anya's reward (`FUN_00589580`)"): window
  `0x58979e..0x5897ad` — 4 pushed as the act and `0x20f` as the class,
  `[EDI+4]` in ECX, EDX = 1; the call at `0x5897ad`.

The four callers pass type 1, so the traced callers take the delegation; the
scan path is what the oracle models from the bytes as written.

## Reproducing

```
cd tools/emu && .venv/bin/python inactive_unit_remove.py --exe /path/to/game.exe --mutation-check
```

40 cases and 50 planted defects, 16 of the cases fixed: the three delegation
shapes (the quest id behind the Ancient sweep, the type word carrying bits
above the word, act 4), the null head, the empty chain, the four-record chain
matching none, the head and mid-chain matches, the two width shapes (record
type carrying bits above the word; class carrying bits above the word with
the record holding the low word), both widths wrong at once, the two-node
chains with the match in the second node and with no match, the type-0 match,
the head unlink with a record behind it, and the late match after a class
miss and a type miss. The oracle hooks the drop (`FUN_00541c50`) and the free
wrapper (`FUN_0040b480`) as recorders — the stub writes only EAX, ESP and the
return word, so ECX, EDX, EBX, ESI and EDI survive the call — and runs
game.exe's own code for the body over the game block, the node block, the
record block and the frame sentinels. It claims the path split, the keys each
record is compared against, the unlink slot, the words the free call pushes
over the frame and the registers the RET keeps.
