# SOURCE: an item moved into the NPC proxy inventory — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `00576650`, the step
collision.md "Move an item off the NPC into the proxy inventory" (batch 30)
describes in prose. Read from the disassembly (123 bytes, `RET 0xc`) and its
callees; run by `tools/emu/npc_item_to_proxy.py` (`--mutation-check`), which
hooks each callee, records the registers and stack words it is handed and the
read back of the item's +0xc8 after the run. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x576650 0x5766cc`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00576650` | `npc_item_to_proxy` | ECX the player, EDX the NPC, and three stack arguments: the item, the game and a flag. A null item or a null NPC returns at once with the incoming EAX. `FUN_00536c50(game, player, npc)` then names the player's proxy inventory for that vendor and a null answer returns too. `FUN_00560420` (`c2s_19_to_cursor`) runs with the item's id at +0xc, the address of the item's own stack slot, two zeros, that inventory and a zero, ECX the game and EDX the NPC. With the flag nonzero, bit 0x10 goes into the item's +0xc8, then `FUN_00621000(npc, 1)`, `FUN_0063cc70(inventory, item)` and `FUN_00628170(item, 1, 1)`; with it zero, `FUN_00557fd0(game, item)` detaches and frees the item. The value the last call leaves is the value returned. One caller (XrefsTo, measured 2026-12-15): `FUN_00576f50` at 0x576fff | not compared with d2d yet |

## The callees

`FUN_00536c50(game, player, npc)` is store.md's vendor proxy lookup: the
0x40-slot pool at `game + 0x1d24` for the NPC's id, then that record's list
walked for the node whose id is the player's, returning its inventory, or 0.
`FUN_00560420` is names.tsv's `c2s_19_to_cursor` (ItemMode.cpp 0x936..0x978);
its six stack words are the item id, a pointer to the caller's item argument,
two zeros, the inventory and a zero, and its answer is not read here.
`FUN_00621000` marks a unit for update and `FUN_0063cc70` queues a changed
item's id in an inventory, both named in items-mode-late.md. `FUN_00628170`
sets an item's transient masks, the pair items-mode-late.md separates from the
persistent flags set by `FUN_006280d0`. `FUN_00557fd0` sends a packet through
`FUN_005538d0` and tail-jumps into `FUN_00555600`, the free detach-item.md
cites.

## What the oracle pins

Twenty-four planted model defects, each caught: the item guard and the NPC
guard dropped, the guarded return handing back 0 in place of the incoming EAX,
the lookup's two register operands swapped or given the item in place of the
NPC, the null inventory guard dropped, the move handed the dword after the
item's id, the slot after the item's own, the item in place of the inventory,
a zero word turned into a 1 or the call dropped, the flag test dropped or the
branch inverted, the +0xc8 write dropped or given the mask 0x20, the update,
queue and masks calls dropped with one argument each wrong, their queue
operands swapped, the detach dropped or its operands swapped and the three
stack words left on the stack. Fixed cases cover a flag set and clear, a null
item, a null NPC, an inventory that is null with either flag, an id that
differs from the dword after it and a +0xc8 that already carries other bits;
23 more are random at the default --count 32.

Two details the cases pin through the real code: the second word of the move is
the address of the caller's own item argument on the stack, so the callee can
read the pointer back, and the returned value is whatever the last call left in
EAX, which on the two guarded returns is the value the function was entered
with.