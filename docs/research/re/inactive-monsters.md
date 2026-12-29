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
| kept | place, class, unit id, experience, max life, life, name seed, the nine unique mods, champion / unique / superunique / minion, its leader and minions, the special AI and its args, alignment, dead or not |
| lost | every state: the `curse` ones are ended first, the rest aren't written, so poison and chill go too. Its mode, path and target |

## Coming back

`FUN_005424f0` puts it at its spot, else within 5 of it, else elsewhere in the
room; standing (mode 1), or a corpse (mode 12). Its life is as it was if it was
away less than 7500 frames, 5 minutes (0x1d4c, `LAB_00542819`), else full.
Not made again:

- a live one in the Chaos Sanctuary (level 108) once its quest is past the
  seals (`FUN_005b5210`), Diablo (row 243) aside;
- one that was in a target list (8 or up) with alignment 1 or 2 (0x5425f7), so
  a friendly fighter left behind.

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
`Fight::kept` for the other levels); `sweep_idle_rooms` only lets go of a room's
tiles. So there's no list to search: a catapult's spotter looks for its dead
catapult in the same `Fight::monsters` whether the room is up or not, and a
quest takes its monster out of those.

## Where d2d differs

Not ported, all of it, since d2d's monsters are never put away:

| | game.exe | d2d |
|---|---|---|
| a wounded one, 5 minutes or more later | full life | still wounded, but for its regen |
| the same, sooner | the life it had | regen goes on while you're on its level |
| poison, curses, chill | gone | poison goes on hurting, and can kill it, while you're on its level |
| corpses | 1 in 3 of the common ones left; no unique's or minion's | all still there, to raise or explode |
| after the seals | the Sanctuary's put-away monsters aren't there | they die with the rest (`World::diablo_release`) |
| friendly fighters | gone | still there |
| `restore` 0 classes | gone | still there |
| a returning one | stands, up to 5 off if its spot's taken | in the mode and place it was |
