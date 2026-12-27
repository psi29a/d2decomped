# Server skill functions, checked

Server start (srvstfunc, table `0x732140`) and do (srvdofunc, table
`0x7322b0`) functions that were marked ported with no oracle running them.
Each oracle is in `tools/emu/` with a `--mutation-check`.

## Differences found and ported

| Function | What game.exe does | d2d |
|---|---|---|
| `FUN_005cddd0` (MonFrenzy's and BloodLordFrenzy's strike, from do 109 `FUN_005cdf10`) | Rolls `FUN_0057ec10` with the skill's to-hit (`FUN_006449f0`: ToHit + LevToHit a level) as bonus points; on a hit ORs in ResultFlags, HitFlags, HitClass, sets the record's +0xc to calc2 and adds the element; applies with source damage 0x80. `tools/emu/monfrenzy_strike.py` | `monster_update` now adds the bonus to the A2 rating (`test_monfrenzy_tohit`). Both rows have ToHit 10, LevToHit 10. calc2 is empty on both, so it isn't ported |
