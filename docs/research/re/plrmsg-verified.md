# PLAYER\PlrMsg.cpp: the item packets checked against game.exe

Handlers d2d had ported with no oracle (issue #1271), run in tools/emu on
game.exe 1.14d and diffed with d2d's port (`World::apply`). Each section names
its oracle and what the check does not cover. The packets' layouts are in
network.md.

## The gates

| Function | Passes (answers 0) |
|---|---|
| FUN_005490e0 | the unit is an item in mode 4 and is the cursor's item |
| FUN_00549150 | an item in mode 0 (stored), in this inventory |
| FUN_005491b0 | mode 0 or 1 (worn), in this inventory |
| FUN_00549220 | in this inventory (any mode), or the cursor's item |
| FUN_005492f0 | mode 2 (belt), in this inventory |
| FUN_00549350 | modes 0, 1, 2, 4 as FUN_00549220; mode 3 (ground): the acts match (FUN_00548a80) and FUN_00548ef0 has it within 10; any other mode fails |

A unit that isn't found fails every gate. No gate reads the item's page, so a
stash or Cube item passes FUN_00549150 as a bag item does.

## The handlers

In each, a wrong length answers 3 before anything else. "Action" is the
ItemMode.cpp function called last; it answering failure with its flag set
makes the handler answer 3.

| C->S | Handler | Checks, in order (answer when it fails) | Action |
|---|---|---|---|
| 17 drop | FUN_0054ab40 | cursor item (1); while FUN_00535060 (busy, always so with an item in hand): no player trade, FUN_005678a0(0) (3) | FUN_00563c00 |
| 19 take | FUN_0054acd0 | stored (1); empty cursor (2, and FUN_00549a60's message); not page 1 (3); FUN_00535610 (0) | FUN_00560420 |
| 1a wear | FUN_0054ad90 | cursor item (1); slot 1..10 (2) | FUN_005606b0 |
| 1c take off | FUN_0054aec0 | slot 1..10 (2); FUN_00535610 of the slot's item (0); slot 8: FUN_00567840 (0). The cursor isn't looked at here | FUN_00560cd0 |
| 1d swap worn | FUN_0054af50 | cursor item (1); slot 1..10 (2); the slot has an item (1); slot 8: FUN_00567840 (0); FUN_00535610 (0) | FUN_00560f00 |
| 1e swap hand | FUN_0054b030 | cursor item (1); slot 1..10 (2); slot 4 or 5 (3); the slot has an item (1); FUN_00535610 (0) | FUN_00561220 |
| 1f swap grid | FUN_0054b0f0 | cursor item (1); target stored (1); target's page not 1 or 2 (3); FUN_00535610 (0) | FUN_00561b00 |
| 21 stack | FUN_0054b300 | both ids pass FUN_00549220 (1); two ids (3) | FUN_0055e7c0 |
| 24 from belt | FUN_0054b450 | belt item (1); FUN_00535610(0) (0); empty cursor (2) | FUN_00562250 |
| 25 swap belt | FUN_0054b4e0 | cursor item (1); belt item (1) | FUN_0055eb30 |
| 27 identify | FUN_0054b280 | both ids pass FUN_00549220 (1) | FUN_00561ed0 |
| 28 socket | FUN_0054b650 | cursor item (1); target stored or worn (1); no interaction with a player, a trade (0) | FUN_00562660 |
| 29 to tome | FUN_0054b710 | the scroll passes FUN_00549350 (its value); the book stored (1) | FUN_0055ef20 |

Checked: `tools/emu/item_packet_gates.py` runs the gates and the thirteen
handlers over every item mode, owner and cursor (15900 cases; the unit
lookup, the body slot's item, the actions, FUN_00535610, FUN_00567840,
FUN_005678a0 and the reach calls hooked, their arguments checked).
`tests/game/test_item_packet_gates.cpp` asks d2d's World for the refusals it
shares. Not covered: what each action checks after the handler, FUN_00535610,
and the dispatcher's own gate (network.md, `player_may_act.py`; d2d drops a
dead player's commands in World::tick).

d2d took a weapon-switch slot's item (d2d's slots 11 / 12) on
`cmd::ToCursor`, which no packet can do; fixed in rules::pick_up
(`tests/game/test_take_switch_slot.cpp`: the lead, a co-op partner and a
joined player).

d2d's commands carry less than the packets (ToBody no item id, ToCursor one
command for 0x19, 0x1c and 0x24), so several gates hold by construction.
