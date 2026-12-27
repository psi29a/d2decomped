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
