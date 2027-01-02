# UNIT\Item.cpp, the client's item units: ported functions checked against game.exe

Functions listed as ported with no oracle (issue #1271), run in tools/emu on
game.exe 1.14d. Each section names its oracle and what the check does not
cover. Where d2d has something to call, it is diffed; most of these handlers
drive client item units, inventories and grids that d2d replaces with its own
design (see each section). Background: [items.md](items.md),
[items-lifecycle.md](items-lifecycle.md), [collision.md](collision.md).

## An item's use sound (FUN_004c17f0)

The base row's usesound (+0x126), only when its dropsound (+0x124) is above 0;
a unique (quality 7) or set item (5) whose file index is in its table and
whose own dropsound is above 0 takes that row's usesound instead, even an
empty one. An unidentified item is not treated differently.

Checked: `tools/emu/item_use_sound.py` (1572 cases: no base row, each quality,
indices out of the table, drop and use ids of -1, 0 and more) against d2d's
`item_sound(use = true)` in `tests/game/test_item_use_sound.cpp`. They agree.

Not covered: building the rows from the real tables; the callers; the drop
sound (FUN_004c1d60), which is not in this set.

## Into a grid (FUN_004c2970)

Sets the item's position, adds it to the owner's inventory (FUN_0063b210;
missing inventory asserts, line 0x413; a refusal ends there), places it on the
page's grid (FUN_0063bcc0; a refusal ends there) and, for the client's own
player, plays the item's drop sound (page 1) or takes the cursor away
(otherwise). Page 3 (the Cube) with row code (+0x80) `hst ` or `qf2 ` starts
the Transmute flash (FUN_0048a540).

Checked: `tools/emu/item_client_place.py` (1520 cases; every hooked call's
arguments). The codes that start the flash are frozen for
`tests/test_transmute_flash_item.cpp`, which runs d2d's
`rules::transmute_flash_item`. They agree.

Not covered, and not compared: when the flash starts. d2d does not call this
step; `watch_transmute_flash` (app code, not run by a test) starts it when a
new staff or will id appears in the Cube, and never on the first look. In
game.exe a flash started while the Cube is shut is drawn when it opens, unless
closing the Cube stopped it; whether a join or load reaches this step was not
traced.

## An item unit's mode, and the equipment check's packet (FUN_004c1910, FUN_004c1bc0)

FUN_004c1910 ignores a mode of 7 or more (signed). Leaving mode 3 or 5 for
neither takes the unit off its room (FUN_00623830). Mode 3 (on the ground)
and 5 (dropping) set the position, link the unit into the room and set the
animation rate; 3 sets unit flag 2 (targetable), 5 clears it and queues the
drop sound (FUN_004c18b0). Mode 4 (cursor) plays sound 0xeb and, like 0, 1, 2
and 6, clears flag 2. Each of those then clears flags 0xc and sets 0x20. With
the last argument set it also adds the new item's stat list and socket
properties, and an inventory to a socketable item that has none. FUN_004c1bc0
runs FUN_004c1350 on the unit its packet names, when there is one.

Checked: `tools/emu/item_client_mode.py` (every old mode into every new one,
out-of-range modes, random flags; 200 packets).

Not covered: the callees. d2d has no client item unit, so nothing is diffed.
One lead, not traced: game.exe leaves an item not targetable while it drops
(mode 5), and d2d gives a flipping item its click box; game.exe's hover code
was not read.

## Items in the world (0x9c actions 0, 2, 3, 4, 0xe; 0x42)

The dispatcher FUN_0045eb10 (read, not run) sends action 0 to FUN_004c25b0, 2
to FUN_004c26f0, 3 to FUN_004c2810, 4 to FUN_004c2ad0, 0xe to FUN_004c4130;
FUN_004c2050 is S->C 0x42.

- **Action 0** builds the item. One in mode 3 with header flag 0x2000 goes to
  mode 5 (it flips and sounds).
- **Action 2** keeps the unit of that id (takes it off the cursor first) or,
  with header flag bit 0 or no unit, builds it, then sets mode 5 at the
  header's spot.
- **Action 3** builds the item as lying there: no mode change, so no flip. A
  unit of that id is removed first, off the body when it is in mode 1; one in
  mode 0 asserts (line 0x3fd).
- **Action 4** moves the unit of that id (header flag bit 0: rebuilds it) or
  builds it, and unless the page byte is 0xff runs FUN_004c2970.
- **0xe** puts the item into the client player's inventory.
- **0x42** frees the cursor item only when the unit it names is the client's
  own player.

Checked: `tools/emu/item_client_ground.py` (1500 random cases each; every
hooked call's arguments, the assert lines included).

Not covered: the callees' work and the dispatcher. d2d reads these packets
into maps (`apps/d2d/netgame.cpp`), so there is no function to call. Read
against that code:

**Difference, not fixed** (a joined game, any player's drop): d2d gives every
ground item it newly hears of the drop animation (`session/net.cpp` sets
`now_ms` on first sight; `world_view.cpp` flips from it), whatever the action,
and plays neither the flip nor the drop sound (only `Loot::land`, the hosted
path, queues them). game.exe flips and sounds for action 2, for action 0 with
flag 0x2000 (and an item sent in mode 5), and shows action 3 lying. So in d2d
items in a room coming into view flip, silently, and real drops are silent.
The change: `NetGame::GroundItem` gets `drops` (action 2, or mode 5, or action
0 in mode 3 with flag 0x2000), set in `netgame.cpp`'s 0x9c case;
`session/net.cpp` starts a non-dropping item past its last frame and cues
`item_flippy` and `flippy_sound` for a dropping one. Both files have open pull
requests within 50 lines (#1342, #1321).

Also read, not traced further: d2d's 0x42 case drops its cursor item without
looking at the unit the packet names.

## Equipped items (FUN_004c23e0, 4c3380, 4c3760, 4c3980, 4c4740)

FUN_004c23e0 walks a unit's inventory and, for each item in a body grid or
usable carried one, takes it out and puts it back (its set lists and stats
with it). The other four are 0x9d actions (dispatcher FUN_0045ec70, read, not
run): 8 (4c3380), 9 with header flag 0x80 (4c3760), 0x17 (4c3980, through
FUN_004c3b00) and 0x11 (4c4740). Where they run the set lists (FUN_00663cc0
(unit, item, 1, 1)) it is on the item FUN_0063ad90 hands back for the one put
on; 4c3980 does not run them. That is what `character.cpp`'s set_lists_worn
comment says. For the client's own player, body slots 4 and 5 clear the words
0x7c78a8 / 0x7c78ac (4c3380, 4c4740).

Checked: `tools/emu/item_client_equip.py` (1500 random cases each; every
hooked call's arguments, the cleared words, the assert lines). A mercenary's
or another player's item takes the same paths with the client's own player
being someone else.

Not covered: the callees' work (the equipment check, the lists, the grids).
d2d keeps each owner's items in a map (`session/item_reconcile.cpp`) with no
unit, inventory or grid, so nothing is diffed.

## The 0x9d action 0x15 handler (FUN_004c4c70)

Only for a player unit (type 0) with an inventory; by the header's location
byte (+8): 0, the client's own only, places the item on its page (page 0xff:
removes and stops, returning 0); 1, anyone's, puts it on body slot +0x11
(set lists on the item put on; categories 4 for slots 0xb / 0xc, else 3; the
own player's cursor cleared unless header flag 8); 2, own only, takes the unit
of that id off the body's side and puts the new item in the grid; 4, own only,
onto the cursor. Anything else does nothing.

Checked: `tools/emu/item_client_body.py` (4500 random cases, 62 call paths).

Not covered: the callees and the dispatcher. d2d keeps only the equipped
items of other players (`worn_item_heard`), so nothing is diffed.

## Our own items' places after each message (FUN_0045eb10, FUN_0045ec70)

The oracles above hook every callee and compare calls. `tools/emu/item_client_places.py`
keeps the state instead: both dispatchers, the handlers and Inventory.cpp's grids, body, belt and
cursor run for real on the game's tables, over runs of the messages a server sends for a player's moves, and every
item's place is read off the inventory after each. `tests/test_item_reconcile.cpp` replays 25 of the runs
through d2d's `own_item_heard`.

| Message | Handler | The item after it |
|---|---|---|
| 0x9d / 5, 8; 0x9c / 0xf | `FUN_004c2c80`, `FUN_004c3380`, `FUN_004c42a0` | the cursor; header flag 0x20: freed |
| 0x9d / 6, 0x14 | `FUN_004c2e90`, `FUN_004c4aa0` | body slot +0x11, off the cursor (header flag 8: the cursor keeps what it had) |
| 0x9d / 7 | `FUN_004c3070` | body slot +0x11; the **other** hand's item goes to the cursor, unsent (table 0x4c3358: slot 4 and 0xb empty hand 5, 5 and 0xc empty hand 4) |
| 0x9d / 9 | `FUN_004c3920` | header flag 0x80 (`FUN_004c3760`): that slot's item to the cursor; 0x40 (`FUN_004c35f0`): the item into the slot |
| 0x9c / 0xd, 0x10 | `FUN_004c40d0`, `FUN_004c45c0` | by the unit's mode before it: a grid's (`FUN_004c3f60`) or the belt's (`FUN_004c44d0`) to the cursor, the cursor's into the grid or the belt |
| 0x9c / 0x12; 0x9d / 0x16 | `FUN_004c20b0`, `FUN_004c2340` | a new item on the cursor; 0x16's has quantity (stat 0x46) 1 |
| 0x9d / 0x17 | `FUN_004c3b00` | the weapon switch: each hand's item again at its new slot |
| 0x9d / 0x13 | `FUN_004c4990` | in a socket of its owner, an item: last in that item's own list |
| 0x9c / 0xa | `FUN_004c3b30` | where it was, its bits read again; the cursor emptied unless the item has flag 8 |

0x9c / 4 into the bags, the cube or the stash empties the cursor whatever it holds (`FUN_004c2970`,
page other than 1); d2d keeps a held item there.

The only sender of 0x9c / 0xa found is a stack put on another (`FUN_0055e7c0`, transient flag 0x100, the one
call of `FUN_00628170` with it). `FUN_0055e590` sets flag 8 when some of the held stack is left and sends 0x42
when none is, so d2d's 0x42 case empties the hand where the client's handler does.

**Fixed:** action 7. C->S 0x1b (`FUN_0054ae30`, `FUN_00563d20`) puts a two-hander on over the other hand;
d2d had both items worn in its copy of the host's items, so once traffic was quiet `reconcile_items` put the
one in the hand back on the body. And flag 0x20 for action 8, which left the item behind.

**Filled sockets.** Both builders (`FUN_0053eae0`, `FUN_0053cef0`) end in `FUN_0053ea50`: unless header flag
0x20 is set, each item in the item's own inventory follows as 0x9d action 0x13, first to last, its owner the item
(type 4) and flag 8 set. The item's own bits carry only how many sockets there are. `socketed_heard` puts them back on
the item (the frozen runs have up to three each). NetGame does not call it yet: it skips a 0x9d whose owner is no
player, so an item picked up, bought or traded for in a joined game has empty sockets, and another player's
gemmed armor its own colour.

**Not ported:** S->C 0x3e, an item's new stat (`FUN_004c1f30`): quantity (0x46), durability (0x48) and an item
skill's charges (0xcc, `FUN_004c1e40`, on the item or one in its sockets, the count kept in 0..max). The host
sends it for each arrow, stack put together and hit on the armor (about 30 calls of `FUN_0053d130`). And 0x7d
(`FUN_004c2270`), a worn item's broken flag 0x100 on or, for 0x200, off. Both `FUN_004c1e40` and `FUN_004c2270` are
checked by `tools/emu/item_charge_broken.py --mutation-check` (8 cases, 8 target mutations). NetGame drops both, so a
joined player's stacks, durability and charges stay as they were when the item was last sent.

**Not ported:** a gambled item's identify. When the header has flag 2, `FUN_004c0f20` / `FUN_004c0ff0` clear it on the item they make and, asked
to by their last argument (0x9c / 4 and 0xe; 0x9d / 6 of our own), send C->S 0x37 with its id (`FUN_00478680`) when it isn't identified.
The host (`FUN_0054bc30`, `FUN_00578640`) then identifies the item last gambled for and sends it again (`FUN_00562590`).
d2d sends no 0x37.

Not covered: another player's items (`worn_item_heard`), stores, trades and items on the ground.
