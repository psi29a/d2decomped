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
