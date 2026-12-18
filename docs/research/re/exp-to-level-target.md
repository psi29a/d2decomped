# SOURCE: exp to level target — game.exe 1.14d

Row `0057eb10` (244 bytes) of `build/gaps/functions.tsv` carried status
`cited` on 2026-12-18 (`python3 tools/gaps.py`): the module and file columns
empty, two callers, nine callees, one ported caller. The cites are
char-panel.md:340 (the server chain from the experience add `FUN_0057e510`
to `FUN_0057eb10` and the level-up `FUN_00570880`),
clamped-table-value-forward.md:4, :9 and :24-25 (the forwarder's table row
and its 2026-12-09 reading of the player side, which left "its monster-side
branch ... not traced") and stats.md:66 and :85 (unit_start_stats, whose
closing words are the shorthand `FUN_0057eb10(DAT_006e1520[n])`);
game-srcfiles.tsv:781 places the callee `FUN_0057e860` in UNIT/SUnitDmg.cpp,
the file the queue item BK752 lists. The oracle is
`tools/emu/exp_to_level_target.py`. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x57eb10 0x57ec10 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0057eb10` | `exp_to_level_target` | 244 bytes, ECX the game, EDX the unit, one stack word (the level target), `RET 4`, no return value. A null unit or a unit type outside 0 and 1 leaves; the level (stat 0xc) at or above the target leaves. A player (type 0) with exp (stat 0xd) under `FUN_00611800(class, target)` adds the shortfall through `FUN_0057e510(game, level, shortfall)`. A monster (type 1) with a type-0 owner, under the cap `FUN_00611830(0)`, looks the Hireling record (`FUN_00574bd0`) and row (`FUN_006562f0`) up and adds the difference between `FUN_00663790(target, row +0x20)` and stat 0xd through `FUN_0057e860(game, owner, level)`. `XrefsTo 0x57eb10` on 2026-12-18 lists two call sites: `FUN_005706d0` at 0x57083e and `FUN_005706a0` at 0x5706c7. `tools/emu/exp_to_level_target.py` runs it | no counterpart |

The **d2d** column is as in [game-frontier.md](game-frontier.md). The name
says what the stack word is and what the body does with it: the word is the
level target — clamped-table-value-forward.md:25 reads "the picked table
value plays the part of a level target" — and the body raises the unit's
experience up to it, the player side through the shortfall add, the monster
side through the Hireling difference. The monster side's pieces are the ones
tools/emu/merc_levelup.py reads for `FUN_0057e990`: the Hireling record Id
at +8 (its `FUN_00574bd0` hook), the expansion word at game+0x70, the row's
ExpPerLvl at +0x20 and `FUN_00663790`'s (L + 1) x L x L x per; drops.md:1015
("A monster's owner") is `FUN_0058f0d0`.

## `FUN_0057eb10` (`exp_to_level_target`)

244 bytes per the gaps row, `0x57eb10..0x57ec01`. Head bytes
`55 8b ec 83 ec 0c 56 8b f2 85 f6 89 4d fc 0f 84 d9 00 00 00 8b 06 85 c0
74 09 83 f8 01 0f 85 ca` (read from the PE image at the file offset of
`0x57eb10`, 2026-12-18):

```
0057eb10  PUSH EBP / MOV EBP,ESP / SUB ESP,0xc / PUSH ESI
0057eb17  MOV ESI,EDX / TEST ESI,ESI / MOV [EBP-4],ECX / JZ 0x57ebfd  ; null unit
0057eb24  MOV EAX,[ESI] / TEST EAX,EAX / JZ 0x57eb33 / CMP EAX,1 / JNZ 0x57ebfd
0057eb33  PUSH EBX / PUSH 0 / PUSH 0xc / PUSH ESI
0057eb39  CALL 0x6253b0 / MOV EBX,EAX                 ; the level, stat 0xc
0057eb40  CMP [EBP+8],EBX / MOV [EBP-8],EBX / JLE 0x57ebfc  ; target <= level, signed
0057eb4c  CMP [ESI],0 / PUSH EDI / JNZ 0x57eb8c       ; type 1 goes to the monster side
0057eb52  MOV EBX,[ESI+4]                             ; the class
0057eb55  PUSH 0 / PUSH 0xd / PUSH ESI / CALL 0x6253b0 / MOV EDI,EAX  ; exp, stat 0xd
0057eb61  MOV EAX,[EBP+8] / PUSH EAX / PUSH EBX / CALL 0x611800       ; need at the target
0057eb6b  CMP EAX,EDI / JBE 0x57ebfb                  ; need <= exp, unsigned
0057eb73  MOV ECX,[EBP-8] / MOV EDX,[EBP-4] / SUB EAX,EDI
0057eb7b  PUSH EAX / PUSH ECX / PUSH EDX / CALL 0x57e510   ; the add, ESI the unit
0057eb83  POP EDI / POP EBX / POP ESI / MOV ESP,EBP / POP EBP / RET 4
0057eb8c  MOV ECX,ESI / CALL 0x58f0d0 / MOV EDI,EAX / TEST EDI,EDI / JZ 0x57ebfb
0057eb99  CMP [EDI],0 / JNZ 0x57ebfb                  ; the owner must be type 0
0057eb9e  PUSH 0 / CALL 0x611830 / CMP EBX,EAX / JGE 0x57ebfb         ; the cap, signed
0057eba9  MOV EDX,[ESI+0xc] / MOV ECX,EDI / CALL 0x574bd0             ; the Hireling record
0057ebb3  TEST EAX,EAX / JZ 0x57ebfb / MOV EAX,[EAX+8]                ; its Id at +8
0057ebba  MOV ECX,[EBP-4] / MOV EDX,[ECX+0x70]        ; the game, its expansion word
0057ebc0  PUSH EBX / PUSH EAX / PUSH EDX / CALL 0x6562f0               ; the row at that level
0057ebc8  MOV EBX,EAX / TEST EBX,EBX / JZ 0x57ebfb
0057ebce  PUSH 0 / PUSH 0xd / PUSH ESI / CALL 0x6253b0
0057ebd8  MOV ECX,[EBP+8] / MOV [EBP-0xc],EAX / MOV EAX,[EBX+0x20]     ; exp; the row's per-level
0057ebe1  PUSH EAX / PUSH ECX / CALL 0x663790                           ; (target+1)*target^2*per
0057ebe8  MOV EDX,[EBP-8] / MOV ECX,[EBP-4] / SUB EAX,[EBP-0xc]
0057ebf1  PUSH EDX / PUSH EDI / PUSH ECX / MOV EDI,ESI / CALL 0x57e860
0057ebfb  POP EDI / POP EBX / POP ESI / MOV ESP,EBP / POP EBP / RET 4
```

The function takes ECX the game — tools/emu/exp_add.py's docstring calls the
first word of `FUN_0057e510 "the stack the game"`, and the word this function
forwards there is its own ECX — EDX the unit and the stack word the level
target, and it returns nothing. Three exits share the tail: 0x57ebfd (null
unit, type outside 0 and 1) runs before PUSH EBX and PUSH EDI, 0x57ebfc
(target at or above the level) runs after PUSH EBX but before PUSH EDI, and
0x57ebfb is the shared tail after PUSH EDI; the pops fall through in ladder
order, one matching the pushes made on the way.

The player branch reads the class at unit +4 and the exp at stat 0xd, asks
`FUN_00611800(class, target)` for the experience at the target — the leaf
reads the Experience table under the pointer at 0x96c8a8, row target + 1,
column the class (exp_add.py:20-23 describes the table) — and when that need
sits above the unit's exp (the comparison at 0x57eb6b is unsigned, a JBE)
adds the difference through `FUN_0057e510(game, level, need - exp)` with ESI
the unit. char-panel.md:339-345 traces that add on: the level from
experience (`FUN_00611860`), stat 0x1e the next threshold, the per-level
maxima, the life, mana and stamina tops and `FUN_00553380(unit, 2, unit)`.

The monster branch asks `FUN_0058f0d0(unit)` for the owner (drops.md:1015,
"A monster's owner": a type-1 unit whose AI control carries an owner id); a
null owner, or an owner whose type word at +0 is not 0, leaves. The cap is
`FUN_00611830(0)` — the leaf reads the MaxLvl row (row 0) of the same table
at column 0 — and the signed JGE at 0x57eba5 leaves a unit at or above it.
`FUN_00574bd0(owner, unit +0xc)` answers the Hireling record (merc_levelup.py
hooks it and reads its Id at +8); `FUN_006562f0([game +0x70], Id, level)`
answers the Hireling row for that level (collision.md:4537 calls the same
lookup `006562f0(expansion, override, 1)`); the row's ExpPerLvl at +0x20
feeds `FUN_00663790(target, per)` — the leaf computes
(target + 1) x target x target x per, the experience a merc level starts at
(merc_levelup.py:55-57). The difference between that value and stat 0xd
rides EAX into `FUN_0057e860(game, owner, level)` with EDI the unit — the
merc experience add merc_levelup.py describes as "the experience added while
under the owner's level" (a new level inside it runs `FUN_00572840`, the
level-up). clamped-table-value-forward.md:25 left this branch untraced on
2026-12-09; the disassembly above reads it.

## Callers

`XrefsTo 0x57eb10` on 2026-12-18 lists two call sites. `FUN_005706d0` at
0x57083e is `unit_start_stats`, the ported caller: after seeding the stats
from the class record (stats.md:66-85), when the stack byte n (clamped to
4) is nonzero it zeroes n if n is not below `DAT_007326b4`, then pushes
`DAT_006e1520[n]` — the table holds {1, 15, 20, 26, 32} in .rdata, read
2026-12-09 (clamped-table-value-forward.md:9) — with ECX its own incoming
word and EDX the unit. The target 1 leaves a fresh unit at its seeded level
1 (the signed gate at 0x57eb40); the higher words act as level targets in
whichever branch the unit's type word picks. The docs give the index no
name beyond the table itself.

`FUN_005706a0` at 0x5706c7 is `clamped_table_value_forward`, the 48-byte
mirror: the byte in AL picks the same table word and the two stack words
travel in ECX and EDX. XrefsTo found no reference to it and an
absolute-dword scan of the initialized sections found none (measured
2026-12-09), so behind this site there is no caller.

## Reproducing

```
cd tools/emu && .venv/bin/python exp_to_level_target.py --exe /path/to/game.exe --mutation-check
```

200 cases and 10 planted defects, 17 of the cases fixed: the plain player
award, the target at and below the level, the need at and under the exp,
the exp with its high bit set (the unsigned gate), the level at the target
with the exp under the need, the negative level (the signed gate), the null
unit, the unit type outside 0 and 1, the monster without an owner, the
monster whose owner is not a player, the monster at the cap, the monster
without a Hireling record, the monster without a row, the plain monster
award and the monster diff below zero. The oracle plants the unit, the
game, the owner, a Hireling record and a Hireling row, plants an Experience
table at [0x96c8a8], runs `FUN_00611800`, `FUN_00611830` and `FUN_00663790`
for real, hooks the stat getter, the owner lookup, the record and row
lookups and the two adds, and claims the ordered call log.