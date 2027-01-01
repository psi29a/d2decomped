# Server skill functions, checked

Server start (srvstfunc, table `0x732140`) and do (srvdofunc, table
`0x7322b0`) functions that were marked ported with no oracle running them.
Each oracle is in `tools/emu/` with a `--mutation-check`.

## Differences found and ported

| Function | What game.exe does | d2d |
|---|---|---|
| `FUN_005c9030` (srvst 12: Telekinesis, Dragon Flight) | Needs a target unit. Fails when the squared distance between the two subtiles (`FUN_006492a0`) is over `aurarangecalc` (+0x64) squared. A unit of type 2 or more then passes; a player or monster must be hostile (`FUN_00554200`) with neither room in town. `tools/emu/telekinesis_start.py` | `Fight::cast_missile` refuses a start 12 skill (`ServerStartFunction::kUnitInReach`: Telekinesis, Dragon Flight) at a monster past `aurarange` before its cost, and drops the target (`test_telekinesis_range`, `test_dragon_flight_reach`; `tools/emu/dragon_flight_reach.py` runs it on Dragon Flight's row, 27 at level 1). Telekinesis's row has 25 |
| `FUN_005cddd0` (MonFrenzy's and BloodLordFrenzy's strike, from do 109 `FUN_005cdf10`) | Rolls `FUN_0057ec10` with the skill's to-hit (`FUN_006449f0`: ToHit + LevToHit a level) as bonus points; on a hit ORs in ResultFlags, HitFlags, HitClass, sets the record's +0xc to calc2 and adds the element; applies with source damage 0x80. `tools/emu/monfrenzy_strike.py` | `monster_update` now adds the bonus to the A2 rating (`test_monfrenzy_tohit`). Both rows have ToHit 10, LevToHit 10. calc2 is empty on both, so it isn't ported |

## Difference found, not ported

`FUN_005ca260` (do 151, Chain Lightning's ItemEffect: the cast an item's
"on attack" or "on striking" makes). It calls `FUN_0056ecb0` with (dx, dy) =
target - caster, which offsets the missile's **start**: the request has flags
0x21, and both its start and its target are the target's subtile
(`tools/emu/chain_lightning_proc.py`). By `FUN_0059fa30`'s rule
(missiles.md) the target then moves to start + (1, 1). So the bolt is born on
the target and heads diagonally; it doesn't fly over from the caster. What it
hits from there is not traced.

d2d (`Fight::item_cast`, `components/game/fight/item_casts.cpp`) sends it
from the caster. Not ported. The change, not yet tried: before
`if (missile_skill(*skill))`, for `effect == 151` with a target, set
`caster.x = to_x`, `caster.y = to_y`, `caster.to_x = to_x + 0.2f` and
`caster.to_y = to_y + 0.2f` (one subtile on each axis), with a test.
`tools/emu/deaths_item_hooks.py` checks the same function's gates with
`FUN_0056ecb0` hooked.

## Still missing around these

- Telekinesis's do on a monster matches (`tools/emu/telekinesis_do.py`): a
  corpse cast at still takes the knockback and damage rolls, as the do asks
  only that it's hostile.
- Telekinesis's do (`FUN_005c98f0`, skill-functions.md) also operates an
  object and picks up or uses an item, and hits a hostile player. d2d's does
  monsters only, so a cast at anything else is left as it was.
- Dragon Flight's start at no unit, or at a player: start 12 fails with no
  target and takes a hostile player in range; d2d's cast_missile tests a
  named monster only, as for Telekinesis.

## Read side by side only

No oracle ran these against d2d; no difference was seen.

- `FUN_005cafa0` (do 84, the maggot egg's hatch), `FUN_005d2490` (do 135,
  MinionSpawner), `FUN_005d25b0` (do 136, DeathMaul's range by distance),
  `FUN_005d1cd0` and `FUN_005d1c30` (do 130, Vine Attack; the callback
  `FUN_005c9290` not compared).
- `FUN_005cdfb0` (do 148) and `FUN_005ce0b0` (do 149): the missile is
  srvmissilea's row plus the monster data byte +0xe and +0xf. d2d swaps the
  name's trailing digit; undeadmissile1..4 and necromage1..4 are consecutive
  rows.
- `FUN_005d2090` (do 132): srvmissilea's row plus the value `FUN_006510c0` fills in
  for the unit's class (asm `0x5d20e9`..`0x5d210b`).
- `FUN_005cb730` (srvst 47, Jump): no MonStats row's Skill1..8 names Jump.
