# ItemMode server helpers, first remaining range

Static trace of all 26 ITEMS/ItemMode.cpp functions below `0055f000` that
were cited or untouched in the gap map generated at source `1265c32d`.
Evidence read: the local stock 1.14d Ghidra export `game_all.c`, with the
matching `research/game114d.asm` instruction listing checked for register
arguments, stack cleanup, dispatch and no-op bodies. These are static
observations unless a later oracle is explicitly named below; they are not
claims of d2d runtime parity.

The decompiler loses register arguments. In particular `FUN_0055bff0`
takes the item in ESI; `FUN_0055c070`/`FUN_0055c110` take item in EAX and
player in EDI; `FUN_0055c470` takes owner in EAX and output pointers in EBX
and EDI. Assertions terminate through the common fatal path; they are not
ordinary failure returns.

| Address | Static finding |
|---|---|
| `FUN_0055bed0` | ECX unit, EDX client. Return unless unit is nonnull, unit flags `+0xc4` lack `0x10`, and mode `+0x10` is 3. Resolve the client's player with `FUN_00537860(client,0)`; send through `FUN_0053ec90` when unit flag `0x1000` is set, otherwise `FUN_0053ecf0`, passing client, player, unit and trailing zero. Those wrappers select item actions 2 and 3 respectively. |
| `FUN_0055bf30` | ECX unit, EDX client: call `FUN_0055bed0` only for a nonnull unit with bit 0 of flags `+0xc4` set. |
| `FUN_0055bff0` | Assert ESI item nonnull. Require item type scroll `0x16` or book `0x12`; use suffix slot 0 as Books-table index through `FUN_006374b0`. Return Books record dword `+8` for scrolls, `+0xc` for books, otherwise -1. Scroll classification wins when both type tests pass. Oracle `tools/emu/item_books_skill.py` checks 16 combinations with type, suffix and table lookups hooked; the null-item assertion is not exercised. |
| `FUN_0055c070` | Assert EDI player and EAX item nonnull. Resolve the item's Books skill with `FUN_0055bff0`, then find that player's skill node with owner -1. If found, add the signed stack argument directly to the node count, without a local clamp; write it through `FUN_00645120`, then send player type/id, skill id and new count through `FUN_0053c520`. Unknown skill or absent node does nothing. Oracle `tools/emu/item_book_count_delta.py` checks 36 cases with all called helpers hooked; null assertions and helper internals are not tested. |
| `FUN_0055c110` | Add/remove the item's contribution to its Books skill count. Unknown skill returns 0. Contribution is stat `0x46` (quantity); zero quantity returns 0 for books, otherwise contributes 1. On add, an absent node causes stat 5 to be incremented and `FUN_00570080` to learn the skill before relookup; failed relookup asserts. Existing nodes add quantity; remove requires a node and clamps subtraction to zero. Set and send the count; on zero clear each selected hand referencing that exact node via `FUN_005701b0(player,hand,0,-1)`, hand 1 for left, 0 for right. Return 1 after updating. Oracle `tools/emu/item_book_count_update.py` exercises ten add/remove and hand-selection cases with callees hooked; missing-node removal and failed relearn assertions are not exercised. |
| `FUN_0055c270` | ECX owner, EDX item: assert both nonnull, and only for player unit type 0 call `FUN_0055c110(1)` with EDI=owner and EAX=item. |
| `FUN_0055c460` | A frame prologue followed by a tail jump to `FUN_0055c2c0`; it adds no independent branch or state change. |
| `FUN_0055c470` | Clear both output pointers. If owner inventory `+0x60` exists, put its wielded weapon in the EDI output. Read body slots 4 and 5; put the opposite hand in the EBX output (slot 5 when wielded equals slot 4, otherwise slot 4). Clear that second output unless its item matches weapon type `0x2d`. |
| `FUN_0055c4d0` | ECX unit, EAX skill node. Return 0 only for `FUN_00647960(unit,node)` status 2 or 7, otherwise 1. This is a narrow status predicate; it does not require status 0. |
| `FUN_0055c4f0` | ESI owner, EDI current skill, EBX hand. For nonnull owner/current skill, read saved skill id/owner pair with `FUN_00623060` when hand is zero, or `FUN_006230c0` otherwise. Find that node and, if different from current and status is neither 2 nor 7, select the saved pair with `FUN_005701b0(owner,hand,id,owner_id)`. Missing, same, or rejected node leaves selection alone. |
| `FUN_0055c560` | EDI skill node and stack owner: read its record through `FUN_00644140`; require signed short `+0x18` positive, that type matching type `0x30` via `FUN_00629b50`, and record byte `+0x14` equal 2. Then return whether `FUN_0055c4d0(owner,node)` accepts it. Return 0 on any failed prerequisite. |
| `FUN_0055c6e0` | ECX owner, EDX item: assert both nonnull, and only for player unit type 0 call `FUN_0055c110(0)` with EDI=owner and EAX=item. |
| `FUN_0055ca00` | ECX/EDX item records and two stack item codes: return 1 when record dwords `+0x80` match the two codes in either order, else 0. No record-null check. |
| `FUN_0055ca40` | EAX inventory iterator, EBX candidate base record, stack candidate item. For candidate quality 7 with valid unique index and unique record flag `+0x2c & 4`, remember that record's signed first word. Walk inventory nodes until null or the candidate itself. Return 1 for a preceding non-stash (page !=1) unique whose file index equals the remembered word, or a preceding non-stash quest item with equal nonzero base byte `+0x12a` and matching item code or an explicit interchangeable pair. Those pairs are `j34/g34`, `bks/bkd`, `d33/g33`, `hst/msf`, `hst/vip`, and `qf2` paired with `qf1`, `qhr`, `qey`, or `qbr`. Return 0 at exhaustion/candidate. Called by `FUN_0055cc90` to refuse duplicate quest/unique pickups. |
| `FUN_0055cf50` | ECX game, EDX player, stack ground item id and output flag. Assert game/player/inventory, clear output. Do nothing while cursor occupied or `FUN_00535060(player)` is nonzero. Resolve type-4 item; wrong mode sets output=1, missing/nonitem does nothing. Pickup permission `FUN_0055cc90` failure emits message `0x13`. Otherwise remove the ground-room entry; item category 4 goes to gold handling `FUN_0055c850`. Other items detach path/collision, clear unit flag 2, set inventory cursor, set mode 4, set item command flag `0x40`, page `0xff`, mark player changed, clear unit flag `0x2000000`, queue inventory update and run `FUN_00543d80`. Finally update player via `FUN_00553380`. |
| `FUN_0055d560` | ECX owner, EBX item, ESI ten-dword output. Assert owner/item, zero all ten flags. Outputs 0..4 test item types `0x1b,0x23,5,6,0x33`; output 5 tests weapon `0x2d`; output 6 tests `FUN_006289c0` (two-handed). Output 7 is true for player class 4, or player class 6 with type `0x43`. Output 8 is true for throwable items or nonzero stat `0x7d`; output 9 tests type 10. Used by auto-equip compatibility, not a standalone equip operation. |
| `FUN_0055d930` | Empty body; the only instruction is `RET 4`. It consumes one stack argument and does not establish a return value. |
| `FUN_0055d940` | EDI owner, ESI item, stack game: remove wield bookkeeping through `FUN_0063d2b0(owner.inventory,item)`. If `FUN_00621190(item)` is 1, call `FUN_0055c730(game,item,owner,1,1)`; otherwise return. |
| `FUN_0055d9d0` | EAX unit, ESI output: snapshot stat ids 6,8,10 at output dwords 0..2. Snapshot right skill id/owner at dwords 3/5 and left id/owner at 4/6, using `FUN_00643ad0` and `FUN_00643ce0`. Missing hand becomes id 0, owner -1; real nodes keep their actual owner. |
| `FUN_0055df10` | ECX game, EDX owner, stack item and notify flag. Assert game/owner; call `FUN_0063ad90(owner.inventory,item)` to unlink the owned item and assert it returns exactly item. Clear item unit flag 2 before lookup when nonnull. Read page, obtain grid geometry and call `FUN_0063bcf0` (empty in stock), then set page `0xff`. Optional notify calls `FUN_00571600(item,owner_client)`; always finish `FUN_00557fd0(game,item)`. The real unlink occurs in `FUN_0063ad90` through `FUN_0063aaf0`; the separate empty grid helper adds no further removal. |
| `FUN_0055e8e0` | EAX game, EDI source item, ESI 0x84-byte output, one stack argument. Zero output; set game at `+8`, item level `+0xc`, game word `+0x78` at `+0x2a`, argument `+0x14`, constants `+0x18=4`, `+0x28=1`, `+0x30=2`, `+0x40=2`. Copy item coordinates to `+0x1c/+0x20`, pointer to unit seed `item+0x20` to `+4`, item `+0x28` to `+0x48`, and `FUN_00627df0(item)` result to `+0x4c`. Coordinates use direct static path fields for unit types 2,4,5 and dynamic path getters otherwise (zero for missing dynamic path). This prepares the item creation/duplication argument block; no allocation occurs here. |
| `FUN_0055e9a0` | Constant-zero stub: `XOR EAX,EAX; RET 8`, consuming two stack arguments. |
| `FUN_0055eb30` | ECX game, EDX player, stack cursor item id, belt item id and output flag. Assert game/player; clear output. Require source type-4/mode-4 and Beltable, and target type-4/mode-2 (wrong target mode sets output=1). Unlink target through `FUN_0063ad90` and require its return is exactly target, then remove its book/scroll skill contribution, clear unit flag 2, redo owner stats, make target cursor mode 4 and command flag `0x1000`, queue update. Put source at target belt coordinate; failures in placement assert. Add its skill contribution, clear flag 2, redo stats when `FUN_0062ff70` permits, set source mode 2/page `0xff`/command flag `0x1000`, queue update, recompute requirements through `FUN_0055dbc0`, return 1. Invalid initial item/type/Beltable returns 0. |
| `FUN_0055ed30` | ECX game, EDX owner, stack item: clear unit flag 2 for nonnull item, then unlink item with `FUN_0063ad90` and assert its return is exactly item. Obtain item X coordinate, call `FUN_0063c550(inventory,x)` (stock empty), and finish `FUN_00557fd0(game,item)`. The real unlink occurs through `FUN_0063ad90`/`FUN_0063aaf0`; the empty belt helper adds no further mutation, and this routine does not change item mode. |
| `FUN_0055edc0` | EDX owner, stack belt index. Select column `index & 3`; examine four slots column + 4*row. Maintain destination row count advancing only for occupied slots. An occupied item above a gap is passed to the real belt placer `FUN_0063c4f0` at destination column+4*count (the return is ignored), has item flags `0x400` and 1 set and `0x4000` cleared if present, marks owner changed and queues an inventory update, then calls empty `FUN_0063c550` on old slot. Occupied items already contiguous are left alone. |
| `FUN_0055eea0` | ECX game, EDX owner, stack item: return 0 unless nonnull item is exactly inventory cursor. On match obtain owner client, set bit `0x20` in a local word (the word is not subsequently passed), send S->C `0x42` through `FUN_0053d2e0(client,owner)`, clear cursor with `FUN_0063c180(inventory,0)`, finish `FUN_00557fd0(game,item)`, return 1. It clears the cursor reference but does not free the item in this routine. |

Remaining unknowns are deliberately bounded: helper return/status meanings
are retained numerically where no semantic name was established; the empty
grid/belt helpers add no effects. Inventory unlink is real through `FUN_0063ad90`/`FUN_0063aaf0`; belt placement `FUN_0063c4f0` checks Beltable and 1x1 dimensions, then `FUN_0063c4c0` calls `FUN_0063afd0` to unlink/relink and update coordinates. The compaction caller ignores placement failure. No gameplay
correction is proposed by this trace, and no original/port runtime comparison
was performed.

## Live oracle (seven functions)

`tools/emu/items_mode_early_live.py` runs `FUN_0055ca40`, `FUN_0055cf50`,
`FUN_0055d560`, `FUN_0055df10`, `FUN_0055e8e0`, `FUN_0055eb30` and
`FUN_0055edc0` in game.exe with the subsystem calls hooked and logged
(register and stack arguments), and compares the sequences with models
written from the decompile and assembly (1150 cases; eight negative controls).
Results beyond the table above:

- `FUN_0055ca40` walks real item nodes (`FUN_0063dfd0` item, `FUN_0063dfa0`
  next via item data `+0x5c`/`+8`) and stops at the candidate; a non-item node
  ends the walk with 0. Rune-group pairs run in both orders through the real
  `FUN_0055ca00`. Stash (page 1) items did not match in any tested case.
- `FUN_0055cf50`: cursor occupied or `FUN_00535060` nonzero returns with the
  output 0 and nothing else; a non-ground mode sets the output to 1; denied
  pickup sends message `0x13`. Gold takes `FUN_0055c850`; other items run
  path/collision removal, set the cursor, mode 4, flag `0x40`, page `0xff`,
  re-own, add to the inventory and `FUN_00543d80`. `FUN_00553380` followed in
  both tested pickups. Asserts: lines `0x558` (game), `0x559` (player), `0x55e` (inventory).
- `FUN_0055d560` asserts `0x675` (item null) and `0x676` (owner null); the ten
  flags are exactly the type tests listed above.
- `FUN_0055df10` asserts `0xf6f`, `0xf70`, `0xf76` (unlink null) and `0xf77`
  (unlink returned another item). `FUN_0045ae20` is cdecl and its three stack
  words are not popped: they become arguments 5..7 of the eight-word
  `FUN_0063bcf0` call (inventory, `FUN_0045adf0` result, `FUN_0045ae20` result,
  `FUN_00621050` result, 0, page).
- `FUN_0055eb30` asserts `0x128a`, `0x128b`, `0x12b8`, `0x12b9`, `0x12d4`
  (`FUN_0063b210` failure) and `0x12d8` (`FUN_0063c4f0` failure). The source is
  placed at the slot of the target's `FUN_0045adf0` result.
- `FUN_0055edc0` ran on the 16 occupancy patterns of a column for indices
  0..3, 4, 7 and 0xfe (column = index & 3).

Six of these seven have no one-for-one d2d function that cites them; d2d is
not compared there. Not traced: the hooked callees' own bodies.

## FUN_0055edc0 ported

d2d's `rules::belt_column_moves` / `belt_column_drop`
(components/rules/items/belt_column.cpp) is `FUN_0055edc0`, and
`tools/emu/belt_column.py` diffs it with game.exe: 608 cases (box indices
0..15, 16, 0x7fffffff, 0xffffffff; every occupancy of the index's column,
the other boxes full and then empty), the moves as game.exe's place calls
log them (`tests/belt_column_cases.inc`, `test_belt_column`). It runs where
game.exe calls it: a belt item lifted to the cursor (`FUN_00562250`, C->S
0x24: the World's `cmd::ToCursor`), and a belt use (`FUN_00562390`, 0x26:
`rules::drink_at` for a potion, `World::read_portal` for a scroll). Before
the port, d2d's drink moved each item above down one row, so a gap stayed
(boxes 0 and 8 full: drinking 0 left the potion at 4), and a lift or a
scroll read dropped nothing.
