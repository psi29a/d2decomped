# FUN_0058a2a0 — `ice_item_carried_check`

Reports whether the `ice ` item is held, first by the unit itself and then by a
party member. quests.md:263 lists `ice ` as the a5q3 carried key ("a5q3
`LAB_0058a1e0`: `ice ` carried: data +0xd8 + 1") and the queue cites
Quests/a5q3.cpp for this function; quests-act5.md:129 is the Prison of Ice
section. The function arrives with the quest record in EDI and the unit in EBX,
which is how its only caller hands them over.

`XrefsTo 0x58a2a0` lists one call site, measured 2026-12-14: `FUN_0058a300` at
0x58a34f, which keeps the record in EDI and reloads EBX from its saved EDX just
before the call.

## The disassembly (0x58a2a0..0x58a2f4)

| Address  | Instruction                                | Role                                                            |
|----------|--------------------------------------------|-----------------------------------------------------------------|
| 0x58a2a0 | `MOV ECX,[EDI+0x4]` / `PUSH 0x20656369` / `MOV EDX,EBX` | the record's list, the four characters `ice `, the unit |
| 0x58a2aa | `CALL FUN_00558110` / `TEST EAX,EAX` / `JZ` | the unit's item scan; a hit answers 1                          |
| 0x58a2b9 | `PUSH ESI` / `MOV ESI,[EDI+0x18]`          | the record's player block, kept for the flag                   |
| 0x58a2bf | `CALL FUN_00554630` / `MOVZX EDX,AX`       | the unit's party word                                          |
| 0x58a2c7 | `CMP DX,0xffff` / `JNZ`                    | no party word answers 0                                        |
| 0x58a2d2 | `PUSH 0x0` / `MOV byte ptr [ESI+0xe2],0x0` / `PUSH 0x58a270` | the flag cleared, then the walk's two words |
| 0x58a2e3 | `CALL FUN_00540510`                        | the party walk, ECX the record's list                          |
| 0x58a2ea | `CMP byte ptr [ESI+0xe2],AL` / `SETNZ AL`  | the answer is whether the walk set the flag                    |
| 0x58a2f4 | `RET`                                      | the three callees clean their own words                        |

The key travels by value: `FUN_00558110` compares the stack word against an item
code it reads through `FUN_00628590` (0x558139), so 0x20656369 is the four
characters rather than a pointer. `FUN_00554630` (31 bytes) answers 0xffff when
the unit has no +0x80 member or its +0 word is set, and otherwise tails into
`FUN_00540710`. The callback the walk runs, at `0x58a270`, pushes the same key
into `FUN_00558110` for the member in ECX, takes `FUN_00543640(member, 3)` and
sets the byte at its +0x18 plus 0xe2 — the byte this function clears before the
walk and tests after it.

## The oracle

`tools/emu/ice_item_carried_check.py` builds the record and its player block in
the heap and hooks the three callees as recorders, with the walk hook also
scripting the byte the real callback would leave. It checks the recorded calls in
order, the answer, the stack the plain `RET` takes and the preserved
EBX/ESI/EDI/EBP. Run it as `cd tools/emu && .venv/bin/python
ice_item_carried_check.py --exe <game.exe> --mutation-check`: `ok: 32 cases for
FUN_0058a2a0 ice_item_carried_check` with 14 `caught` lines and `mutants ok`, and
the same 14 at `--count 1` (`ok: 8 cases`). The mutants
`carry_result_ignored`, `carry_returns_zero` and `carry_key_wrong` bend the first
scan; `first_argument_not_the_record` and `unit_argument_dropped` bend its two
inputs; `party_word_not_masked` and `party_test_inverted` bend the party test and
`party_call_skipped` the call; `walk_skipped`, `callback_address_wrong`,
`walk_second_word_not_zero` and `walk_words_swapped` bend the walk;
`flag_read_before_the_walk` and `answer_is_the_flag_byte` bend what comes back.

Fixed cases cover a direct hit, no party word, a party walk that finds nothing,
one that sets the flag, a flag already set on entry, a party word 0x1ffff whose high half is set and whose low word is 0xffff, which
takes the no-party return, a walk that leaves the byte at 2, and a case where
the unit already holds the item and has a party word.