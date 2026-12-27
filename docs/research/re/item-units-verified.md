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
