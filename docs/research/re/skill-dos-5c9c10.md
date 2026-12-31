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
