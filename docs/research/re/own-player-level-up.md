# SOURCE: own player level up — game.exe 1.14d

Row `0045d3e0` (197 bytes) of `build/gaps/functions.tsv` carried status
`cited` on 2026-12-18 (`python3 tools/gaps.py`): module GAME, file
`GAME/SCmd.cpp`, one caller, eight callees. The cite is the stat-12 bullet
at net-packets.md:431 ("stat 12 (level) fires the level-up event
(`FUN_0045d3b0` → `FUN_004c1bc0(0x47)`, the own player also
`FUN_0045d3e0`) and refreshes the panel (`FUN_004c1c10`)"). The oracle is
`tools/emu/own_player_level_up.py`; the queue item that brought it here is
BK742. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x45d3e0 0x45d4a5 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045d3e0` | `own_player_level_up` | 197 bytes, bare `RET`, the own player's unit in ECX (its one caller `FUN_0045d4b0` at 0x45d502): a null unit or a null inventory (`[unit+0x60]`) exits at once. Else the two selected-skill id words (sign extended) are read through the skill list header at `[unit+0xa8]` (+8 / +0xc selections, each dereferenced once for its record's word), the inventory is walked (`FUN_0063b2c0` / `FUN_0063dfa0` / `FUN_0063dfd0`) and each type 4 item goes through `FUN_00625820(item, &layer)`; a non-zero answer runs `FUN_006277f0(unit, item)` then `FUN_00627910(unit, item, layer)`. The tail resets both selections with `FUN_00643bc0(unit, id, -1)` and `FUN_00643c50(unit, id, -1)`. `XrefsTo 0x45d3e0` on 2026-12-18 lists one caller, `FUN_0045d4b0` at 0x45d502. `tools/emu/own_player_level_up.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md). The gaps
row places the function in GAME/SCmd.cpp; the name is this row's.

## `FUN_0045d3e0` (`own_player_level_up`)

197 bytes, `0x45d3e0..0x45d4a4`, `55 8b ec 83 ec 0c 53 57 8b d9 33 ff 3b df 0f 84 …`
(read from the PE image at the file offset of `0x45d3e0`, 2026-12-18):

```
0045d3e0  PUSH EBP
0045d3e1  MOV EBP,ESP
0045d3e3  SUB ESP,0xc
0045d3e6  PUSH EBX
0045d3e7  PUSH EDI
0045d3e8  MOV EBX,ECX                      ; the unit
0045d3ea  XOR EDI,EDI
0045d3ec  CMP EBX,EDI
0045d3ee  JZ 0x0045d49f                    ; a null unit: the epilogue
0045d3f4  MOV EDX,[EBX + 0x60]             ; the inventory
0045d3f7  CMP EDX,EDI
0045d3f9  JZ 0x0045d49f                    ; a null inventory: the epilogue
0045d3ff  MOV ECX,[EBX + 0xa8]             ; the skill list header
0045d405  MOV EAX,[ECX + 0x8]              ; the left selection
0045d408  CMP EAX,EDI
0045d40a  JZ 0x0045d416
0045d40c  MOV EAX,[EAX]                    ; its record
0045d40e  MOVSX EAX,word ptr [EAX]         ; the id word
0045d411  MOV [EBP - 0x8],EAX              ; local1
0045d414  JMP 0x0045d419
0045d416  MOV [EBP - 0x8],EDI              ; or 0
0045d419  MOV ECX,[ECX + 0xc]              ; the right selection
0045d41c  CMP ECX,EDI
0045d41e  JZ 0x0045d42a
0045d420  MOV ECX,[ECX]                    ; its record
0045d422  MOVSX EAX,word ptr [ECX]         ; the id word
0045d425  MOV [EBP - 0xc],EAX              ; local2
0045d428  JMP 0x0045d42d
0045d42a  MOV [EBP - 0xc],EDI              ; or 0
0045d42d  PUSH ESI
0045d42e  PUSH EDX                         ; the inventory
0045d42f  CALL 0x0063b2c0                  ; inv_first(inventory)
0045d434  MOV ESI,EAX                      ; the list head
0045d436  CMP ESI,EDI
0045d438  JZ 0x0045d486                    ; an empty list: the tail
0045d43a  LEA EBX,[EBX]
0045d440  PUSH ESI                         ; LOOP: the node
0045d441  CALL 0x0063dfa0                  ; inv_next(node)
0045d446  PUSH ESI
0045d447  MOV EDI,EAX                      ; the next node
0045d449  CALL 0x0063dfd0                  ; inv_item(node)
0045d44e  MOV ESI,EAX                      ; the item
0045d450  TEST ESI,ESI
0045d452  MOV dword ptr [EBP - 0x4],0x0    ; local3 = 0, each round
0045d459  JZ 0x0045d480
0045d45b  CMP dword ptr [ESI],0x4          ; the item type
0045d45e  JNZ 0x0045d480
0045d460  LEA ECX,[EBP - 0x4]              ; the out word, local3
0045d463  PUSH ECX
0045d464  PUSH ESI
0045d465  CALL 0x00625820                  ; the owner lookup(item, &layer)
0045d46a  TEST EAX,EAX
0045d46c  JZ 0x0045d480
0045d46e  PUSH ESI
0045d46f  PUSH EBX
0045d470  CALL 0x006277f0                  ; detach(unit, item)
0045d475  MOV EDX,[EBP - 0x4]              ; the layer the lookup wrote
0045d478  PUSH EDX
0045d479  PUSH ESI
0045d47a  PUSH EBX
0045d47b  CALL 0x00627910                  ; reattach(unit, item, layer)
0045d480  TEST EDI,EDI
0045d482  MOV ESI,EDI
0045d484  JNZ 0x0045d440                   ; on to the next node
0045d486  MOV EAX,[EBP - 0x8]              ; TAIL: local1
0045d489  PUSH -0x1
0045d48b  PUSH EAX
0045d48c  PUSH EBX
0045d48d  CALL 0x00643bc0                  ; the left skill set(unit, id, -1)
0045d492  MOV ECX,[EBP - 0xc]              ; local2
0045d495  PUSH -0x1
0045d497  PUSH ECX
0045d498  PUSH EBX
0045d499  CALL 0x00643c50                  ; the right skill set(unit, id, -1)
0045d49e  POP ESI
0045d49f  POP EDI
0045d4a0  POP EBX
0045d4a1  MOV ESP,EBP
0045d4a3  POP EBP
0045d4a4  RET
```

The two null gates exit at `0x45d49f`, past the `POP ESI` of `0x45d49e`:
ESI was pushed at `0x45d42d`, after both gates, so the epilogue of an early
exit pops only EDI and EBX. The id words are read once through each
selection (selection pointer → record pointer → the word at the record);
`MOVSX` sign extends them into the frame words local1 / local2. The walk's
per-round local3 reset sits between the `TEST` and its `JZ`, so a round
whose entry holds no item still zeroes it. The out word only matters when
the owner lookup answers non-zero: `MOV EDX,[EBP - 0x4]` at `0x45d475`
carries the layer the lookup wrote into the reattach. The two tail calls
push level −1 and the stored id words; the right call runs last and is the
last writer of the four scratch words the callees leave below the frame.

## Helpers

- The inventory walk trio (`0063b2c0` / `0063dfa0` / `0063dfd0`;
  npc-menu.md:306 "it walks that inventory (`FUN_0063b2c0`/`FUN_0063dfa0`/
  `FUN_0063dfd0`, as `FUN_0063aaf0` and `FUN_0055f500` do", also
  player-frontier.md:89 and collision.md:4513): the list head of the
  inventory, the next node of a node, the item a node holds; the oracle
  hooks them as recorders and scripts the answers.
- The owner lookup (`FUN_00625820`; npc-menu.md:309 "whose
  `FUN_00625820(item, &layer)` finds an attached stat list", also
  stats.md:428 and collision.md:4517): the item and the out pointer on the
  stack; the answer is the stat list, written through the pointer only
  when non-zero; the oracle scripts the answers and the out words.
- The detach / reattach pair (`FUN_006277f0` / `FUN_00627910`;
  npc-menu.md:310 "detaches it from the merc (`FUN_006277f0(merc, item)`)
  and reattaches it at that same layer (`FUN_00627910(merc, item, layer)`)
  — the same detach/relink idiom `FUN_0055f500` uses", also units.md:346
  "Put on (`FUN_00627910`), an item's list joins its wearer's"); the
  oracle hooks them as recorders.
- The two selected-skill setters (`FUN_00643bc0` / `FUN_00643c50`;
  skills.md:2877 "The list header holds three selected-skill pointers: +8
  (cleared with FUN_00643bc0(unit, 0, -1)), +0xc (FUN_00643c50(unit, 0,
  -1))", also skills-frontier.md:124): unit, id word, level −1; the oracle
  hooks them as recorders and scripts their answers.

## Registers at the `RET`

EAX: the incoming value on both gate exits, the right setter's answer on
the walk paths (nothing writes EAX between `CALL 0x00643c50` and the
`RET`). ECX: 0 on the null unit exit (the incoming unit), the unit on the
null inventory exit, local2 on the walk paths (the `MOV ECX,[EBP - 0xc]`
of `0x45d492` is the last write; the hooks keep the other registers). EDX:
the incoming value on the null unit exit, 0 on the null inventory exit,
the inventory value when no item ran the detach / reattach pair, else the
layer the last processed item's lookup wrote (`MOV EDX,[EBP - 0x4]` at
`0x45d475`). ESI, EDI, EBX and EBP come back as they went in on the walk
paths (the pushes of `0x45d3e6` / `0x45d3e7` / `0x45d42d` are the pops of
`0x45d49e`..`0x45d4a0`); the gate exits start at the `POP EDI` of
`0x45d49f`, the `POP ESI` sitting behind them. ESP lands
on the entry value plus 4; the bare `RET` pops the return word.

## The caller

`XrefsTo 0x45d3e0` on 2026-12-18 lists one site: `0045d502 -> 0045d3e0
[UNCONDITIONAL_CALL]` in `FUN_0045d4b0` (the stat packet row; the gaps row
marks it `ported`, apps/d2d/netgame.cpp:409). The stat-12 window
`0x45d4ed..0x45d50f`:

```
0045d4ed  CALL 0x00463dd0
0045d4f2  CALL 0x0045d3b0                  ; the level-up event
0045d4f7  CALL 0x00463dd0
0045d4fc  CMP ESI,EAX
0045d4fe  JNZ 0x0045d50e
0045d500  MOV ECX,ESI
0045d502  CALL 0x0045d3e0                  ; the own player
0045d507  MOV ECX,ESI
0045d509  CALL 0x004c1c10                  ; the panel refresh
0045d50e  POP EBP
0045d50f  RET 0x4
```

ESI is the unit and ECX carries it into the call, as net-packets.md:429
describes ("stat 12 (level) fires the level-up event … the own player also
`FUN_0045d3e0`) and refreshes the panel (`FUN_004c1c10`)").

## Reproducing

```
cd tools/emu && .venv/bin/python own_player_level_up.py --exe /path/to/game.exe --mutation-check
```

40 cases and 54 planted defects, 16 of the cases fixed: the null unit, the
null inventory, the empty list (the tail still runs), one round whose
entry holds no item, whose item is not type 4, and whose owner lookup
answers 0, the detach / reattach round, two and three rounds with mixed
types, both id words negative once sign extended, a null left selection,
a record read straddling a dword boundary at offsets 2 and 3, the id word
0xFFFF with large tail answers, an inventory value the fake blocks do not
back, and a null right selection. The oracle runs game.exe's own code for
the body over the fake unit, skill list header, selection nodes, records,
inventory nodes and items, with frame sentinels and the words above the
entry ESP; it claims the two null gates, the sign extended id words and
their 0 fallbacks, the walk order and its argument words, the type 4 gate,
the per-round local3 reset, the owner answer gating the detach / reattach
pair, the layer word the reattach carries, the two tail calls with their
−1 levels, the scratch words the calls leave below the frame and the
registers the `RET` keeps per path.