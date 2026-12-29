# FUN_005d6cf0 — `pet_skill_stats`

The stat half of do 49, the Shadow Warrior / Master hand-off: a unit, a record
block, a skill id and a level, `RET 0x10`. pet-ai.md:353 names it — "nor does
do 49 (`FUN_005d6e70`: stats `FUN_005d6cf0`, gear FUN_005d6b60)" — and
skills.md:1916 lists "skills (FUN_005d6cf0)" among what do 49 sets.
`XrefsTo 0x5d6cf0` on 2026-12-19 lists one caller, read the same day: a tail
call at 0x5d6f76 inside `FUN_005d6e70`, which forwards its own arguments and
keeps ESI pointing at the unit's stat object. monsters.md:506 already pins the
tail pair ("put on by `FUN_005d6cf0` with `FUN_005a4850(.., 1)`"). No data
reference reaches it and no other call site exists.

## The disassembly (0x5d6cf0..0x5d6e64)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x5d6cf0..0x5d6cf8 | `PUSH ECX`/`PUSH EBX`/saved EDI+ESI pushes; `CMP [EBP+0x14],1`; `JLE tail` | level ≤ 1 (signed) skips the whole body and answers the incoming EAX |
| 0x5d6cfe..0x5d6d12 | id at `[EBP+0x10]`; `JL` on sign; `CMP [tables+0xba0]`; `JGE` | a signed range gate against the skills count at [0x744304]+0xba0; either test failing zeroes the per-level param |
| 0x5d6d14..0x5d6d26 | `IMUL EAX,0x23c`; row base + id·0x23c; `JNZ` → `[row+0x148]` else `XOR EBX,EBX` | the Param row: per-level stat gain at +0x148 of the 0x23c-stride row, or 0 when the id is out of range |
| 0x5d6d2c..0x5d6d33 | `PUSH EDI`/`PUSH ESI`; `CALL 0x625d10` | `unit_max_life` (combat docs' max-life getter); its one argument is the pushed ESI save |
| 0x5d6d36..0x5d6d49 | product = (level−1)·per (`IMUL`); push 100; `CALL 0x483360`; `ADD EDI,EAX` | the percent product of max life times the scaled param through MulDiv, added to the life answer: delta = life + product |
| 0x5d6d4b..0x5d6d5a | two `CALL 0x627260` with (ESI, 7, delta, 0) then (ESI, 6, delta, 0) | `stat_set` writes the delta through stat ids 7 and 6 on the ESI unit |
| 0x5d6d5f..0x5d6d71 | `TEST ESI`; `[ESI]`/`[ESI+0xc]` vs `(−1, ESI+6)` | the identity words for the new list: a holder in ESI contributes its two dwords, otherwise −1 and ESI+6 |
| 0x5d6d72..0x5d6d86 | `CALL 0x6251f0` with ([unit+0x1c], 0, 0, B, A); `JZ tail` | the list maker owned by the unit's owner field; a null result answers 0 at the tail |
| 0x5d6d8c..0x5d6d90 | push (1, list, ESI); `CALL 0x626e10` | `attach`: the new list is attached to the ESI unit with flag 1 |
| 0x5d6d95..0x5d6de4 | six rounds over `[rec+0x54]`; skip unless the s16 word ≥ 0 and < [tables+0xbd4]; `CALL 0x646ca0` (ESI, [rec+0x6c], id, level) then `CALL 0x627150` (list, movsx word, result, 0) | the first stat-skill loop: `skill_calc_at` per record word, its result stored by `stat_list_set` under the word's own value |
| 0x5d6de6..0x5d6e38 | five rounds over `[rec+0x98]`, calc table at [rec+0xa8], same pair of calls | the second loop, one shorter and reading a different record slot |
| 0x5d6e3a..0x5d6e57 | movzx word at `[rec+0xe4]`; `JLE`/`CMP 0x2b`/`JGE`; push (word s32, 1); ECX = [EBP+8]; EDX = ESI; `CALL 0x5a4850` | the sumumod tail: a word in 1..0x2A becomes an `add_umod(unit, word, unique=1)` grant whose result answers in EAX; any other word answers itself zero-extended |
| 0x5d6e5c..0x5d6e61 | `POP EDI`/`POP EBX`; `MOV ESP,EBP`; `RET 0x10` | a sloppy epilogue: the POPs precede the ESP reset and are discarded by it, yet the stack still comes back |

Three facts pin the model. First, the saved-register pushes double as
`unit_max_life`'s argument slot, so the incoming ESI is part of the contract:
it feeds max life, supplies the list identity words when non-zero, rides as the
unit argument into attach and both `skill_calc_at` loops, and returns in EDX on
the add_umod grant. Second, the range tests are signed at each point — the id
against [tables+0xba0] with a `JL` pre-test, the record words by s16 sign before
the count test, the tail word as a signed compare under 0x2b — and out-of-range
values fall back to per = 0 or a skip rather than clamping. Third, EAX carries
three different meanings depending on the path: the incoming value passes
through at the level gate, a refused list maker answers 0, and the tail answers
either the sumumod word itself or the add_umod result.

## d2d

`Fight::summon_one` (components/game/fight/summons.cpp) does this for do 49:
no life per level, stats or sumumod at skill level 1; from level 2 on
`rules::shadow_life`, `rules::summon_stats` and the sumumod.
`tools/emu/shadow_life.py` runs the entry with game.exe's own percent
(`FUN_00483360`) for tests/shadow_life_cases.inc (tests/game/test_summon_stats.cpp);
tests/game/test_shadow_gear.cpp summons a Shadow at both sides of the gate.

## The oracle

`tools/emu/pet_skill_stats.py` replays the entry under Unicorn over fake tables
([0x744304] pointing at an allocated block with the row table, id count and stat
count) plus a record block preset to a marker dword, and hooks the eight helpers
with scripted answers: `unit_max_life` returns a life value, MulDiv records its
pushed 100 together with the ECX and EDX registers and returns a product,
`stat_set`/`attach`/`skill_calc_at`/`stat_list_set` log their words (the calc
stub hands back scripted results in order), `list_new` returns a scripted list
or refuses, and `add_umod` returns a scripted grant. Each case calls with the
unit and record on the stack and ESI preset to a holder object or zero, then
compares EAX and the ordered call log against the model. Twelve fixed cases
cover both gate sides, an in-range whole chain, out-of-range ids above and below,
the default identity pair when ESI is zero, a refused list maker, the two tail
bounds around 0x2A and negative record words; random draws extend to the
default count of 60. Thirteen planted model defects are each caught at the
default count and at `--count 1` (2026-12-19): the level gate letting 0 through,
the range gates dropped one side at a time, the product scaling by the raw level,
the percent product leaving the stat value, the two stat ids swapped, the holder
pair ignored for the default, a refused list maker running on, the attach flag
zeroed, the first loop one entry short, the calc table indexed by skill id, the
umod bound moved to 0x2A, and the tail answering the record pointer.