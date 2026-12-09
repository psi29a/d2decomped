# FUN_0058f9c0 — `quest_intro_bit_gate`

A predicate callback stored at record +0xec by the quest-record constructor
FUN_0058fa20 (`XrefsTo 0x58f9c0`: the single data store `0058fa79 -> 0058f9c0`).
The same constructor stores FUN_0058f8f0 (`quest_npc_intro_block_send`, T251) at
+0xa0 and FUN_0058f9b0 (`quest_record_byte_clear`, T252) at +0xe8.

## Shape

Fastcall-style with one stack argument used, `ret 0xc`: ECX is a unit-like context,
EDX an id, `[ebp+8]` the payload pushed through to player_data; AL comes back 1
only when three gates pass, 0 otherwise:

| Address    | Instruction                              | Role                                                    |
|------------|------------------------------------------|---------------------------------------------------------|
| 0x58f9c3   | `mov eax,[ebp+8]`                         | payload                                                 |
| 0x58f9cb   | `mov edi,[esi+4]`                          | index-source pointer (`ctx+4`)                           |
| 0x58f9d1   | `call FUN_006221a0` (player_data)          | payload on the stack, unit in ECX                        |
| 0x58f9d6   | `movzx ecx,byte [edi+0x6d]`                | difficulty index byte                                    |
| 0x58f9da   | `mov eax,[eax+ecx*4+0x10]`                 | flags word out of player_data + 0x10                     |
| 0x58f9e3   | `call FUN_0065c310` (word, 1, 0)           | quest-1 bit-0 test; result exactly 1 fails the gate      |
| 0x58f9ed   | `cmp ebx,0x94; jnz out`                    | the id must be 0x94                                      |
| 0x58f9fc   | `call FUN_005723c0` (payload, ctx+4, 0x94) | NPC intro bit test of T251's family; nonzero fails       |

## The oracle

`tools/emu/quest_intro_bit_gate.py` hooks the three callees with synthetic return
values and checks the gate result plus each argument tuple: player_data gets the
context in ECX and the payload on the stack; the bit test sees the planted flags
pointer with constants 1 / 0; the intro test sees (payload, ctx+4, 0x94). Mutants
`bit_result_ignored`, `id_gate_ignored`, `intro_test_ignored` and `gate_id_swapped`
drop or swap one gate; each is caught at the default count and at `--count 1`.