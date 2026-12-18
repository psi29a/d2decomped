# SOURCE: harem blocker spawn — game.exe 1.14d

Row `0059b710` (191 bytes) of `build/gaps/functions.tsv` carried status
`cited` on 2026-12-17 (`python3 tools/gaps.py`): module QUESTS, file
`Quests/a2q4.cpp`, one caller, three callees. The cites are the dispatch
table row at quest-object-event-dispatch.md:30 ("0x7a | walks for type 0xb;
match → FUN_0059b710 on the entry, EDX=event") and the harem blocker bullet
at quests-act2.md:56 ("spawns an invisible object (classId 0x13e) 2 west / 1
north of the player — or, if that spot is taken, at the player's own spot —
once per game (bPortalJerhynSpawned), unless Drognan's Summoner hint
(bDrognanSummonerHint) already fired; it records the spawned object's
GUID"). The oracle is `tools/emu/harem_blocker_spawn.py`; the queue item
that brought it here is BK740. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x59b710 0x59b7cf /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0059b710` | `harem_blocker_spawn` | 191 bytes, bare `RET`, the type 0xb chain entry in ECX and the event in EDX (its one caller `FUN_005449e0` at 0x544acf): the event's position is fetched (`FUN_00620870`, out pair on the frame); byte +0xe or byte +0x11 of the record at `[entry+0x18]` set → return. Else the record's timer word +0x40 is zeroed, x − 2 and y − 1 are stored at +0x20 / +0x24, and the object maker (`FUN_00555230`, fastcall type 2, class 0x13e, stack words x − 2, y − 1, `[entry+0x4]`, the `FUN_00620bb0` roomtype answer) runs; a 0 answer restores the raw y at +0x24 and retries once at (x − 2, y). A spawned object gets `OR [obj+0xc4],0x3000000`, the record's +0x11 byte is set to 1 and the object's +0xc word is recorded at +0x38. `XrefsTo 0x59b710` on 2026-12-17 lists one caller, `FUN_005449e0` at 0x544acf. `tools/emu/harem_blocker_spawn.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md). The name
is a Redivivus candidate (quests-act2.md gives `BlockHaremRoomForPlayerAccess`).

## `FUN_0059b710` (`harem_blocker_spawn`)

191 bytes, `0x59b710..0x59b7ce`, `55 8b ec 83 ec 08 53 56 57 8d 45 f8 …`
(read from the PE image at the file offset of `0x59b710`, 2026-12-17):

```
0059b710  PUSH EBP
0059b711  MOV EBP,ESP
0059b713  SUB ESP,0x8
0059b716  PUSH EBX
0059b717  PUSH ESI
0059b718  PUSH EDI
0059b719  LEA EAX,[EBP - 0x8]              ; the x/y pair of frame slots
0059b71c  MOV EDI,EDX                      ; the event
0059b71e  PUSH EAX                         ; the out pair, pushed first
0059b71f  MOV EBX,ECX                      ; the chain entry
0059b721  MOV ESI,[EBX + 0x18]             ; the blocker record
0059b724  PUSH EDI
0059b725  CALL 0x00620870                  ; unit_pos(event, out x y)
0059b72a  CMP byte ptr [ESI + 0xe],0x0     ; the hint byte
0059b72e  JNZ 0x0059b7c8
0059b734  CMP byte ptr [ESI + 0x11],0x0    ; the spawned marker
0059b738  JNZ 0x0059b7c8
0059b73e  MOV word ptr [ESI + 0x40],0x0    ; the timer word
0059b744  MOV ECX,[EBP - 0x8]
0059b747  PUSH 0x0
0059b749  ADD ECX,-0x2                     ; x - 2
0059b74c  PUSH 0x0
0059b74e  MOV [ESI + 0x20],ECX
0059b751  MOV EDX,[EBP - 0x4]
0059b754  PUSH 0x1
0059b756  ADD EDX,-0x1                     ; y - 1
0059b759  PUSH EDI
0059b75a  MOV [ESI + 0x24],EDX
0059b75d  CALL 0x00620bb0                  ; unit_roomtype(event, 1, 0, 0)
0059b762  MOV ECX,[ESI + 0x24]             ; y - 1
0059b765  MOV EDX,[ESI + 0x20]             ; x - 2
0059b768  PUSH EAX                         ; the roomtype answer
0059b769  MOV EAX,[EBX + 0x4]
0059b76c  PUSH EAX                         ; the entry's +0x4 word
0059b76d  PUSH ECX
0059b76e  PUSH EDX
0059b76f  MOV EDX,0x13e                    ; classId 0x13e
0059b774  MOV ECX,0x2
0059b779  CALL 0x00555230                  ; the object maker
0059b77e  TEST EAX,EAX
0059b780  JNZ 0x0059b7b4                   ; spawned: the flag block
0059b782  MOV EAX,[EBP - 0x4]
0059b785  PUSH 0x0
0059b787  PUSH 0x0
0059b789  PUSH 0x1
0059b78b  PUSH EDI
0059b78c  MOV [ESI + 0x24],EAX             ; the raw y back
0059b78f  CALL 0x00620bb0                  ; unit_roomtype again
0059b794  MOV ECX,[EBX + 0x4]
0059b797  MOV EDX,[ESI + 0x24]             ; the raw y
0059b79a  PUSH EAX                         ; the roomtype answer
0059b79b  MOV EAX,[ESI + 0x20]             ; x - 2
0059b79e  PUSH ECX
0059b79f  PUSH EDX
0059b7a0  PUSH EAX
0059b7a1  MOV EDX,0x13e
0059b7a6  MOV ECX,0x2
0059b7ab  CALL 0x00555230                  ; the maker at the raw spot
0059b7b0  TEST EAX,EAX
0059b7b2  JZ 0x0059b7c8                    ; still nothing: the epilogue
0059b7b4  OR dword ptr [EAX + 0xc4],0x3000000
0059b7be  MOV byte ptr [ESI + 0x11],0x1    ; the spawned marker
0059b7c2  MOV EAX,[EAX + 0xc]              ; the object's +0xc word
0059b7c5  MOV [ESI + 0x38],EAX             ; recorded in the record
0059b7c8  POP EDI
0059b7c9  POP ESI
0059b7ca  POP EBX
0059b7cb  MOV ESP,EBP
0059b7cd  POP EBP
0059b7ce  RET
```

Both gate bytes are read after the position fetch, so the pair is in the
frame even on the early exits. The maker's stack words land x − 2 lowest
(pushed last); the retry differs only in the y word, the raw value the
`ADD EDX,-0x1` had taken off. The flag block is shared by both attempts.

## Helpers

- `unit_pos` (`00620870`, names.tsv: "unit_pos(unit, out x y): type 2 / 4 /
  5 static path +0xc / +0x10, else FUN_006488c0 / FUN_00648900; null
  asserts (id 0x7ca)"): the event and the frame pair pointer; the oracle
  hooks it and writes the case's x/y pair through the out pointer.
- `unit_roomtype` (`00620bb0`, names.tsv: "2 / 4 / 5 static path +0, else
  FUN_00648a80(path); no path 0; null asserts (id 0x896)"): called with the
  event and the words 1, 0, 0; the oracle hooks it as a recorder.
- The object maker (`FUN_00555230`; furniture-theme-engine.md:28 "the
  object maker items.md and monsters.md describe, with ECX 2, EDX the …",
  drops.md:260 "FUN_00555230 makes the unit: two steps of the game
  seed"): fastcall type 2, class 0x13e, four stack words; the oracle hooks
  it as a recorder and scripts its answers as spawn pointers or 0.

## Registers at the `RET`

EAX: the `unit_pos` answer on both gate exits, the spawned object's +0xc
word after either successful attempt, 0 when the retry also answers 0. ECX:
the chain entry on the gate exits (the hooks write only EAX, ESP and the
return word), 2 after either maker call (`MOV ECX,0x2` at `0x59b774` /
`0x59b7a6` is the last write). EDX: the event on the gate exits, 0x13e
after either maker call. EBX, ESI, EDI and EBP come back as they went in:
the pushes at `0x59b716`..`0x59b718` are the pops at `0x59b7c8`..`0x59b7ca`.
ESP lands on the entry value plus 4; the bare `RET` pops the return word.

## The caller

`XrefsTo 0x59b710` on 2026-12-17 lists one site: `00544acf -> 0059b710
[UNCONDITIONAL_CALL]` in `FUN_005449e0` (`quest_object_event_dispatch`,
names.tsv). The walk window `0x544aac..0x544acf`:

```
00544aac  MOV ECX,[ESI]                    ; the first chain node
00544ab6  CMP dword ptr [ECX],0xb          ; LOOP: the type 0xb test
00544ab9  JZ 0x00544acc                    ; match: the call
00544abb  MOV ECX,[ECX + 0xf4]             ; the next node
00544ac1  TEST ECX,ECX
00544ac3  JNZ 0x00544ab6
00544acc  MOV EDX,[EBP - 0x4]              ; the event
00544acf  CALL 0x0059b710
```

So ECX is the matched type 0xb chain entry and EDX the event, as the
dispatch table row (quest-object-event-dispatch.md:30, code 0x7a) says.

## Reproducing

```
cd tools/emu && .venv/bin/python harem_blocker_spawn.py --exe /path/to/game.exe --mutation-check
```

40 cases and 53 planted defects, 16 of the cases fixed: the two gate exits
(the position still fetched first), the first maker attempt succeeding, the
retry succeeding at the raw y, both attempts failing, the values on both
sides of the 0x80 byte boundary, the x − 2 / y − 1 stores wrapping, the
timer word starting set, the entry's +0x4 word being 0, differing roomtype
answers between the attempts, the spawned object's +0xc word being 0, the
position 0, 0 and a large `unit_pos` answer. The oracle runs game.exe's own
code for the body over the fake chain entry, blocker record, event and the
two fake spawned objects, with frame sentinels and the words above the
entry ESP; it claims the gate bytes, the timer zeroing, the two stores, the
attempt order and its argument words, the flag OR, the marker byte, the
recorded +0xc word and the registers the `RET` keeps per path.
