# Server skill starts and dos, 005c9c10..005d89b0

What oracles of these functions showed. The skills themselves are in
[skills.md](skills.md).

## Energy Shield, FUN_005ca6c0

Run whole on one damage record (`tools/emu/energy_shield.py`;
`tests/energy_shield_cases.inc`, `test_energy_shield`).

- The field table at 0x6e30e0 has eight rows, in this order: +0x08
  physical, +0x10 fire, +0x1c lightning, +0x24 cold, +0x20 magic, then
  +0x38 life drain, +0x3c mana drain and +0x40 stamina drain. The last three
  are flagged: they are skipped when a player or a hireling strikes. A
  monster's drains are cut by calc1 percent and paid from mana like a damage
  field, so the striker heals less and Mana Burn takes less.
- A field at or under 0 is left alone.
- After the rows, mana under 1/256 takes the state off (0x5ca8b0), also
  when nothing was absorbed. A calc1 at or under 0 returns before that.

d2d: `rules::energy_shield_blows` and `rules::EnergyShield::spent`, from
`Fight::absorb`.

## Andariel's spray, FUN_005cb580, and the monster curse, FUN_005ce2b0

`tools/emu/mon_skill_dos.py` runs both; `tests/mon_skill_dos_cases.inc`,
`test_mon_skill_dos`. d2d agrees: `rules::andariel_spray_aim` over
`rules::direction64`, and `rules::kMonsterCurses` /
`rules::monster_curse_stats` on the caster's seed (bugs.md 43).

## TransMissile's row, FUN_005cb0c0

`tools/emu/trans_missile.py`, `test_trans_missile`. The do adds the caster's
TransLvl (MonStats +0x4b, FUN_006510c0) to srvmissilea's Missiles row number
(0x5cb125) and makes that row, whatever it is (bugs.md 173). d2d had built
the name from the number in srvmissilea's, so unraveler5 (Baal's second wave)
asked for `unholybolt5`, which isn't there, and fired nothing.

d2d: `missile_row_after` (ai.cpp); the loader takes each caster's row.
The client's own missile for these casts was not traced. FUN_005d2090 (do
132, the imps) does the same sum; its five rows are consecutive, and d2d's
name arithmetic there is unchanged.

The variant dos, FUN_005cdfb0 (do 148) and FUN_005ce0b0 (do 149), add the
monster data byte +0xe and +0xf to the row the same way; the same script runs
them for variants 0..3, and d2d's trailing digit agrees.

## Which corpses Find Potion, Find Item and Grim Ward take

`tools/emu/grim_ward_row.py`, `test_grim_ward_row`. Find Potion and Grim Ward
start on srvstfunc 33 (0x5d80c0): FUN_00645590, a corpse whose MonStats2 row
has corpseSel (FUN_004638a0 bit 7) and soft (FUN_00621f60, bit 12), without
state 118. The dos (FUN_005d81c0, FUN_005d89b0) ask FUN_00645590 again. Find
Item's start (34, 0x5d8760) and do (FUN_005d8780) ask FUN_006455e0: corpseSel
alone. A start that refuses costs nothing.

d2d had taken any corpseSel corpse for Grim Ward (skeletons and wraiths
among them) and any corpse at all for Find Potion and Find Item: fixed in
`Fight::corpse_takes`.

## Blaze's step, FUN_005c9d90, and Fire Wall, FUN_005c9ea0

`tools/emu/skill_fire_dos.py`, `test_skill_fire_dos`. Blaze's do makes its
srvmissilea where the unit stands only when the path entered a new subtile and
the unit's room isn't a town's (FUN_0061ab00, 0x5c9e35). d2d had left fire
along a walk through town: fixed in `Fight::buff_tick` and `merc_blaze`.

Fire Wall's makers start at the point and aim across the line from the caster,
with one srvmissileb on the point: d2d agrees (`Fight::fire`).

## Smite, FUN_005ce9f0, and Sacrifice's start, FUN_005ce790

`tools/emu/skill_paladin_hits.py`, `test_skill_paladin_hits`. A player's Smite
adds to the shield's damage only Holy Shield's: it asks for state 0x65
(0x5ceabc) and reads that state's skill and level. d2d had let each self state
overwrite it, so Battle Orders, cast after Holy Shield or before it, left Smite
with the shield's damage or with the other skill's: fixed in
`Fight::skill_swing`. Sacrifice's to-hit, calc1, SrcDam and knockback agree.

## Self states, Enchant and Chain Lightning: FUN_005c9c10, FUN_005ca030, FUN_005ca1b0

`tools/emu/skill_state_dos.py`, `test_skill_state_dos`. d2d agrees. Do 23's
state lasts auralen frames and keeps the skill and level in stats 0x15e /
0x15f. Enchant's state goes on the target when FUN_00554de0 takes it, else on
the caster, with the caster's length; an aurastat whose calc is 0 sets no stat.
Chain Lightning's missile gets calc1 as its hop count (FUN_0064a710). The
state's event registration (do 23) was hooked, not compared.

## Four monster dos: FUN_005cb3c0, FUN_005cafa0, FUN_005cdc10, FUN_005cd870

`tools/emu/skill_mon_lays.py`, `test_skill_mon_lays`. The egg a maggot lays
(do 87) is placed by the 64-way direction from the maggot to the unit its path
is at (FUN_00553540), where that unit stands when the do runs: the direction in
8 picks the ring-2 step, which at direction 0 is (-2, -2). d2d had taken the
direction to the point the cast kept, and for this cast that is not a point
aimed at the target (the maggot's own spot plus spawnx / spawny): fixed in
`monster_update`. The egg's hatch (do 84), a corpse eaten (do 108) and the
Lightning Spire's nova (do 106) agree. The oracle hooks the target lookup, so
who the target is was read, not run: FUN_00553540 gives the path's unit
(+0x58), dead or not (FUN_00553490 drops only one that is gone, or an item),
and with none the do lays nothing. d2d does the same; a dead target for the
nova was not compared.

## Chilling Armor's bolt: FUN_005cab40

`tools/emu/skill_armor_events.py`, `test_skill_armor_events`. d2d agrees, for
the player and the hireling: an owner that is gone gets nothing, a skill with
no srvmissilea too, and the bolt has the skill's level and flies at the owner.
The ReturnFire and hostility tests were hooked here, not compared.
