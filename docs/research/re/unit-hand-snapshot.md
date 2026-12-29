# FUN_004c1160 — `unit_hand_snapshot`

Traced 2026-12-24 with tools/emu/unit_hand_snapshot.py. 159 bytes
(`0x4c1160..0x4c11fd`, bare `RET` on both exits, the pushed EBX and EDI restored
on each): EAX a unit and ESI a seven-word record. It fills the stats record that
equipment-check.md:52-53 names ("stat-list fill: EAX unit, ESI out record", then
"`FUN_004c1200` reads back the stats record built by `FUN_004c1160`"). XrefsTo
measured 2026-12-24 lists one caller, `equipment_check` (`FUN_004c1350`), at
`0x4c1392`, an unconditional call with ESI pointing at `[EBP-0x34]`; the
read-back is `skill_sync_readback` (`FUN_004c1200`) at `0x4c167d`, which takes
the two id/owner pairs out of record +0xc/+0x14 and +0x10/+0x18.

## Disassembly (0x4c1160..0x4c11fd)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 004c1160..64 | `PUSH EBX` / `PUSH EDI` / `PUSH 0x0` / `MOV EDI,EAX` | the prologue; EDI takes the unit and the pushed zero is the third word of the first stdcall below |
| 004c1166..88 | three `PUSH 0x0` / `PUSH <stat>` / `PUSH EDI` / `CALL 0x625480`, each answer stored at `[ESI]`, `[ESI+4]`, `[ESI+8]` | stats 6, 8 and 10 (life, mana, stamina) through `unit_stat_value(unit, stat, layer 0)`, stdcall `RET 0xc` at 0x62548b/0x62549a; a null unit or a missing stat answers 0 |
| 004c118b..94 | `PUSH EDI` / `CALL 0x620190` / `MOV EBX,EAX` / `TEST EBX,EBX` / `JZ 0x4c11b4` | `left_skill(unit)` (the skill list's +8, stdcall `RET 4` at 0x6201c5) gives the left-hand node; no node jumps to the empty arm |
| 004c1196..af | `PUSH EBX` / `CALL 0x643ad0` → `[ESI+0x18]`; `PUSH 0x155` / `PUSH 0x6dab78` / `PUSH EBX` / `CALL 0x643ce0` → `[ESI+0x10]` | the left block: the node's owner word (`FUN_00643ad0`, `RET 4` at 0x643afd, reads node +0x34) and its skill id (`FUN_00643ce0`, stdcall `RET 0xc`, `*(short *)node`) with the file `.\UNIT\Item.cpp` (0x6dab78, collision.md:4224) at line 0x155 |
| 004c11b4..bb | `MOV dword ptr [ESI+0x18],0xffffffff` / `MOV dword ptr [ESI+0x10],0x0` | the empty left arm: owner -1, id 0 |
| 004c11c2..cc | `PUSH EDI` / `CALL 0x6201d0` / `MOV EDI,EAX` / `TEST EDI,EDI` / `JZ 0x4c11ed` | the right block, symmetric over `right_skill` (the skill list's +0xc) and record +0x14/+0xc; note `MOV EDI,EAX` retires the unit pointer in EDI |
| 004c11ce..e7 | the same two calls with line 0x161, then `POP EDI` / `POP EBX` / `RET` | the found right arm; both pops read the slots the prologue pushed |
| 004c11ed..fd | `POP EDI` / owner -1 at +0x14 / id 0 at +0xc / `POP EBX` / `RET` | the empty right arm |

## Reading

The record is a seven-word snapshot: three vitals then, per hand, the skill id
and the skill node's owner word. `FUN_00643ad0` answers `node +0x34`, an owner
identifier matched by value, not by address: -1 for a player's own skill node
(skills-frontier.md:122, items-mode-early.md:22) and the owner's id word
otherwise (skills-frontier.md:124). It answers `-1` for a null node
(0x643ada..0x643af4 asserts and exits); `FUN_00643ce0` answers `*(short *)node`,
the skill id. A hand with no
node therefore stores -1 and 0, which is what `skill_sync_readback` gates on: its
left block jumps to the right block when record +0x10 is zero, so the empty arm's
id 0 is the "nothing remembered" marker while the -1 owner is only ever read back
as a value. The line numbers 0x155 and 0x161 are the two `UNIT/Item.cpp` assert
lines the two `FUN_00643ce0` calls carry; the same pair of accessors with other
line numbers appears in `FUN_0055d9d0` (items_traces2.py's `snapshot`, lines
0x9df/0x9eb) and in `player_skill_pair` (`FUN_005801e0`, player-frontier.md:181),
which stores the pair in the other order.

## The oracle

    cd tools/emu && .venv/bin/python unit_hand_snapshot.py --exe /path/to/game.exe --mutation-check

The five callees are hooks with the stdcall `RET n` each disassembly confirms
(`0x625480`: 0xc; `0x620190`/`0x6201d0`: 4; `0x643ad0`: 4; `0x643ce0`: 0xc). The
stat answers and the two hand nodes are planted, and each node's owner and id are
derived from the pointer that block passed, so a block reading the other hand's
node shows up in the recorded events. The model reproduces the event order, the
arguments forwarded to each callee, the seven record words and the final EDI —
the value the slot `0x4c1161` pushed holds, since both exits `POP EDI` from it.
Fixed cases cover: both hands, each hand alone, no hands, both hands holding the
same node, a shared owner, a shared id and a null unit; random ones re-roll those
choices. Ten planted defects (`stats_order_swapped`, `owner_word_dropped`,
`id_word_dropped`, `hands_swapped`, `absent_hand_owner_zero`,
`absent_hand_id_minus_one`, `line_numbers_swapped`, `file_pointer_swapped`,
`null_hand_still_reads` and `second_hand_needs_first`) diverge on a fixed case,
so each is caught at the default count and at `--count 1`. The harness also
checks EBX returns as the sentinel it took in and ESP ends balanced.