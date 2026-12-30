# FUN_0056ace0 — `saved_item_batch`

The batch reader behind the save's `"kf"` subsection. XrefsTo on 2026-12-28
lists one call site, `FUN_0056ae50` at `0056aec0` (/tmp/bk864-x.txt): that
handler reads the client record's tag word at `[EDI+0x70]`, requires `0x666b`
("kf"), and hands this function a reader over the subsection together with the
client record. On a 1 answer the caller runs `FUN_00624690(item, 3)` and stores
the advanced cursor. net-join.md:227 describes the same subsection from the
caller's side: `FUN_00538700` gets the unit id the save's `0x666b` subsection
made, or `-1` for a null unit.

## The disassembly (0x56ace0..0x56ae46)

Entry: ECX the game (kept in EBX), EDX a word saved at `[EBP-0x10]` for
`item_put_back`, and four stack words — `[EBP+8]` the answer cell, `[EBP+0xc]`
a pointer to the cursor, `[EBP+0x10]` the end of the byte run, `[EBP+0x14]` the
client record. `RET 0x10`. The prologue zeroes `[EBP+8]` at `0056ad07` and
loads ESI from `[EBP+0xc]`, so the cursor starts at the word the caller put
there.

| Address   | Instruction                                       | Reading                                                                    |
|-----------|---------------------------------------------------|----------------------------------------------------------------------------|
| 0x56ace6  | `MOV EAX,[EBP+0xc]; MOV ESI,[EAX]`                | the starting cursor, read through the second stack word                    |
| 0x56aced  | `MOV EAX,[EBP+0x10]; SUB EAX,ESI`                 | the run's byte count, kept at `[EBP-4]`                                    |
| 0x56ad10  | `CALL 0x62ae20`                                   | saved_item_header(reader, cursor, size, 1, &local): five stack words       |
| 0x56ad15  | `CMP dword ptr [EBP-0x30],-1; JZ 0x56ae3e`        | a `-1` header word on this first step ends the batch                       |
| 0x56ad33  | `CALL 0x558cb0`                                   | item_from_record: six stack words, the unit out in EAX                     |
| 0x56ad3d  | `JZ 0x56ae3e`                                     | a null unit ends the batch, with nothing freed                             |
| 0x56ad43  | `ADD ESI,[EBP-4]; CALL 0x564cb0`                  | the cursor moves past the record; stub_564cb0 over the unit                |
| 0x56ad4d  | `MOV EAX,[EBP-0x1c]; MOV [EBP-0x14],EAX`          | the step limit, the reader struct's `+0x14` word saved_item_header wrote   |
| 0x56ad58  | `MOV [EBP-8],ECX; MOV [EBP-0xc],0`                | the answer unit, and the later-step counter at 0                           |
| 0x56ad62  | `JG 0x56adb3`                                     | a limit that is not positive skips the loop; the tail runs on the answer   |
| 0x56ad68  | `CALL 0x628110; TEST EAX,0x4000000`               | the tail: the answer's item flag 0x4000000                                 |
| 0x56ad78  | `CALL 0x62bed0`                                   | the Runes.txt row lookup for that flag                                     |
| 0x56ad87  | `CALL 0x563470; MOV [EBP-8],0`                    | item_put_back takes the answer back and the stored word becomes 0          |
| 0x56ad9d  | `MOV dword ptr [EDX],ESI`                         | the cursor is stored through the second stack word                         |
| 0x56ada0  | `MOV dword ptr [EAX],ECX; MOV EAX,1`              | the answer through the first stack word, and a 1 result                    |
| 0x56adc4  | `CALL 0x62ae20`                                   | the same header call for the next record; its answer is not tested here    |
| 0x56addd  | `CALL 0x558cb0`                                   | the next unit; a null goes to `0x56ae34`, the free-then-fail path          |
| 0x56adf5  | `CALL 0x624690`                                   | FUN_00624690(unit, 4): the batch mode                                      |
| 0x56ae0c  | `CALL 0x451f50`                                   | the answer's id, `[unit+0xc]` or `-1` for a null unit                      |
| 0x56ae18  | `CALL 0x562660`                                   | FUN_00562660: seven stack words, the socket-insert and runeword path       |
| 0x56ae1f  | `JZ 0x56ae34`                                     | a 0 answer frees the batch's answer and fails                              |
| 0x56ae2d  | `JL 0x56adb0`                                     | the counter is compared after the body, so the limit is a lower bound      |

Two details the loop turns on. The limit is copied once into `[EBP-0x14]`
before the loop and compared against afterwards: a successful batch reads one
initial record plus max(limit, 0) later records, so a limit of 0 or less reads
only the first record.
The header's `-1` is tested only on the first step: inside the loop the call at
`0056adc4` has no `CMP` after it, so a `-1` there changes nothing and the step
proceeds to item_from_record.

## The oracle

`tools/emu/saved_item_batch.py` plants a run of record sizes and a script per
step for saved_item_header (the header word it writes to the reader struct and
the step limit it writes to `+0x14`), item_from_record (the unit it answers)
and FUN_00562660 (the insert result), then compares the result, both caller
words and the whole call log with a Python model. The hooks cover 0x62ae20,
0x558cb0, 0x564cb0, FUN_00624690, FUN_00451f50, FUN_00562660, FUN_00628110,
FUN_0062bed0, item_put_back and FUN_00555600, so the model owns the loop, the
cursor arithmetic and the two output writes. Thirteen fixed cases cover a
header that answers `-1` on the first step, a null unit on the first step, a
limit of 0, a limit whose second record is missing, a null unit and a failed
insert on a later step (the answer freed), a batch that fills its limit, a
runeword answer with a row, a flagged answer without a row (put back, the
stored word cleared to 0) and a later step's flag ignored; random runs bring
the total to 37 at the default count. Ten planted defects — the cursor left on
the first record, the batch stopping one step early, the answer or the cursor
not stored, a failed later step still answering 1, the answer not freed, the
first header's `-1` ignored, the runeword check dropped, a flagged answer
without a row kept, and a limit of 0 taking one record — each diverges; caught
at the default count and at `--count 1`.

d2d has no counterpart of this function by name; the save reader's `"kf"`
subsection is described from the caller's side in net-join.md:227, and the
item bitstream loader it calls is in items.md:268.