# FUN_004c2540 — `item_apply_location`

The placement tail of the item-action family: XrefsTo on 2026-12-17 finds eight
callers, each in the band items.md documents — FUN_004c2c80 (item action for a
player or unit), FUN_004c3070, FUN_004c3380 (equipment-location update),
FUN_004c3760 (hand-slot change), FUN_004c3f60 (move into the inventory path),
FUN_004c42a0, FUN_004c44d0 and FUN_004c4740. The rows for those handlers in
items.md describe them as applying "the packet's location/coordinates"; this is
where that happens. ESI carries an item-unit object — the two call sites read so
far take it from their own constructors (FUN_004c0ff0, items.md:752), and at
0x4c3534 both coordinate words are zeroed after the push.

## The disassembly (0x4c2540..0x4c25a6)

| Address   | Instruction                          | Reading                                                |
|-----------|--------------------------------------|--------------------------------------------------------|
| 0x4c2543  | `TEST ESI,ESI; JNZ 0x4c2566`         | a null object runs the assert trio below; the stock exit does not return, while the oracle's exit hook returns so execution reaches the dispatcher |
| 0x4c2547  | `PUSH 0xac; CALL 0x408090`           | `assert_caller_address` (names.tsv) with line 0xac pushed; its answer goes to AppError `FUN_00408a60` together with the word at 0x6cc837 — an empty string in the table — and the caller cleans three words (`ADD ESP,0xc`) |
| 0x4c255f  | `PUSH -1; CALL 0x681e09`             | exit -1 through the CRT's doexit; the stock exit does not return, while the oracle's exit hook returns and execution reaches 0x4c2566 |
| 0x4c2566  | `XOR EAX,EAX; CMP [EBP+0xc],EAX`     | the second stack word gates the room lookup; zero skips it with EDX left at 0 |
| 0x4c256d  | `TEST BX,BX / TEST DI,DI`            | both 16-bit coordinates zero also skip the lookup even with the gate set |
| 0x4c257d  | `CALL 0x465420`                      | the room finder (collision.md:2026): ECX the 16-bit x (MOVZX ECX,BX) and EDX the 16-bit y (MOVZX EDX,DI); its answer becomes the dispatcher's EDX |
| 0x4c2585  | pushes `0`, `[EBP+8]`, the two 16-bit coordinate words     | the first stack word is a location code — cursor-units.md:119 speaks of the modes this pair reaches in `FUN_004c1910` |
| 0x4c2594  | `CALL 0x4c1910`                      | the mode dispatcher with ECX the object, EDX the room-or-zero and four words (the x word on top, the y word, the code, 0); it exits `RET 0x10` at 0x4c1a45 |
| 0x4c259e  | `CALL 0x628280`                      | two words (the object on top, then the third stack word): a type-4 gate stores the stamp's low byte at the sub-object's +0x14 plus 0x45 (`RET 0x8`) |
| 0x4c25a3  | `POP EBP; RET 0xc`                   | pops the three stack words; the answer in EAX is the tail's |

The real callees keep ESI and EBX/DI alive across their calls — the code re-reads
each of them after the dispatcher — and the oracle's hooks honour that by not
touching registers.

## The oracle

`tools/emu/item_apply_location.py` hooks the assert trio, the room finder, the
dispatcher and the tail: ASSERTER, APP_ERROR and INNER take no stack words (the
caller cleans), EXITER takes one (the `-1` it is called with), and the dispatcher
and the tail take their real pops (4 and 2). Each answers a fresh random value
per case; the function's own EAX is then the tail's answer. No object memory is
needed because nothing dereferences the object. The model reproduces the event
order: the assert block on a null object followed by the rest of the path, the
room lookup only under a non-zero gate with at least one 16-bit coordinate set, and its answer
threaded into the dispatcher's EDX. Six fixed cases cover a normal placement, a
zero gate, both 16-bit coordinates zero with the gate set, a null object, a lone
x coordinate and BX=0x100 (which still triggers the lookup and passes 0x100);
random padding brings the total to 60. The comparison is the ordered event log,
EAX, the post-call ESP after `RET 0xc`, and EBP/ESI/EBX/EDI as they were sent.
Planted defects — a lost both-coordinates-zero guard, a dropped room answer, the
coordinate pair swapped into the dispatcher, the stamp word replaced by the gate, a
null object returning early as the game would and an assert line off by one —
each diverge on a fixed case and are caught at the default count and at
`--count 1`. Checks game.exe only; d2d has no counterpart yet.