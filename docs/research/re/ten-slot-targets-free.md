# FUN_005b1b70 — `ten_slot_targets_free`

A fastcall sweep that frees target lists stored at ten consecutive dwords of one
structure, starting at +0x10f8 — the same field `targets_free` (FUN_005b1a20) indexes
with a unit's +0xd0 word. XrefsTo for the entry came back empty (measured 2026-12-10):
no recorded call site and no data reference, so which structure carries these heads is
unverified here; the callee contract fixes the offset family.

## The disassembly (0x5b1b70..0x5b1bb1)

| Address  | Instruction                             | Role                                            |
|----------|-----------------------------------------|--------------------------------------------------|
| 0x5b1b73 | `TEST EBX,EBX` / `JZ 0x5b1bb0`          | a null argument returns at once                  |
| 0x5b1b77 | `MOV EAX,[EBX+0x10f8]`                   | loads slot zero before the loop starts           |
| 0x5b1b85 | `MOV EDI,0xa`                            | ten iterations                                   |
| 0x5b1b92 | two null tests around the dereference   | a null slot word or a null first node dword skips|
| 0x5b1b9e | `CALL FUN_005b1a20`                      | fastcall with ECX the argument, EDX the node word|
| 0x5b1ba3 | `MOV EAX,[ESI+4]`, `SUB EDI,1` / `JNZ`  | next slot word, one fewer iteration              |
| 0x5b1bb1 | `RET`                                   | caller cleanup; the function stores nothing      |

The loop loads its words from arg+0x10f8 through +0x1123 (ten slots four bytes apart),
calls targets_free with the argument itself as the game pointer and the node's first
dword as the unit, then discards each callee answer. After the tenth processed slot it
reads one more dword at +0x1120 into EAX and drops it on return; that trailing read is
the function's only visible side effect besides the calls.

## The oracle

`tools/emu/ten_slot_targets_free.py` hooks targets_free as a fastcall callee, records
each (ECX, EDX) pair and checks them plus the returned dword against the model above.
Mutants `unit_word_ignored`, `slot_word_used_as_unit`, `game_arg_wrong`, `count_nine`,
`order_reversed` and `tail_read_skipped` are each caught at the default count and at
`--count 1`. Cases include null slot words, nodes with a zero first dword and a null
argument, so both gate directions and the early return are covered.