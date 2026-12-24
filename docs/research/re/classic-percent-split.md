# FUN_005c6870 — `blood_golem_potion_share`

The name `classic_percent_split` was wrong: FUN_0044be50, which its callers ask, is the unit's type, so it runs for every
player's drink that gives life, in any game. The list row is 3 (golem), the class 0x122 a Blood Golem, the word +0x15c
Skills.txt Param6 (25). d2d: `Fight::golem_share`.

A value-scaling helper the potion handlers reach on their classic path. It takes
the value from its stack word and a unit in EDX, looks up one of its own units
through the pet/merc list getter, and either refills that unit's life to the
maximum or heals it a percentage of the value and hands back what is left. The
three call sites (XrefsTo, run 2026-12-18) are d2d_rules_potion_rate at
0x5be578 — the pSpell 3 healing/mana handler combat.md:194-201 documents with
the note "classic only: FUN_005c6870" — item_stat_state_apply at 0x5be8e4, and
FUN_005beac0 (the pSpell 5 rejuvenation handler) at 0x5bec10. Each site first
runs the unit-type read FUN_0044be50 on its unit and applies this scaling only
when that answers zero; item-stat-state.md:63-67 describes exactly this gate and
points here for the classic-difficulty scale. No document in the repo names
monstats record 290, so this file keeps it as a number.

## Disassembly (`0x5c6870..0x5c6908`, from /tmp/t544_main.txt)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 005c6870..7b | `PUSH EBP` / `MOV EBP,ESP` / `TEST EDX,EDX` / `JNZ` / `MOV EAX,[EBP+8]` / `POP EBP` / `RET 4` | the frame; a null EDX answers the stack value straight back — no lookup, no scaling |
| 005c687e..83 | `PUSH EBX` / `PUSH 0` / `PUSH 3` / `CALL 0x574ec0` | the list getter FUN_00574ec0 (first unit of row index 3, flag 0; ECX and EDX from this function's entry pass through untouched — its disassembly saves them on the stack) |
| 005c6888..9c | `MOV EBX,EAX` / `TEST` / `JZ` / `CMP dword[EBX],1` / `JNZ` / `MOV ECX,[EBX+4]` / `CMP ECX,0x122` / `JZ 005c68a6` | no answer, a first word other than 1 or a +0x4 word other than 290 (the immediate 0x122) leaves the value unchanged; scaling starts only past the three gates |
| 005c68a6..ac | `PUSH ESI` / `MOV ESI,[EBP+8]` / `TEST` / `JZ 005c68f0` | the value moves to ESI; a zero value jumps to the refill block below |
| 005c68ae..b5 | `CALL 0x451f80` / `TEST` / `JZ 005c6901` | monstats_row(290) (ECX still holds the +0x4 word): a null row leaves the value unchanged |
| 005c68b7..c1 | `MOVZX EAX,word[EAX+0x170]` / `TEST AX,AX` / `JL 005c6901` | the monster record's +0x170 skill word (the first of its eight skill words per client-monster-init.md); a negative one leaves the value unchanged |
| 005c68c3..cb | `MOVSX ECX,AX` / `CALL 0x4f4110` / `IMUL EAX,ESI` | row_23c_field_348 reads the dword at offset 348 of the skills-table row (stride 572, collision.md:2200) and multiplies it with the value; EAX keeps the 32-bit product (its low 16-bit word is the value used later) |
| 005c68ce..df | `MOV ECX,EAX` / `MOV EAX,0x51eb851f` / `IMUL ECX` / `SAR EDX,5` / `MOV EAX,EDX` / `SHR EAX,0x1f` / `ADD EAX,EDX` | the product times the 0x51eb851f magic (2^37/100 rounded up), the high word shifted down 32 then 5 — a division by 100 — plus one more whenever the quotient lands negative; ECX keeps the undivided product into the call |
| 005c68e1..ed | `CALL 0x5c5f10` / `SUB ESI,EAX` / `MOV EAX,ESI` / pops / `RET 4` | heal_unit_life takes that quotient as the amount and the unit from EBX (names.tsv: adds to stat 6 capped at the maximum, returns what fitted); the value minus the fitted healing comes back |
| 005c68f0..fc | `PUSH EBX` / `CALL 0x625d10` / `PUSH 0` / `PUSH EAX` / `PUSH 6` / `PUSH EBX` / `CALL 0x627260` | the zero-value block: d2d_unit_max_life (unit pushed, RET 4) answers the maximum, which goes onto stat 6 through the packed stat write (unit, 6, max, flag 0), and ESI=0 comes back |

## Reading

The function is a split of one value into two destinations: the part
`healed = field(290's skill word) × value / 100` (rounded up on the negative
side) is requested from heal_unit_life, which caps the healing at the unit's
maximum life and returns the fitted amount (0 for a request below 1); that
fitted amount is subtracted, and the rest — what the function answers — is
what the caller folds into its state. A zero
value takes the other branch: life jumps to the unit's maximum and the
answer is 0. The early exits hand the untouched value back, so the gate units
(record words other than 290, a negative skill word) behave like "no classic
scaling applies".

## Oracle

`tools/emu/classic_percent_split.py` runs game.exe with six hooks — FUN_00574ec0,
FUN_00451f80, FUN_004f4110, FUN_005c5f10, FUN_00625d10 and FUN_00627260 — each
answering from the case's script and logging what it saw: the pet lookup's
passing ECX/EDX (asserted against the case), the row id 290, the signed skill
word, the undivided product and corrected quotient handed to the healing, the
maximum-life answer and the four packed stat words. The model replays the gate
constants (type word 1, record 290), the /100 magic with its negative-side +1
and the subtraction, and predicts the log, EAX, the restored EBX/ESI/EDI
sentinels and ESP. Eleven fixed cases cover a null EDX, a zero pet answer, each
gate failing alone, a zero value with and without passing gates, a null monster
row, a negative skill word, negative products (the +1 correction) and a wrapped
huge product; random cases re-roll the gates, words and scripted answers. Eleven
planted defects — `null_edx_ignored`, `type_gate_dropped`,
`record_gate_wrong_constant`, `pet_zero_ignored`, `skill_sign_inverted`,
`div_correction_dropped`, `fit_not_subtracted`, `sub_fit_from_wrong`,
`zero_v_flag_one`, `stat_id_off_by_one` and `zero_v_gates_skipped` — diverge on
a fixed case, so each is caught at the default count and at `--count 1`.