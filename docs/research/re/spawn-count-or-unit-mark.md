# FUN_00547d90 — `spawn_count_or_unit_mark`

Traced 2026-12-17 with tools/emu/spawn_count_or_unit_mark.py. 53 bytes, one caller.

## Disassembly (0x547d90..0x547dc2)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 00547d90 | `PUSH EBP` / `MOV EBP,ESP` | frame; ESI spilled below |
| 00547d93 | `CMP dword [EBP+0xc],0` | the second stack word (the flag) |
| 00547d98 | `MOV ESI,ECX` | the array base saved |
| 00547d9a | `JZ 0x00547db0` | a zero flag counts; nonzero marks |
| 00547db0 | `PUSH EDX` / `CALL 0x0061a1b0` | room_level_id(room) gives the level id |
| 00547db6 | `MOV EAX,[ESI+EAX*4]` | the per-level record at base[id*4] |
| 00547db9 | `ADD dword [EAX+0x2cc],1` | the spawned count grows by one |
| 00547d9c | `MOV ECX,[EBP+8]` / `PUSH 1` / `MOV EDX,2` | the marking path's three words |
| 00547da6 | `CALL 0x00573570` | FUN_00573570(unit, mask 2, flag 1): data +0x5c \|= 2 |
| 00547dad | `RET 8` | both paths clean the two stack words |

## Reading

ECX a base whose dwords at index*4 point at per-level records, EDX the room,
and two stack words — a unit and a flag. This is the monster-spawn bookkeeping
of the spawner: monsters.md lists it among "later in the spawn" calls of the
placement chain (its only call site 0x5b2e71 sits in `FUN_005b2a00`, the
monster placement routine), and quests.md ties the counters it moves to the
Den's "monsters remaining" arithmetic ("Remaining = the Den level's +0x2cc −
+0x2d0. Those counters move with monster modes (`FUN_00547d90`..`FUN_00547ed0`)").

A zero flag takes the counting path: `FUN_0061a1b0(EDX)` gives the room's
level id, the record at `ECX[id*4]` has its `+0x2cc` grown by one — the spawned
count — and nothing else changes. A nonzero flag takes the marking path:
`FUN_00573570(unit, 2, 1)` ORs bit 1 into the monster data's `+0x5c` word when
its conditions hold (monsters.md's table row), and no counter moves. ESI is
spilled and restored; both paths `RET 8`.

## Oracle

    cd tools/emu && .venv/bin/python spawn_count_or_unit_mark.py --exe /path/to/game.exe --mutation-check

The oracle hooks the room lookup (records its word, answers a per-case level)
and the marker (records its three words). Each record is pre-filled with
distinguishable +0x2cc/+0x2d0 values so an off-by-one index, a wrong counter
offset or a dropped increment shows. Fixed cases walk level 2 of four, level 0,
a flag of 1 and a flag of -1; six mutants — the unit word standing in for the
lookup, the lookup skipped, entries at index*8, +0x2d0 grown instead of
+0x2cc, the flag test inverted, and mask 1 on the marker — each caught at the
default count and at --count 1 (run 2026-12-17, logs /tmp/t498_mc_default.txt
and /tmp/t498_mc1.txt). ESI survival, ESP back where the call began and the
blocks unchanged are checked on both paths.

d2d: not ported. No disagreement found.