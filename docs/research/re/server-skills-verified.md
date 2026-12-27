# Server skill functions, checked

Server start (srvstfunc, table `0x732140`) and do (srvdofunc, table
`0x7322b0`) functions that were marked ported with no oracle running them.
Each oracle is in `tools/emu/` with a `--mutation-check`.

## Differences found and ported

| Function | What game.exe does | d2d |
|---|---|---|
| `FUN_005c9030` (srvst 12: Telekinesis, Dragon Flight) | Needs a target unit. Fails when the squared distance between the two subtiles (`FUN_006492a0`) is over `aurarangecalc` (+0x64) squared. A unit of type 2 or more then passes; a player or monster must be hostile (`FUN_00554200`) with neither room in town. `tools/emu/telekinesis_start.py` | `Fight::cast_missile` now refuses Telekinesis at a monster past `aurarange` before its cost, and drops the target (`test_telekinesis_range`). Telekinesis's row has 25 |
| `FUN_005cddd0` (MonFrenzy's and BloodLordFrenzy's strike, from do 109 `FUN_005cdf10`) | Rolls `FUN_0057ec10` with the skill's to-hit (`FUN_006449f0`: ToHit + LevToHit a level) as bonus points; on a hit ORs in ResultFlags, HitFlags, HitClass, sets the record's +0xc to calc2 and adds the element; applies with source damage 0x80. `tools/emu/monfrenzy_strike.py` | `monster_update` now adds the bonus to the A2 rating (`test_monfrenzy_tohit`). Both rows have ToHit 10, LevToHit 10. calc2 is empty on both, so it isn't ported |

## Still missing around these

- Telekinesis's do (`FUN_005c98f0`, skill-functions.md) also operates an
  object and picks up or uses an item, and hits a hostile player. d2d's does
  monsters only, so a cast at anything else is left as it was.
- Dragon Flight shares start 12. d2d tests its range in the do, on the exact
  spots rather than the subtiles.
