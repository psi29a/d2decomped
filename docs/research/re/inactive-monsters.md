# SOURCE: monsters left behind — game.exe 1.14d

What happens to the monsters of a room no player is near (UNIT\SUnitInactive.cpp).
The items on the ground are `components/rules/items/ground_expiry.cpp`'s.
A room idle for more than ten sweeps is put away: `FUN_005433f0` hands each
monster to `FUN_005431f0`, which decides whether it's kept and has
`FUN_005421a0` write its record. When the room comes up again `FUN_005424f0`
makes the monsters anew from the records.

## Who is kept

In this order (`FUN_005431f0`; `tools/emu/unload_monster_store.py`):

| Test | Result |
|---|---|
| Levels.txt SaveMonsters (`FUN_00642820`) or unit flag 0x2000000 | neither: not kept. SaveMonsters is 0 on levels 1, 40, 50, 75, 103, 109: the five towns and Harem Level 1 |
| a corpse (mode 12) | one draw of the room's seed: kept 1 time in 3. One still dying (mode 0) doesn't draw |
| dead, with a `udead` state, or alignment 2, or class 0x16b / 0x16c | not kept |
| in a target list below 8 (unit +0xd0) | dead: not kept. Alive: always kept, its alignment back to 0 (hostile) and off the list |
| dead, a unique or a minion (monster data +0x16, 0x18) | not kept |
| unit flag bit 31 (a summon), or 0x200 | not kept as a record; a pet with its owner goes through `FUN_005752b0` |
| MonStats2 `restore` | 0: not kept. 1: what the tests above say. 2: kept, a corpse too |

`restore` is 0 for rows 293, 297, 326, 329, 330, 331, 355, 369, 406 and
419-427, and 2 for 435, 484-491, 497-500 (the catapults), 534, 567-569 and 710
(`tools/emu/inactive_lists.py --tables` prints both lists).

## What it keeps

| | |
|---|---|
| kept | place, class, unit id, experience, max life, life, name seed, the nine unique mods, champion / unique / superunique / minion, its leader and minions, alignment, dead or not |
| kept of its AI | the special AI and its args, and one of its think's three words (AI control +0x14, +0x18, +0x1c) in two families: a sand maggot's third (BaseId 0x44), Baal's first on his throne (0x21f). `FUN_00541fe0` writes the record's word +0x4c, `FUN_00541e20` reads it back |
| unit flags | no drop (0x20000) always. No experience (0x4000000) only while +0x4c is the mark 0xdeaddead: a word kept there, or the part byte of a doom knight (rows 0x137, 0x138; monster data +0xe), takes its place, and the kill gives experience again |
| lost | the other words, its AI commands, last mode and first-sight taunt: the monster made anew has a control of its own, zeroed (`FUN_0058ebc0`). Every state: the `curse` ones are ended first, the rest aren't written, so poison and chill go too. Its mode, path and target |

## Coming back

`FUN_005424f0` puts it at its spot, else within 5 of it, else elsewhere in the
room; standing (mode 1), or a corpse (mode 12). Its life is as it was if it was
away less than 7500 frames, 5 minutes (0x1d4c, `LAB_00542819`), else full.
Not made again:

- a live one in the Chaos Sanctuary (level 108) once its quest is past the
  seals (`FUN_005b5210`), Diablo (row 243) aside;
- one that was in a target list (8 or up) with alignment 1 or 2 (0x5425f7), so
  a friendly fighter left behind.

`tools/emu/left_behind.py --mutation-check` runs the two and the lines of `FUN_005424f0` that take the flags back, against
`rules::back_from_record` (`tests/monsters/test_left_behind_record.cpp`). Command 10's args, kept for a town's folk, Diablo,
Blood Raven and the superunique of row 6, and the map AI of a town's folk aren't in it: d2d has neither for a monster it
puts away.

## The lists

Each act has a list of put-away rooms at game +0xd8 + 4 x act, by x going down.
`tools/emu/inactive_lists.py` runs the four over random games against a model.

| Address | What | d2d |
|---|---|---|
| `FUN_005418c0` | takes the node of a room that's coming back out of the list, handing over its items and its other units | not needed |
| `FUN_00541c50` | drops the first record of a class in an act, with its minion list and map AI | not needed |
| `FUN_00541d20` | finds a room's node by its corner, or makes one, behind those with the same x | not needed |
| `FUN_005429b0` | is a dead one of a class at a spot, in a room up or put away? See [check-dead-monster-at-coords.md](check-dead-monster-at-coords.md) | `catapult_spotter` (`ai/act5.cpp`), for a catapult's spotter |
| `FUN_00543140` | `FUN_00541c50` for a monster, the same on the other units' list for the rest. Quests call it to take away an Ancient, Cain, Anya or Nihlathak while put away | not needed |

d2d keeps every monster of a level in memory (`Fight::monsters`, and
`Fight::kept` for the other levels). As `sweep_idle_rooms` frees a room,
`Fight::put_away` stops its live monsters where they stand, and
`Fight::bring_back` wakes them once the room is up. So there's no list to search: a catapult's spotter looks for its dead
catapult in the same `Fight::monsters` whether the room is up or not, and a
quest takes its monster out of those (`World::rite_put_back` an Ancient), or hides its NPC in a level's `npc_states`
(`act5_hide` Anya, Drehya and Nihlathak, `cain_leaves_tristram` Cain), its room up or not.

## In d2d

`Fight::put_away` and `Fight::bring_back` (`fight/inactive.cpp`,
`tests/game/test_left_behind.cpp`) do this for the live evil monsters: a
returning one stands, its poison, curses and chill gone, with the life it had,
or all of it from 7500 frames on, its think started over
(`rules::back_from_record`). Put away, it doesn't think, heal or get hit.

A room that stayed up is another case: it's there for 132 frames after the last
player leaves, and for as long as an open town portal pins it (drlg.md "The
pin"). Its monsters go on without a player, so a swing under way ends and
strikes no one. d2d doesn't run a level with no player on it;
`Fight::stand_down` ends those swings as a player is back on it
(`tests/game/test_return_no_swing.cpp`).

`tools/emu/quest_panel_build.py --mutation-check` runs `FUN_005424f0` (the mode
and the life it's made with), `tools/emu/unload_monster_store.py
--mutation-check` runs `FUN_005431f0`.

## Where d2d differs

Not ported:

| | game.exe | d2d |
|---|---|---|
| corpses | 1 in 3 of the common ones left; no unique's or minion's | all still there, to raise or explode |
| after the seals | the Sanctuary's put-away monsters aren't there | they die with the rest (`World::diablo_release`) |
| friendly fighters | gone | still there, and never put away |
| `restore` 0 classes | gone | still there |
| a riding imp and its mount | put away like the rest | never put away |
| one whose spot's taken | up to 5 off | on its spot |
| a room up with no player on its level | its monsters walk and heal | they stand still |
| a whirl under way as the player's back | goes on | ends there |
