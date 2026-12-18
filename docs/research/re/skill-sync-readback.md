# FUN_004c1200 — `skill_sync_readback`

Traced 2026-12-17 with tools/emu/skill_sync_readback.py. 137 bytes
(`0x4c1200..0x4c1289`, bare `RET`, the pushed EBX popped on the shared exit),
fastcall: ESI a unit and EDI a stats record — the one equipment-check.md's tail
step builds through `FUN_004c1160` and hands over here. XrefsTo measured
2026-12-17 lists one caller: `equipment_check` (`FUN_004c1350`) at `0x4c167d`,
an unconditional call. skills.md:925 already reads the pair: "After an item
change FUN_004c1350 -> FUN_004c1200 puts a remembered hand skill back unless its
status is 2 or 7."

## Disassembly (0x4c1200..0x4c1289)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 004c1200..05 | `MOV EDX,[EDI+0x10]` / `TEST EDX,EDX` / `PUSH EBX` / `JZ 0x4c1244` | left block gate: a zero remembered id at record +0x10 jumps into the right block at 0x4c1244 (EBX pushed first) |
| 004c1208..13 | `MOV EAX,[EDI+0x18]` / `PUSH EAX` / `MOV ECX,ESI` / `CALL 0x6439b0` / `MOV EBX,EAX` | lookup fastcall: ECX the unit, EDX the id +0x10, one stack word the key +0x18; `0x6439b0` walks the list at `[unit+0xa8]`, matching each link's head word (sign-extended) against EDX and that link's +0x34 against the stack key, and answers the found pointer or 0 (`RET 4`, exits at 0x6439c0/0x6439e7) |
| 004c1215..17 | `TEST EBX,EBX` / `JZ 0x4c1244` | a not-found node joins the right block with EAX = 0; a later right-block call can replace it |
| 004c1219..21 | `PUSH ESI` / `CALL 0x620190` / `CMP EBX,EAX` / `JZ 0x4c1244` | `left_skill(unit)` (the skill list's +8, names.tsv) gives the current left-hand node; when it already is the remembered one the block joins the right block with that pointer in EAX, final only if the right block later skips |
| 004c1223..34 | `MOV EDX,EBX` / `MOV ECX,ESI` / `CALL 0x4d9fc0` / `SUB EAX,0x2` / `JZ 0x4c1244` / `SUB EAX,0x5` / `JZ 0x4c1244` | status check on (unit, node): the two SUBs join the right block for statuses 2 and 7 with EAX = 0, since each SUB runs before its JZ; a later right-block call can replace that EAX (`0x4d9fc0` routes through `FUN_00647960`, skills.md:925) |
| 004c1236..3f | `MOV ECX,[EDI+0x18]` / `MOV EDX,[EDI+0x10]` / three `PUSH`es (key, id, unit) / `CALL 0x643bc0` | the left-slot setter, `RET 0xc`, takes the remembered key/id back on the stack together with the unit |
| 004c1244..82 | same shape over +0xc/+0x14 via `0x6201d0` (`right_skill`, the skill list's +0xc) and `0x643c50` (`RET 0xc`) | the right block is symmetric; its exits jump to the shared epilogue at 0x4c1287 |
| 004c1287..88 | `POP EBX` / `RET` | shared epilogue: EAX whatever the taken path left (the incoming value when both blocks skip at their first gate) |

## Reading

This is the read-back half of an item change: equipment-check.md's step 5
("FUN_004c1200 reads back the stats record built by FUN_004c1160") and the
ponytail note in skills.md:929 ("the remembered hands (FUN_004c1200) aren't
kept"). Each block re-applies one remembered hand skill: look the (id, key) pair
up in the unit's node list, skip when that hand already holds the node, and when
the skill's status is 2 or 7 leave it off — the two `SUB`s at 0x4c122c/0x4c1231
make those jumps enter the right block with EAX = 0, which is the final EAX only
if the right block later skips. The setters `0x643bc0`/`0x643c50` are the
left/right pair names.tsv's skill_buttons_draw line cites for unsetting a slot
(FUN_006470f0 clears, then one of them); they were not traced past their prologues
here. The lookup `0x6439b0` is the shared node search several rows name (skill
id lookups in object_barrel_opened and dual_wield_skill_swap): the record's id
words are compared against a link's head word sign-extended, so an id outside a
signed short cannot match.

## Oracle

    cd tools/emu && .venv/bin/python skill_sync_readback.py --exe /path/to/game.exe --mutation-check

The six callees are hooks with the `RET n` each capture confirms (`0x6439b0`,
`0x620190`, `0x6201d0`: 4; `0x4d9fc0`: bare; both setters: `0xc`): the lookup and
the status return planted answers, the hand accessors answer either the looked-up
node or a different pointer, the setters answer random values that pass through as
EAX. The model simulates both blocks' event order, arguments (unit, id, key
forwarded to each callee) and the final EAX — the last executed hook's answer, 0
when a status 2/7 skip is the last path, or the incoming value when both blocks
skip at their first gate; a later right-block hook replaces a left-block value.
Fixed cases cover: no ids, each block alone, node not found, current equals
remembered, status 2 and status 7 exits, and both blocks restoring; random ones
re-roll those choices. Ten planted defects (`slots_swapped`, `id_source_swapped`,
`extra_key_dropped`, `current_equal_ignored`, `status_two_not_skipped`,
`status_seven_not_skipped`, `eax_skip_arithmetic_lost`, `zero_id_still_looks_up`,
`second_block_needs_first` and `node_zero_still_gates`) diverge on a fixed case,
so each is caught at the default count and at `--count 1`. The function saves only
EBX, so the harness checks EBX returns as a sentinel while ESI/EDI come back
carrying the unit and record pointers they took in; ESP must end balanced.