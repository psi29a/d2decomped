# SOURCE: d2s merc fields — game.exe 1.14d

Row of `build/gaps/functions.tsv` that carried status `cited` on 2026-12-17
(`python3 tools/gaps.py`): `00568e60` (179 bytes) — module column PLAYER,
file column `PLAYER/?`, one caller, five callees, cited at
docs/research/re/d2s-header.md:23 ("The merc (`FUN_00568e60`): seed (+0xb3),
name index less the Hireling.txt row's NameFirst (+0xb7), type (+0xb9),
experience (+0xbb), flags (+0xaf: 0x10000 dead). Nothing without a hired
merc."). d2s-header.md:3 places the header build in `.\PLAYER\PlrSave2.cpp`.
The queue item that brought it here is BK738. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x568e60 0x568f20 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00568e60` | `d2s_merc_fields` | 179 bytes, `RET 4`: the player record in ECX, an id in EDX, one stack word, the header block being built. The owner's hireling (`FUN_00574ec0`, stack words 7 then 1); without one no field is written. The data record (`FUN_00574bd0`, ECX the id, EDX `[hireling+0xc]`) feeds `unit_stat_value(merc, 0xc, 0)` and the class dword at +0x8 into the Hireling.txt row lookup (`FUN_006562f0`, the record's +0x70 expansion word in ECX); a null row writes no field. Then the seed dword → +0xb3, the name index word → +0xb7 less the row's NameFirst word at +0x114 (16-bit wrap), the type word (the low word of the class dword) → +0xb9, the experience (`unit_stat_value(merc, 0xd, 0)`) → +0xbb and the flags dword at +0xaf zeroed, with 0x10000 OR'd in when the dead test (`FUN_005541b0`) is set. `XrefsTo 0x568e60` on 2026-12-17 lists one caller, `FUN_00568f20` at 0x56928e. `tools/emu/d2s_merc_fields.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md).

## `FUN_00568e60` (`d2s_merc_fields`)

179 bytes, `0x568e60..0x568f12`, `55 8b ec 51 53 56 57 6a 01 6a 07 8b …`
(read from the PE image at the file offset of `0x568e60`, 2026-12-17):

```
00568e60  PUSH EBP                       ; the frame base
00568e61  MOV EBP,ESP
00568e63  PUSH ECX                       ; the record
00568e64  PUSH EBX
00568e65  PUSH ESI
00568e66  PUSH EDI
00568e67  PUSH 0x1                       ; the lookup's second stack word
00568e69  PUSH 0x7                       ; the lookup's first stack word
00568e6b  MOV EBX,EDX                    ; the id
00568e6d  MOV ESI,ECX                    ; the record
00568e6f  CALL 0x00574ec0                ; the owner's hireling
00568e74  MOV EDI,EAX
00568e76  TEST EDI,EDI
00568e78  JZ 0x00568f0a                  ; no hired merc: the epilogue
00568e7e  MOV EDX,dword ptr [EDI + 0xc]
00568e81  MOV ECX,EBX                    ; the id
00568e83  CALL 0x00574bd0                ; the data record
00568e88  PUSH 0x0                       ; the stat layer 0
00568e8a  PUSH 0xc                       ; the stat id
00568e8c  PUSH EDI                       ; the merc
00568e8d  MOV EBX,EAX                    ; the data record
00568e8f  CALL 0x00625480                ; unit_stat_value(merc, 0xc, 0)
00568e94  MOV ECX,dword ptr [ESI + 0x70] ; the record's expansion word
00568e97  PUSH EAX                       ; the stat 0xc answer
00568e98  MOV EAX,dword ptr [EBX + 0x8]  ; the class, whole dword
00568e9b  PUSH EAX
00568e9c  PUSH ECX
00568e9d  CALL 0x006562f0                ; the Hireling.txt row
00568ea2  TEST EAX,EAX
00568ea4  MOV dword ptr [EBP + -0x4],EAX ; the saved row, over the saved ECX
00568ea7  JZ 0x00568f0a                  ; a null row: the epilogue
00568ea9  MOV EDX,dword ptr [EBX]        ; the seed
00568eab  MOV ESI,dword ptr [EBP + 0x8]  ; the header block
00568eae  MOV dword ptr [ESI + 0xb3],EDX ; the seed
00568eb4  MOVZX EAX,word ptr [EBX + 0x4] ; the name index
00568eb8  PUSH 0x0                       ; the stat layer 0
00568eba  MOV word ptr [ESI + 0xb7],AX   ; the name index
00568ec1  MOV CX,word ptr [EBX + 0x8]    ; the type, the low word
00568ec5  PUSH 0xd                       ; the stat id
00568ec7  PUSH EDI                       ; the merc
00568ec8  MOV word ptr [ESI + 0xb9],CX   ; the type
00568ecf  CALL 0x00625480                ; unit_stat_value(merc, 0xd, 0)
00568ed4  MOV EDX,dword ptr [EBP + -0x4] ; the saved row
00568ed7  MOV dword ptr [ESI + 0xbb],EAX ; the experience
00568edd  MOV dword ptr [ESI + 0xaf],0x0 ; the flags, zeroed
00568ee7  MOVZX EAX,word ptr [EDX + 0x114] ; the row's NameFirst
00568eee  SUB word ptr [ESI + 0xb7],AX   ; the name index less NameFirst
00568ef5  MOV ECX,EDI                    ; the merc
00568ef7  CALL 0x005541b0                ; the dead test
00568efc  TEST EAX,EAX
00568efe  JZ 0x00568f0a
00568f00  OR dword ptr [ESI + 0xaf],0x10000 ; the dead flag
00568f0a  POP EDI
00568f0b  POP ESI
00568f0c  POP EBX
00568f0d  MOV ESP,EBP
00568f0f  POP EBP
00568f10  RET 0x4                        ; the one stack word
```

Three widths matter. The class at +0x8 of the data record goes to the row
lookup as the whole dword (`0x568e98`, `MOV EAX,dword ptr`) while the type
store takes only the low word (`0x568ec1`, `MOV CX`), so a class carrying
bits above the word still reaches the lookup intact. The same `MOV CX`
partially rewrites ECX, which carries the expansion's high word under the
class's low word into the stat 0xd call. The name index is stored as a word
and then subtracted from the row's NameFirst word as a word (`0x568eee`,
`SUB word ptr`), so a name index below NameFirst wraps within 16 bits.

The frame tells the paths apart. The saved ECX slot at `[EBP-4]` holds the
incoming ECX on the no-hireling path, 0 on the null-row path and the row
pointer on the writing path (`0x568ea4` runs on the two later paths). The calls
leave their return words over the two pushed constants and the push slots:
`[E-0x18]` ends as 1 (path A), the stat 0xc answer (path B) and the dead
call's return word `0x568efc` (path C); `[E-0x24]` ends untouched (path A),
the row call's return word `0x568ea2` (path B) and the stat 0xd call's
return word `0x568ed4` (path C).

## Helpers

- The hireling lookup (`FUN_00574ec0`, no names.tsv row; collision.md:4498
  "It calls `00574ec0(game, player, 7, 0)` (the constant 7 is the pet type;
  its name is a lead)" and merc-ai.md:164 "the owner's hireling
  (FUN_00574ec0, index 7, flag 0); with none it returns without sending"):
  the record in ECX, the id in EDX, stack words 7 then 1, `RET 0x8` at
  `0x574f15`.
- The data record (`FUN_00574bd0`, no names.tsv row, no doc cite found):
  ECX = the incoming EDX (the id, `0x568e81`), EDX = `[hireling+0xc]`
  (`0x568e7e`), plain `RET` at `0x574c08`. Its answer is read at +0 (the
  seed), +0x4 (the name index) and +0x8 (the class) with no null test.
- `unit_stat_value` (`00625480`, names.tsv: "unit_stat_value(unit, stat id,
  layer 0)"): three stack words, the unit, the stat id and the layer,
  `RET 0xc`; the two calls here carry stat 0xc and 0xd with layer 0.
- The Hireling.txt row (`FUN_006562f0`, no names.tsv row; collision.md:1653
  "the mercenary's current-level Hireling.txt row (`FUN_006562f0`…)" and
  collision.md:4543 "Row fields read: `+0x8` class, `+0x14` seller class,
  `+0x114` / `+0x116` first / last name word"): ECX = the record's +0x70
  expansion word (collision.md:4534 "game +0x70 (expansion)"), the class
  dword and the stat 0xc answer as stack words, `RET 0xc` at `0x656303`.
  Here the row's +0x114 NameFirst word is the field read.
- The dead test (`005541b0`, no names.tsv row; combat.md:126 "the unit is
  dead (`FUN_005541b0`: a null unit, a player in…)" and bugs.md:129 "the
  dead test is the mode"): the merc in ECX, plain `RET`.

## Registers at the `RET`

EAX: the hireling answer on the no-hireling path (0), the row answer on the
null-row path (0) and the dead test's answer on the writing path — the last
call before the epilogue. ECX: the incoming ECX on path A, the expansion
word on path B (`0x568e94` is the last write of the expansion word before the null jump) and
the hireling on path C (`0x568ef5`). EDX: the incoming EDX on path A,
`[hireling+0xc]` on path B and the row pointer on path C (`0x568ed4` is the
last write). EBX, ESI, EDI and EBP come back as they went in: the pushes at
`0x568e63`..`0x568e66` are the pops at `0x568f0a`..`0x568f0f`. ESP lands on
the entry value plus 8; `RET 4` pops the return word and the stack word.

## The caller

`XrefsTo 0x568e60` on 2026-12-17 lists one site: `0056928e -> 00568e60
[UNCONDITIONAL_CALL]` in `FUN_00568f20`, the save-header writer
(d2s-header.md "Written"). The window `0x569283..0x56928e`:

```
00569283  LEA EDX,[EBP-0x154]            ; the header block on the caller's frame
00569289  PUSH EDX                       ; the one stack word
0056928a  MOV EDX,ESI
0056928c  MOV ECX,EDI
0056928e  CALL 0x00568e60
```

So the callee's ECX is the caller's EDI (the client record, whose +0x70 is
the expansion word) and its EDX is the caller's ESI (the id).

## Reproducing

```
cd tools/emu && .venv/bin/python d2s_merc_fields.py --exe /path/to/game.exe --mutation-check
```

40 cases and 56 planted defects, 14 of the cases fixed: the two no-hireling
shapes, the two null-row shapes (the stat 0xc answer kept for the frame
word, the expansion word large), and ten writing-path shapes (alive, dead, the
name below NameFirst wrapping, the class dword with bits above the word, the
name index equal to NameFirst, the large values on both sides of the 0x80
byte boundary, the expansion word 1, the dead answer large with the name
below NameFirst, the name 0 against a large NameFirst, and a null row with
the stat answer 0). The oracle hooks the five helpers as recorders — the
stub writes only EAX, ESP and the return word, so ECX, EDX, EBX, ESI and
EDI survive the call — and runs game.exe's own code for the body over the
record, hireling, data record, row and header blocks plus the frame
sentinels. It claims the two bail-outs, the store widths, the partial `MOV
CX` into the stat 0xd call's ECX, the 16-bit wrap, the flags zeroing and
the dead OR, the frame words the calls leave and the registers the RET
keeps per path.