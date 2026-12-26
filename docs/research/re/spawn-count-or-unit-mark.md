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

---

# FUN_00547ed0 — `spawn_count_dec_by_slot`

Traced 2026-12-22 with tools/emu/spawn_count_dec_by_slot.py. 113 bytes, one caller.

## Disassembly (0x547ed0..0x547f3e)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 00547ed0 | `PUSH EBP` / `MOV EBP,ESP` | frame; ESI and EDI spilled below it |
| 00547ed3 | `MOV EAX,[ECX+EDX*4]` | the record at the slot EDX names |
| 00547ed7 | `MOV ESI,[EBP+8]` / `MOV ESI,[ECX+ESI*4]` | and the one at the first stack word's slot |
| 00547ede | `MOV EDI,[EBP+0x18]` | a unit, from the fifth stack word |
| 00547ee1 | `TEST EDI,EDI` / `JZ 0x00547f22` | no unit takes the other path |
| 00547ee5 | `CMP ESI,EAX` / `JZ 0x00547ef0` | one record in both slots skips the store call |
| 00547ee9 | `MOV ECX,EDI` / `CALL 0x00573500` | FUN_00573500(unit, EDX): a type-1 unit's data +0x58 takes EDX |
| 00547ef0 | `CMP dword [EBP+0x14],0` / `JNZ exit` | the fourth stack word stops this path |
| 00547ef6 | `PUSH EDI` / `CALL 0x006259b0` | the unit's alignment; nonzero leaves here |
| 00547f00 | `ADD dword [ESI+0x2cc],-1` | the other record's spawned count falls |
| 00547f07 | `LEA EDX,[EAX+1]` / `MOV ECX,EDI` / `CALL 0x005a0180` | the flag test with mask 1 — that answer is 0 here |
| 00547f15 | `ADD dword [ESI+0x2c8],-1` | and that record's +0x2c8 where the flag answers nonzero |
| 00547f22 | `CMP dword [EBP+0x14/0x10/0xc],0` / `JNZ exit` | with no unit each of those three words must be zero |
| 00547f34 | `ADD dword [EAX+0x2cc],-1` | the record at EDX loses its spawned count |
| 00547f3b | `POP EDI` / `POP ESI` / `POP EBP` / `RET 0x14` | both exits, five stack words popped |

## Reading

ECX a base whose dwords at index*4 point at per-level records — the same array
FUN_00547d90 reads — and EDX one of its slots. Five stack words: a second slot,
three tests, and a unit (`RET 0x14`).

With no unit this drops the record at EDX's `+0x2cc`, the spawned count FUN_00547d90
grows, by one, and only when those three words are zero. With a unit it calls
FUN_00573500 for a type-1 monster's data unless both slots hold one record, then —
unless the fourth word is nonzero and FUN_006259B0 (the alignment of names.tsv's
pet answer) answers 0 — drops that *other* record's `+0x2cc`, asks FUN_005A0180
(the monster flag test, drops.md) about the unit with mask 1 because the alignment
answer is 0 by then, and drops its `+0x2c8` too where that answers nonzero. ESI and
EDI are spilled and restored on both paths, so they come back as they went in.

Its only call site is 0x542954 in `quest_panel_build` (names.tsv:2397), which passes
`[EDI+0xf0]` as the base, `[EBX+0x2c]` as EDX and five pushed words: FUN_0061a1b0's
answer for its own first word, two quest words, `[[EBX+0x18]] & 0x40` and a unit in
ESI. quests.md "A monster dies" ties these counters to the Den's remaining count.

## Oracle

    cd tools/emu && .venv/bin/python spawn_count_dec_by_slot.py --exe /path/to/game.exe --mutation-check

The oracle plants four records under an array of its own, each with a pattern per
dword, plus a unit block, and hooks the three callees: each answers a marker of its
own and what it was given is recorded. It compares those calls in order, then each
planted block afterwards — so a counter that moved on the wrong record shows — and
the nine registers at the return. Eight fixed cases walk both counters on both
paths, an alignment answer, a zero flag answer, one record in both slots and each of
the three words; twelve bent decisions are each caught by a fixed case at the default
count and at --count 1 (run 2026-12-22, logs /tmp/h115_mc_default.txt and
/tmp/h115_mc1.txt), and 4000 random cases at --seed 7 agree. The three callees are
stubbed, so their own bodies are traced rather than run here.

d2d: not ported. No disagreement found.