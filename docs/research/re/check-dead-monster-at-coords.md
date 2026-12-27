# SOURCE: check dead monster at coords — game.exe 1.14d

Row `005429b0` (263 bytes) of `build/gaps/functions.tsv` carried status
`cited` on 2026-12-18 (`python3 tools/gaps.py`): module UNIT, file
UNIT/SUnitInactive.cpp, one caller, nine callees, one ported caller. The
cites are collision.md:3311 (the section "A server unit's inactive-list
bookkeeping ... (batch 20)"), collision.md:3333 (the bullet describing the
function), collision.md:3351 ("Not traced: ... the callers of
`FUN_005429b0`") and tools/emu/quest_panel_build.py:38 (the end of that
oracle's disassembly range); queue item BK754 lists UNIT/SUnitInactive.cpp.
The oracle is `tools/emu/check_dead_monster_at_coords.py`. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x5429b0 0x542ac0 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005429b0` | `check_dead_monster_at_coords` | 263 bytes per the gaps row, ECX game, EDX room, stack x, y, class, `RET 0xc`, the answer in EAX. A null game, a null room or a zero x or y raises the internal error with lines 0x6da / 0x6db / 0x6dc. The act comes from the argument room's level (`FUN_0061a1b0` room_level_id, `FUN_006427f0` level_act_index). `FUN_00463740(room, x, y)` finds the cell at the point; a miss searches the act's room-list word at [game+0xbc+act*4] through `FUN_00619da0`. The cell's unit chain at +0x74: a type-1 unit of the class whose dead test `FUN_005541b0` answers nonzero returns 1; otherwise the node `FUN_00541d20` finds (stack game, act, y, create=0, x in EBX) walks its record chain at [node+0xc]: a record of the class with flag byte +0x18 bit 4 returns 1, else 0. `XrefsTo 0x5429b0` on 2026-12-18 lists one call site, in `FUN_005edf70`. `tools/emu/check_dead_monster_at_coords.py` runs it | `catapult_spotter` (`components/game/ai/act5.cpp`) |

The **d2d** column is as in [game-frontier.md](game-frontier.md); see
"In d2d" below.
The name follows monster-ai.md:1266-1273, which reads the caller's call as
`SUNITINACTIVE_CheckDeadMonsterAtCoords(game, room, x, y, classId − 0x13)`,
and collision.md:3333, whose bullet gives the same reading
(`CheckDeadMonsterAtCoords`).

## `FUN_005429b0` (`check_dead_monster_at_coords`)

263 bytes per the gaps row, the disassembly running `0x5429b0..0x542ab6`.
Head bytes `55 8b ec 51 85 c9 53 56 57 8b fa 89 4d fc 75 1f 68 da 06 00 00
e8 c6 56` (read from the PE image at the file offset of `0x5429b0`,
2026-12-18):

```
005429b0  PUSH EBP / MOV EBP,ESP / PUSH ECX / TEST ECX,ECX / PUSH EBX / PUSH ESI / PUSH EDI
005429b9  MOV EDI,EDX / MOV [EBP-4],ECX / JNZ 0x5429df
005429c0  PUSH 0x6da / CALL 0x408090 / PUSH EAX / PUSH 0x6cc837 / CALL 0x408a60
005429d5  ADD ESP,0xc / PUSH -0x1 / CALL 0x681e09            ; the assert tail
005429df  TEST EDI,EDI / JNZ 0x5429ea
005429e3  PUSH 0x6db / JMP 0x5429c5                          ; null room -> the tail
005429ea  MOV EDX,[EBP+8] / TEST EDX,EDX / JZ 0x542aad       ; x zero -> the tail
005429f5  MOV EBX,[EBP+0xc] / TEST EBX,EBX / JZ 0x542aad     ; y zero -> the tail
00542a00  PUSH EBX / MOV ECX,EDI / CALL 0x463740 / PUSH EDI / MOV ESI,EAX
00542a0b  CALL 0x61a1b0 / PUSH EAX / CALL 0x6427f0 / TEST ESI,ESI / MOVZX EDI,AL
00542a1b  JNZ 0x542a38                                       ; the cell lookup hit
00542a1d  MOV EAX,[EBP+8] / MOV ECX,[EBP-4] / MOV EDX,[ECX+EDI*4+0xbc]
00542a2a  PUSH EBX / PUSH EAX / PUSH EDX / CALL 0x619da0 / MOV ESI,EAX / TEST ESI,ESI
00542a36  JZ 0x542a61                                        ; no room -> the node phase
00542a38  MOV ESI,[ESI+0x74] / TEST ESI,ESI / JZ 0x542a61    ; the unit chain
00542a3f  CMP dword [ESI],1 / JNZ 0x542a57
00542a44  MOV EAX,[EBP+0x10] / CMP dword [ESI+4],EAX / JNZ 0x542a57
00542a4c  MOV ECX,ESI / CALL 0x5541b0 / TEST EAX,EAX / JNZ 0x542a9f   ; dead -> 1
00542a57  MOV ESI,[ESI+0xe8] / TEST ESI,ESI / JNZ 0x542a3f
00542a61  MOV ECX,[EBP-4] / PUSH 0x0 / PUSH EBX / MOV EBX,[EBP+8]     ; the node phase
00542a6a  PUSH EDI / PUSH ECX / CALL 0x541d20 / TEST EAX,EAX / JZ 0x542a94
00542a75  MOV EAX,[EAX+0xc] / TEST EAX,EAX / JZ 0x542a94
00542a7c  MOV CL,4 / MOV EDI,EDI
00542a80  MOV EDX,[EBP+0x10] / CMP dword [EAX+8],EDX / JNZ 0x542a8d   ; the record walk
00542a88  TEST byte [EAX+0x18],CL / JNZ 0x542a9f                      ; bit 4 -> 1
00542a8d  MOV EAX,[EAX+0x58] / TEST EAX,EAX / JNZ 0x542a80
00542a94  POP EDI / POP ESI / XOR EAX,EAX / POP EBX / MOV ESP,EBP / POP EBP / RET 0xc
00542a9f  POP EDI / POP ESI / MOV EAX,1 / POP EBX / MOV ESP,EBP / POP EBP / RET 0xc
00542aad  PUSH 0x6dc / JMP 0x5429c5                          ; zero point -> the tail
```

The frame saves the game at [EBP-4] and the room in EDI; x, y and class sit
at [EBP+8], [EBP+0xc] and [EBP+0x10], and `RET 0xc` lifts them. There is no
stack-cookie word: both exits run through `MOV ESP,EBP`. The assert tail at
0x5429c5..0x5429da is shared by the three guards — null game (line 0x6da),
null room (0x6db) and a zero x or y (0x6dc): `FUN_00408090` takes the pushed
line and answers a word, `FUN_00408a60` takes the word 0x6cc837, that answer
and the line (`ADD ESP,0xc` clears the three), and `FUN_00681e09(-1)` ends
the run (runtime-support.md "The internal-error path").

`FUN_00463740` runs first, then `FUN_0061a1b0` and `FUN_006427f0`, before
the conditional act-wide search; the act is read off the *argument* room: the
room goes
on the stack to `FUN_0061a1b0` (room_level_id, names.tsv) and its level id
to `FUN_006427f0` (level_act_index, names.tsv), the act in AL zero-extended
into EDI — collision.md:3333: "The act comes from the *argument* room's
level, not the found room". The three pushes (y, room, level id) stay below
the frame and the callees pop them (`RET 4` each), so the exit's POP ladder
lands on the saved registers.

The point lookup is `FUN_00463740(room, x, y)` — ECX the room, EDX the x,
y on the stack — the near-list lookup collision.md:2033-2035 describes
("ECX the room, EDX the x, y on the stack"), guarded to 0 for a null room
record (collision.md:5352). A miss searches the act instead: EDX takes
[game + 0xbc + act*4], the act's room-list word (what it points into is not
traced), and `FUN_00619da0` runs with the game in ECX and the word, x and y
on the stack (`RET 0xc`, the three stack words position_correction.py:197
hooks it with) — "a wider, act-level room search" (collision.md:2041).

Both paths converge on the unit chain at [cell + 0x74]: per unit, the dword
at +0 must hold 1 (the monster type, the reading the inactive_unit_save row
of names.tsv gives a type-1 unit) and the dword at +4 must hold the class
argument, then `FUN_005541b0` (the dead test, combat.md:126: "a null unit,
a player in mode 0 or 0x11, a monster in mode 0 or 0xc, ...") runs on the
unit and a nonzero answer returns 1. The chain continues at [u + 0xe8];
running out of it, or a chain that starts null, falls into the node phase.

There `FUN_00541d20` (inactive_node_find_or_add, names.tsv) runs with the
stack (game, act, y, create=0) and x in EBX; a null node answers 0, as does
a null record-chain head at [node + 0xc] (the chain collision.md:3347's
FreeInactiveMonsterList reads, "its list at node +0xc"). Per record, the
dword at +8 must hold the class and the flag byte at +0x18 must carry bit 4
(`MOV CL,4` / `TEST byte [EAX+0x18],CL`); a match answers 1, the chain
continues at [r + 0x58], and running out answers 0.

The oracle hooks the six callees and the assert trio and builds the unit and
record chains in the emulator's heap, so both walks run game.exe's own code
over them; the argument room is a word the code under test hands the hooks
and does not read through. The observable is the answer plus the ordered log
of the hooked calls.

## Callers

`XrefsTo 0x5429b0` on 2026-12-18 lists one call site: 0x5ee027, in
`FUN_005edf70`, whose gaps row carries status `ported` (module AI, file
Ai/AiThink4.cpp) — the ported caller of this function. monster-ai.md:1266-1273
describes it as AI_Monster_FindDeadMonsterNearby (ECX game, EDX unit), the
CatapultSpotter's "catapult gone" test: it takes the unit's room
(`FUN_00620bb0`; null is fatal at line 0x141b, seen in the disassembly of
0x5edf70..0x5ee039), the room-coordinate rect (`FUN_00619730`) and a signed
{x, y} offset from `FUN_0063ee10` (MONSTERS_GetUpgradeSkillsAndCount),
negated, then up to three tries (`CMP EBX,3` / `ADD EBX,1` at 0x5ee006 and
0x5ee02c) shift the rect by offset × try count (the two `IMUL`s at
0x5ee00e/0x5ee014) and call `SUNITINACTIVE_CheckDeadMonsterAtCoords(game,
room, x, y, classId − 0x13)` — the `ADD EBX,-0x13` at 0x5edfe9 adjusts the
class word — returning the first nonzero answer, 0 after three misses. The
port at components/rules/ai/thinks/act5.hpp:240 (`catapult_spotter`) reads
the answer as its `catapult_gone` input, and tools/emu/mon_ais.py:608 hooks
`FUN_005edf70` in the Act 5 AI runs.

## In d2d

`catapult_spotter` (`components/game/ai/act5.cpp`) fills the think's
`catapult_gone` with this check, so a spotter dies after its catapult.

`strike_spot` beside it says where a strike goes. `FUN_005ee040` rolls a point
within aip4 of the target and has `FUN_0064e7e0` (-> `FUN_0064dea0`, mask 0x805)
move it to the nearest spot clear of walls, missile walls and doors, in rings 3
subtiles apart. No such spot, or a point in neither the spotter's own room nor
one next to it: no strike, and it stands 15 frames.
`tools/emu/catapult_strike.py` runs game.exe's, and
`tests/game/test_catapult_strike.cpp` replays its cases on d2d's.

The rule, from `tools/emu/catapult_gone.py`, which runs `FUN_005edf70` and
`FUN_005429b0` over made-up rooms:

- The catapult's class is the spotter's less 19: 516-519 for 497-500.
- It's looked for against the spotter's facing, MonStats TransLvl
  (`FUN_006510c0`, table 0x6ea9d0): 0 is +y, 1 and 2 are +x, 3 is -x.
- One, two, then three of the spotter's own room's sizes from that room's
  corner. At each spot: the room up that holds it, with a dead one in it; else
  the put-away room whose corner is that spot, with a dead one on record.
- The first found answers 1. A catapult always leaves its record (`restore` 2,
  [inactive-monsters.md](inactive-monsters.md)), and its corpse can't be used
  up (MonStats2 `corpseSel` 0).
- Its own room is never looked at. Some spotters stand in their catapult's
  room, and those with no other of the class behind them go on calling strikes
  after it's destroyed: by this rule game.exe's do too. On the maps d2d made
  from three seeds (2026-12-27) that was none in the Bloody Foothills, and some
  in the Frigid Highlands, the Arreat Plateau and the Frozen Tundra.

d2d never puts a monster away: it stays where it stood while its room's tiles
go. A put-away room is one that came up and isn't in `LevelState::live` now, so
the same list answers for both kinds of room, and for a put-away one only at its
corner. In a LAN game the host thinks for the spotter, and the others see it die.
`tests/game/test_catapult_gone.cpp` replays the oracle's cases
(`catapult_gone.py --out`), and `tests/game/test_catapult_spotter.cpp` kills a
catapult in the Bloody Foothills.

## Reproducing

```
cd tools/emu && .venv/bin/python check_dead_monster_at_coords.py --exe /path/to/game.exe --mutation-check
```

200 cases and 15 planted defects, 18 of the cases fixed: the null game, the
null room, the zero x, the zero y, the cell without a chain and a null node,
the cell chain with a type-0 decoy, a wrong-class decoy, a live match and a
dead match, the walk miss with a matching record, no cell and no act room
with a null node, the act room without a chain with a matching record, the
act room's dead unit, the act-2 level, the direct node match, the record
chain with a kind miss, a bit miss and a hit, the record with bit 3 only,
the record with a wrong kind and the bit on, the node without a record
chain, the walk hit that keeps the node query out, and the class-0 point on
a level outside the table. The oracle hooks `FUN_00463740`, `FUN_0061a1b0`,
`FUN_006427f0`, `FUN_00619da0`, `FUN_005541b0` and `FUN_00541d20` with the
conventions the repo records, builds the chains in the emulator heap, and
claims the answer plus the ordered log of the hooked calls.