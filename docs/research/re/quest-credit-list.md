# FUN_00595420 — `quest_credit_list`

The act-1 cellar kill path (quests-act1.md "Countess death `FUN_00595710(rec, ev)`")
names this function in its pseudocode at line 845 and summarises it at line 861 as
"each member of d+0x8c lacking bit 0 → set 13 and 0, plus voice if voice != 0".
`XrefsTo 0x595420` shows the single call site `005957ef -> 00595420
[UNCONDITIONAL_CALL] in FUN_00595710`, so the list it walks is the framework guid
list at a1q5 data +0x8c that quests-act1.md's field table describes as "32 entries;
count u16 at list+0x80 = d+0x10c", filled by `FUN_00545200` for the cellar-5
participants.

## The disassembly (0x595420..0x5954b4, two stack arguments, `ret 8`)

| Address   | Instruction                                     | Reading                                              |
|-----------|-------------------------------------------------|------------------------------------------------------|
| 0x595426  | `XOR EAX,EAX` / `CMP word [EDX+0x80],AX`        | the member count is the word at +0x80 of the pointer |
| 0x59543b  | `JBE 0x005954b0`                                | a zero count leaves before the loop starts           |
| 0x59543e  | `MOV EBX,[EBP+8]`                               | the quest number                                     |
| 0x595447  | `MOV EAX,[EDX+EAX*4]`                           | the member id, read from the pointer itself          |
| 0x59544f  | `CALL 0x00552f60` (ECX the game, EDX 0)         | the unit an id names                                 |
| 0x595458  | `JZ 0x00595497`                                 | a null answer skips that member                      |
| 0x59545b  | `CALL 0x006221a0`                               | `player_data` of the unit                            |
| 0x595460  | `MOVZX ECX,byte [ESI+0x6d]`                     | the difficulty byte off the game                     |
| 0x595464  | `MOV ESI,[EAX+ECX*4+0x10]`                      | the flags object, the same slot `player_quest_flags` reads |
| 0x59546c  | `CALL 0x0065c310` (object, quest, 0)            | bit 0 of the quest's slot                            |
| 0x595474  | `JZ` falls through / `CMP EAX,1; JZ`            | an answer of exactly 1 skips the member              |
| 0x59547a  | `CALL 0x0065c360` (object, quest, 0xd)          | set bit 13 of the slot                               |
| 0x595483  | `CALL 0x0065c360` (object, quest, 0)            | set bit 0 of the slot                                |
| 0x59548d  | `TEST EDX,EDX` / `JZ`                           | a zero voice id skips the sound                      |
| 0x595492  | `CALL 0x00553380` (ECX the unit, EDX the id)    | the unit's voice event                               |
| 0x5954ac  | `JL 0x00595444`                                 | the walk runs while the index is under the count     |

The pointer in EDX is the list itself: the caller passes `LEA EDX,[RBX+0x8c]`, so
the ids start at offset 0 and the count word sits 0x80 bytes above it. The loop
reloads ESI from `[EBP-8]` at 0x595444 because the flag accessors take ECX.

Both flag accessors forward to `FUN_00410b30` (test) and `FUN_00410b10` (set),
which build `index = quest * 16 + value`, read the byte at `array + (index >> 3)`
and mask it with `1 << (index & 7)` through the table at 0x6ce268. A quest
therefore owns a two-byte slot, which is why the "set 13 and 0" of quests-act1.md
line 861 is two separate calls rather than one word write.

## The oracle

`tools/emu/quest_credit_list.py` runs game.exe's own code with the five callees
hooked: `FUN_00552f60` answers a scripted unit or zero, `player_data` answers a
scripted record, the two flag accessors read and write a scripted bit array through
its object, and `FUN_00553380` records its arguments. The rig writes the game block
with its difficulty byte, the list header with its count and ids, the flags object
and the record slot, and presets bits of the array, so the walk's own gating and
the order of the calls are the claim. The observable is the ordered hook log
together with the flag bytes after the call.

Eight fixed cases cover an empty list, one member credited, one member whose slot
already holds, a lookup miss, a zero voice id, three members with the slot preset
(a lookup miss and two already credited), a zero count with a member present, and bit 1 of the slot set
with bit 0 clear; random cases up to `--count` (default 24) roll the list length,
the count, the quest slot, the misses and the presets. Nine planted defects —
`count_gate_dropped`, `lookup_type_wrong`, `miss_not_skipped`, `test_bit_wrong`,
`already_done_not_skipped`, `set_value_wrong`, `zero_value_dropped`,
`voice_always` and `voice_never` — each diverge on a fixed case, so they are caught
at the default count and at `--count 1`.