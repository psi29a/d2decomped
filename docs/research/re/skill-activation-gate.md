# FUN_0056cc60 — `skill_activation_gate`

The eligibility gate `FUN_0056faf0` runs mid-activation: skills-frontier.md:42
describes the caller as checking "an item-info result, valid skill-table row,
unit/skill restrictions and a room condition", and this function is the
restriction half between the item-info call (`FUN_00643ce0`, answered into EBX
at 0x56fb1b) and the dispatch. One call site measured by XrefsTo 2026-12-27:
0x56fb29 in `FUN_0056faf0` (unconditional call; two stack words pushed at
0x56fb25/0x56fb26 and the answer tested at 0x56fb2e).

## The disassembly (0x56cc60..0x56cd43)

The function takes two stack units (a1 at `[EBP+8]`, a2 at `[EBP+0xc]`) and
the skill row index in EAX; every exit is `RET 8` with EBX, ESI and EDI
restored from the frame.

| Address | Instruction | Role |
|---------|-------------|------|
| 0x56cc60..0x56cc80 | push a2 then a1 / `CALL FUN_00553540` / ESI the answer / null: `LEA EAX,[ESI+1]`, return | the target derivation runs before any bounds check; with no target the function answers 1 and touches nothing else |
| 0x56cc83..0x56cca3 | `TEST EBX,EBX` signed / `CMP EBX,[T+0xba0]` signed / `EDI = [T+0xb98] + index * 0x23c` / null: return 0 | the Skills.txt table at `[0x744304]`: a negative index, an index past the count or a null record each answer 0 |
| 0x56cca5..0x56cce4 | `TEST byte ptr [EDI+6], dl` (dl from 0x6ce278, value 0x10) / set: `CALL FUN_00554200`, then `FUN_005542c0`, then `FUN_00554d20`, each on ECX/EDX the two units plus ESI the target (and EBX the index for the last two) / all three zero: return 0 | the gate: with bit 0x10 of record +6 set, one nonzero hostile (missiles.md:55), TargetPet (skills.md:2002) or owner-match answer passes; every exit from here answers 1 unless all three are zero |
| 0x56ccf0..0x56cd43 | `(target+0xc4) >> 1 & 1` / bit clear: `FUN_00620c10(a2, 0)` / bit set with `[ESI] == 1` and `[ESI+0x10] == 0xc`: clear unless record +7 bit (byte at 0x6ce268, value 0x01) is set / bit set otherwise: clear only when that bit is set | the target-drop decision; `FUN_00620c10(unit, 0)` is the unit's target clear (player-frontier.md's step list). Every path answers 1 from here |

Both mask bytes are read from game.exe's data at run time: the byte at
0x6ce278 holds 0x10 and the one at 0x6ce268 holds 0x01 (read 2026-12-27 in
the mapped image). The record-shape test reads the target's type word +0 and
its +0x10 word; +0xc4 bit 1 is the "has a selectable target" flag the other
target gates of names.tsv (004814a0, 004815a0) read too.

## What the oracle covers

`tools/emu/skill_activation_gate.py` (`# gaps-runs: 0056cc60`) runs the stock
code with its five callees hooked as scripted black boxes; each hook logs its
registers and stack words and answers a planned value. The skill table
(`[0x744304] -> {+0xb98 rows, +0xba0 count}` with 0x23c-byte records), the
target record (`type`, `+0x10`, `+0xc4`) and both mask bytes' effects are
planted per case. A pure Python model recomputes the event log, EAX, the
EBX/ESI/EDI sentinels and ESP. Fixed cases cover the no-target early return,
the negative index, an index equal to the count, the null record, the gate
passing through each of the three helpers in order and failing on all-zero,
and all four bit-1/record-shape/mask combinations of the clear decision plus a
shape byte of 0x02. Nine model-only mutants — null-target answering 0, a strict
`>` bounds compare, the ally gate running first, bit 0 checked instead of bit
1, the shape check dropped, its `+0x10 == 0xc` half skipped, the clear never
firing under a set bit 1, a wrong clear argument and a widened +7 mask — each
diverge on a fixed case, so every one is caught at `--mutation-check`'s
default count and at `--count 1` (seeds 777 and 4242).