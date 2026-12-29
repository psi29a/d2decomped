# SOURCE: an item filled into an NPC's inventory and marked for deletion — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `005766d0`, the step
collision.md "Server NPC inventory, hire list and scrolls" (batch 20) lists as
`FillNpcInventory` with lines 0x1a7/0x1a8/0x1a9. Read from the disassembly
(`0x5766d0..0x57676c`, fastcall plus two stack words, `RET 0x8`) and its callers;
run by `tools/emu/npc_inventory_fill.py` (`--mutation-check`). Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x5766d0 0x57676c`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005766d0` | `npc_inventory_fill` | ECX and EDX, plus two stack words: the first word is fatal when null on its own line 0x1a7 (its own `PUSH` before the report pair), the ECX argument on line 0x1a8 and the EDX argument on line 0x1a9, the last two `JMP`ing back to that same pair. The item's field at `[EDX+0xc]` then goes to `FUN_00560420` (`c2s_19_to_cursor`) with ECX the first stack word and EDX the ECX argument, and six words: that field, a pointer to this frame's own first stack slot, then four zeros. The second stack word decides: zero goes to `FUN_00557fd0` with ECX the first stack word and EDX the item block and nothing else runs; otherwise bit 0x10 goes into that block's `+0xc8`, then `FUN_00621000(ECX argument, 1)`, `FUN_0063cc70([ECX argument + 0x60], item)` and `FUN_00628170(item, 1, 1)` | not compared with d2d yet |

The three arguments' roles come from what runs on them: the EDX argument is the
item (its `+0xc` feeds the cursor call, its `+0xc8` takes the mark and it is what
`FUN_00628170` acts on), while the first stack word is only carried along in ECX
to the two calls that leave.

## Callers

`XrefsTo 0x5766d0` (measured 2026-12-23) lists two sites, and both hand the
second stack word a delete flag: `FUN_005368f0` at `0x536999`, which walks a
node list (`0x63dfd0` then `0x63dfa0`) and pushes an item's block plus a **0**
— so that caller only ever reaches the free branch — and `FUN_00576f50` at
`0x576fe4`, which pushes an item plus **1** after `FUN_00576ed0` refuses it.

## The callees

`FUN_00560420` is names.tsv's `c2s_19_to_cursor` (ItemMode.cpp 0x936..0x978):
the item-to-cursor move, whose second stack word here is the address of this
function's own first stack slot, so the callee can read the pointer back.
`FUN_00621000` marks a unit for update and `FUN_0063cc70` is names.tsv's
`inv_changed_add`, queueing a changed item's id in an inventory (Inventory.cpp
0xd09); `FUN_00628170` sets an item's transient masks (items.md:31).
`FUN_00557fd0` is the detach-and-free pair driver collision.md:4273 documents.

## What the oracle pins

Twelve planted model defects, each caught by a fixed case: the first fatal line
taken for the next one, the ECX and EDX guards swapped, the two cursor-call
registers swapped, the pointer argument given the slot after the item's own, the
item field read at another offset, the tested word taken from the first stack
word instead of the second, the mark given as 0x20, the refresh and the queue
calls handed another word, the delete command's mask dropped, the free branch's
call dropped and that same branch taking the mark too. The nine fixed cases cover
each of the three fatal arguments in turn, both arguments null at once, the
delete branch, the free branch, two frames the cursor call writes through (one on
each branch) and a queue call handed a zero inventory word; random cases draw
null arguments, item fields, flag words, both branches and both kinds of write.

The read-back observable is that `+0xc8` word of the EDX argument block, since
the mark is the delete branch's only trace of itself in memory. Everything else
is the ordered list of what each hooked callee was handed.