# OBJECTS\ObjMode.cpp: ported functions checked against game.exe

Functions d2d had ported with no oracle (issue #1271), run in tools/emu on
game.exe 1.14d and diffed with d2d's port. Each section names its oracle and
what the check does not cover. The behaviour itself is in objects.md.

## Trap 8 and the fires (FUN_005822f0, FUN_00582250, FUN_00582380)

FUN_005822f0 (game, chest) steps the object seed once, before it looks for the
family: the count is that step's low bit plus one. FUN_005474c0 picks the
family by the room's level: the first region monster in the act's chance
family (act 2: 96..100, else 5..9) or one of 0, 170, 274, 379, 383, 387
(four ids each), else 234; it is kept in the level's region record (+0x1c).
FUN_00582280 makes each monster, trying radius -1, 1, 3 until one places.
FUN_00582250 (the veto before the chest arms its event) answers 0 only for
family 234 in act 1.

FUN_00582380 (trap 5 / 7) makes object 162 at the chest in mode 2, then object
160 one subtile east, also mode 2, only while that x lies in the chest's room.

Checked: `tools/emu/chest_trap_dispatch.py` (room, level, seed, spawn,
position and object calls hooked, their arguments checked) and
`rules::trap_undead` with `rules::level_act`
(`tests/test_chest_trap_undead.cpp`): 20000 cases agree on family, veto, count
and seed. World's two callers passed act 0 on every level, so act 2's
mummies were never chosen and a region with none of the other families vetoed
the trap; fixed (`tests/game/test_chest_trap_act.cpp`). Not covered: the placement itself (FUN_005b2490), the object's
making (FUN_00555230), trap 8's monster seeds, a chest with no room.

d2d made the small fire even past the room's east edge; fixed
(`tests/game/test_chest_trap_act.cpp`).

## The gem shrine (FUN_00582c40, FUN_00582ac0)

FUN_00582c40 walks the inventory's gems (FUN_0063cd80, ItemTypes row 0x14). The
first whose record's BetterGem (+0xbc) isn't `non` is raised: FUN_00582ac0
makes that code at the free spot by the player (mode 3, on the ground, quality
2), then destroys the old gem. With no spot the gem stays and the next is
tried. With none raised, a chipped gem, one step of the player's seed % 6.

Checked: `tools/emu/gem_shrine_drop.py` (walk, record, spot, item and removal
calls hooked, their arguments checked) and `rules::gem_shrine`
(`tests/test_gem_shrine.cpp`): 20000 cases agree on the code made, the gem
taken and the seed, drop-spot searches failing among them. d2d had changed the
gem in place in the inventory, and with no spot gave up where game.exe tries
the next gem and at last a chipped one; fixed
(`tests/game/test_shrine_seeds.cpp`, `tests/test_gem_shrine.cpp`). Not covered:
the gem walk's order against the save's item order, the item's own seeds.

## A well on the pets (FUN_005856a0)

The well's callback on each pet and the merc (FUN_00574de0): life below the
maximum (stat 6 in 256ths, so a missing fraction counts) is set to it and
sets the drink's flag; states 2 (poison) and 1
(freeze) are removed, and the curses (FUN_00578c20), none of which sets the
flag. The healer's FUN_00578ca0 does the same and counts each.

Checked: `tools/emu/well_pet_cure.py` (life, state and curse calls hooked,
their arguments checked). d2d filled a pet's life and left its poison, freeze
and curse; fixed (`tests/game/test_cure_pets.cpp`). Not covered: which units
FUN_00574de0 walks, the state list removal itself.

## Six one-shot objects (OperateFns 30, 33, 18, 34, 19, 20)

Each acts only with no object or mode 0 (the portal's other branch: mode not 0).

- Trap object (FUN_00581cd0): FUN_005dfa00 kind 0 then 1 on the player, mode 1,
  event 1 at frame + FrameCnt1 + 1.
- Wirt's body (FUN_00583e70): object +0xb8 = 'leg ', FUN_00559a30; only if it
  answers, mode 1, event 1, event 7 at frame + 10. Returns 1.
- Secret door (FUN_00583ff0): mode 1, unit flag 2 cleared, event 1, footprint
  (FUN_00623830).
- Sanctuary portal (FUN_005846b0): mode 1 and event 1. Not in mode 0: from
  level 74 to 54 (FUN_0053aec0, spot 0), from 54 to 74 (spot 0xb), then
  FUN_0059baf0 with the level left; any other level, nothing.
- Armor stand and weapon rack (FUN_00584160, FUN_005841d0): FUN_005594c0 /
  FUN_00559630 at the object's spot (quality argument -1), then mode 2 at
  once, no event, unit flag 2 cleared. Return 1.

Checked: `tools/emu/object_one_shots.py` (every call out hooked, its arguments
compared in order) and d2d's `object_op_ticks` on the four event delays
(`tests/game/test_object_one_shot_delay.cpp`). The rest of d2d's port
(`World::operate`, `operate_door`) was read against the calls, not run by the
oracle. Not covered: the blasts, the drops and the warps themselves.

Wirt's body, further: FUN_00559a30 returns FUN_00558d90's item, or 0 when
FUN_00555da0 finds no floor, so the body then keeps mode 0 and can be operated
again. Checked: `tools/emu/wirt_leg.py` (FUN_00559a30 run for real; floor and
item calls hooked). d2d used the body up; fixed
(`tests/game/test_wirt_no_floor.cpp`).

## Teleport pads (FUN_00581bf0, FUN_00581b50)

FUN_00581bf0 looks for another object of the pad's class in the pad's room's
unit list, then in its near rooms in FUN_00619790's order (its own skipped),
and takes the first. FUN_00581b50 (EAX that room, ECX the pad found, ESI the
player) searches FUN_0064e7b0 from that pad's subtile for a 3 x 3 with no bit
of 0x1c09 (rings to 49, least |dx| + |dy|). None: nothing happens. Else
FUN_00554ea0 moves the player there, searching once more at the player's size
from that spot.

The player's move (FUN_00554ea0) stores the spot as the arrival (player data
+0x148 / +0x14c), writes it to the footstep ring (+0xa8, cursor +0xa0, 20
slots) and moves the pets (FUN_005754b0). d2d did none of the three for the
player operating the pad; fixed. The arrival writes and the pets' call are
checked by the oracle's arrivals (the second search hooked).

Checked: `tools/emu/teleport_pads.py` (room, footprint and move calls hooked,
their arguments checked; the search runs for real) and d2d's operate on 45 of
its blocked sets (`tests/game/test_teleport_pads.cpp`: a synthetic level,
and the Sanctuary's pads with the game data). d2d used
`Level::nearest_free` (a point, other scan order, never refusing); fixed. Not
covered: FUN_0064d9b0's footprint itself, the order among several pads of a
class in one room (d2d takes the level list's first, game.exe the room list's).

## Recharging shrines (FUN_005828e0, LAB_00582860, LAB_005828a0)

Codes 1, 2 and 3 set life and mana, life, or mana to the maximum: stat 6 or 8
is given the difference to it (FUN_006272b0), so an over-maximum one comes
down. Checked: `tools/emu/shrine_recharge.py` (stat calls hooked, their
arguments checked) and `rules::shrine_recharge`
(`tests/test_shrine_recharge.cpp`): 300 cases agree.

## Portal shrine (FUN_00582a30)

From the player's subtile FUN_0064e7b0 finds a free 3 x 3 (mask 0x1c09) in the
player's room; FUN_0056d130 then makes the portal (object 0x3b) to the act's
town 5 subtiles on each axis of it. None free: no portal.

Checked: `tools/emu/shrine_portal.py` (every call hooked, their arguments
checked). World::operate's port (`free_spot_near`, size 3, mask 0x1c09, then
`open_portal_at` at +5, +5) was read against it, not run by the oracle. Not
covered: the search and the portal themselves.

## The warping shrine's filter (FUN_00582750)

Passes a unit other than the player that is a monster, not the player's friend
(FUN_00650d70), of alignment 0 (FUN_006259b0), alive and in mode NU or WL,
with MonStats2 mWL and a Height, neither boss nor primeevil (MonStats +0xc &
0xc0), and with none of the monster data's +0x16 & 0x1f (superunique 2,
champion 4, unique 8, minion 0x10, and 1).

Checked: `tools/emu/shrine_warp_filter.py` (only the alignment getter hooked).
World::operate's lambda was read against it, not run: it tests rules::Boss
none, which has no counterpart of bit 1 (what sets it: not traced). Not
covered: the search over the rooms (FUN_0065a800) and the change itself
(FUN_005a4940).

## A waypoint touched (FUN_00584e30)

It sets the level's waypoint bit (FUN_00660ec0, the difficulty's record) if the
level has an index, on every touch. Mode 0: mode 1 and event 1 at frame +
FrameCnt1 + 1. Mode 1 or 2: unless the player is busy (FUN_00535060), the menu
(packet 0x63) and the player busy with the waypoint (FUN_00554120).

Checked: `tools/emu/waypoint_operate.py` (every call hooked, their arguments
checked). World::tick's port runs the cases of a player not busy
(`tests/game/test_object_oracles.cpp`): it sets the bit, lights an unlit one
and opens the menu otherwise. The busy cases are left out, as d2d opens it for
a busy player too (an item in the hand, a talk, the stash). Not fixed here: tick.cpp
and busy.cpp are in an open pull request. Not covered: the packet's client
side.

## Waypoint travel (FUN_00584f60)

It acts only for an object whose OperateFn's table entry is FUN_00584e30. The
interaction ends first. Then, unless the destination is the object's level or 0,
and with the destination's waypoint bit set, FUN_0053aec0 moves the player,
spot kind 0xd for a town or levels 46, 74 and 133..136, else 0.

Checked: `tools/emu/waypoint_travel.py` (every call hooked, their arguments
checked; the operate table is game.exe's). d2d's cmd::Waypoint moves the player
on the same cases (`tests/game/test_object_oracles.cpp`). Not covered: the
interaction's end, FUN_0053aec0's spot kinds against d2d's
preset-tile arrival, and what follows a move (packet, effect, sound).

## A unit operating an object (FUN_00584540)

No such object: 0. A monster on a row without MonsterOK (+0x16d), or any unit
out of reach (FUN_00623660): 1, nothing done. Else (no unit too) FUN_00584420
with a result word of 1, which is returned.

Checked: `tools/emu/unit_operate_gate.py` (every call hooked, their arguments
checked). World::monster_door opens a door on the monster's cases
(`tests/game/test_object_oracles.cpp`: MonsterOK, then rules::object_reach).
The player's, no unit's and the returned word have no d2d function to call: a
player's reach is tested inside World::tick's interaction, and nothing returns
the word. Not covered: the reach itself and the dispatch
(objects_mode_operate.py covers FUN_00584420).

## A coded extra drop (FUN_00585970)

The code's class (unknown: nothing), a floor spot by the object
(FUN_00555da0; none: nothing), then an item of that class on the ground (mode
3) with the asked quality, at FUN_00558200's level: for an object its room's
area level, at least 1.

Checked: `tools/emu/quest_extra_drop.py` (FUN_00558200 run for real; lookup,
spot, floor, area level and item calls hooked, their arguments checked). d2d's
`loot.put`, as its extras call it (no quality asked), agrees on whether an item
is made and on its level (`tests/game/test_object_oracles.cpp`). Not compared:
an asked quality (a made-up base has no affixes to keep it, and d2d's extras
ask none) and the request's mode and spot. Not covered: the item's making.

## The Countess's chest (FUN_00585e00)

In mode 0 only: three chest rounds asking magic (FUN_00585b90, quality 4), two
healing then two mana potions as coded drops (FUN_00559a30, quality 2) of grade
act + 1, two grades up past normal (at most 4: FUN_00558450, FUN_005584c0),
then mode 1 with event 1 at frame + FrameCnt1 + 1 when objects.txt +0x140 is
set, else mode 2, and unit flag 2 cleared.

Checked: `tools/emu/countess_chest.py` (round, drop, level, mode and event
calls hooked, their arguments checked; the potion tables are game.exe's).
World::tower_treasure drops the same potions in act 1, once
(`tests/game/test_object_oracles.cpp`). Its rounds were read, not run (a
made-up game has no treasure classes), and agree; it asks no quality for the
potions and sets no mode itself, so those aren't compared, nor are other acts
(d2d's is the Countess's chest alone). Not changed:
world/quests is in an open pull request. Not covered: the rounds and drops.
