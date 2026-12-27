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

## The page: 0x18 and 0x19 (FUN_0054abb0, FUN_00560420)

Pages (item data +0x45): 0 inventory, 2 trade, 3 Cube, 4 stash.

FUN_0054abb0 (C->S 0x18, 17 bytes, the cursor's item into a grid), after the
cursor check: page 4 only when the player's room is a town's (FUN_00620bb0,
FUN_0061ab00; else 3), page 2 only while trading (else 3), page 3 and 0 with no
further check, any other page 2. It then sets the page and FUN_00560200 puts
the item. It doesn't ask whether the stash or the Cube is open.

FUN_00560420, which FUN_0054acd0 (0x19) ends in: a player who isn't busy
(FUN_00535060: no interaction, empty cursor, no movie) takes from page 0 only
(else 3). The other places it is taken from were not traced.

Checked: `tools/emu/item_page_gates.py` (84 cases; the room, its town test,
the trade check, the put and, to stop FUN_00560420 past its checks,
FUN_0063ad90 hooked). Not covered: whether opening the Cube sets the
interaction (it must, for its items to come out; not traced), what
FUN_00560200 checks.

**d2d differs, not fixed here** (`components/game/world/commands.cpp` is in
open pull requests). Both were tried on World::apply:

- `cmd::ToGrid` puts into the stash from anywhere. game.exe asks for a town:
  refuse `to_grid->panel == item_panel::kStash && !in_town(level_of(*actor))`.
- `cmd::ToCursor` takes a stash item with no window open. game.exe asks for a
  busy player: refuse a `found` that is stored with `panel == kStash` while
  `!actor->storage_open`. (The Cube's items can't take the same test until
  d2d keeps the Cube's interaction: world/busy.cpp's note.)

An honest client asks for neither; a joined one that isn't can use the stash
from the field.

## The merc's items (FUN_0054d230, FUN_0062eaf0)

FUN_0054d230 (C->S 0x61 with an item in hand), an expansion game (else 3):
identified (0x10) and not broken (0x100), else nothing; a healing, antidote or
thawing potion is drunk; else it must be body armour or a helm, or by the
merc's MonStats row 271 a bow, 338 a spear or polearm, 359 a shield or
one-handed sword, 560 a one-handed axe, 561 a sword, both barbarians a primal
helm; then FUN_0062eaf0 (strength, dexterity, required level, class) and the
equip FUN_0054ced0. A refusal plays voice 0x55, a failed equip 0x56, a good one
0x57.

FUN_0062eaf0 refuses an item whose type has a Class unless the wearer is that
player, or a barbarian's item (class 4) on monster 560 / 561. So no merc takes
a druid's pelt, an amazon's bow or spear or a paladin's shield, and only the
barbarians a barbarian's helm. d2d's rules::merc_slot had no class test, so any
merc took them; fixed (`tests/game/test_merc_wear_class.cpp`; the hired merc is
the player's own, so the lead, a partner and a joined player go through the
same call).

Checked: `tools/emu/merc_wear.py` runs both functions on armor, weapons and
potions for every merc row; `rules::merc_slot` agrees on 20000 cases. Not
covered: items with affixes (the required level FUN_0062b5b0 answers the base's
levelreq here, and "requirements -x%" is 0), the equip FUN_0054ced0 and which
slot it picks.

**d2d differs, not fixed here:** `rules::merc_slot` compares the merc's level
with the base's levelreq only; FUN_0062eaf0 takes the item's own required
level (FUN_0062b5b0: affixes, sockets, uniques). The server's call is in
`components/game/world/commands.cpp` (held by open pull requests): pass
`required_level(*game_data, *actor->held, cls)` into a new argument of
merc_slot, and the same from the two panels that tint and filter.

## The merc's packet (FUN_0054d430, FUN_0054d130)

C->S 0x61 [u16 slot], in order: length 3 and an expansion game (3); busy and in
a player trade (3); then nothing happens (0) while the player has a current
skill (FUN_00620250) or is dead, with no hired merc (FUN_00574ec0, pet type 7)
or a dead one, or with the merc's room not near the player's (FUN_0065a590);
with an item in hand, unless it is a quest item (FUN_00628cd0), FUN_0054d230
(the slot sent is not read); else slot 0 does nothing and FUN_0054d130 takes a
slot's item: 1..10 (else 3), an item in mode 1 in the merc's inventory (else 2).

Checked: `tools/emu/merc_item_packet.py` (506 cases; the skill, dead, merc,
near-room and quest tests, the slot lookup and FUN_0054d230 hooked,
FUN_0054d130 stopped at its first change). Not covered: what each hooked test
answers, the removal itself.

**d2d differs, not fixed here** (`components/game/world/commands.cpp` is in
open pull requests): `cmd::MercItem` has the dead, expansion and slot tests but
no near-room one (0x65a590, world's room test in gamedata.cpp) and none for a
player mid-skill; and with an item in hand a slot other than 0 is dropped,
which game.exe ignores (no sender does that).
