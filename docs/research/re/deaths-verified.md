# Deaths and party XP functions verified against game.exe 1.14d

Checks for issue #1271 covering party XP gathering/sharing (`UNIT/SUnitDmg.cpp`)
and boss death / enchanted hit hooks (`components/game/fight/deaths.cpp`).
All entries in the table below are in address order.

| Address | Function | Oracle | Test | Notes |
|---|---|---|---|---|
| `005405a0` | party level walker | `tools/emu/party_xp.py` | `tests/game/test_party_xp.cpp` | Runs unhooked under `0057e6c0`; leaves room/level/party-list lookups (`00620bb0`, `0061a1b0`, `00554630`, `00540290`, `00552f60`) hooked. |
| `0057e5a0` | party XP gather callback | `tools/emu/party_xp.py` | `tests/game/test_party_xp.cpp` | Runs unhooked including `005541b0`, `0045adf0`, `0045ae20`, `006488c0`, `00648900`. Checks `gone` (`unit + 0xc6 & 1`) and `DT`/`DD` mode liveness, `dx*dx + dy*dy <= 0x1900`, `dead_x == 0` / `mem_x == 0` skip, and `dead == nullptr` unconditional gather. |
| `0057e6c0` | party XP share | `tools/emu/party_xp.py` | `tests/game/test_party_xp.cpp` | Runs unhooked including `005405a0`, `0057e5a0`, and `00682fd0` (`_ftol`). Hooks `00625480`, `0057e480`, `0057e510`. 0 survivors or 0 level sum awards nothing; 1 survivor awards killer full unshared exp; 2..8 share `exp + int32((n-1)*exp*0x59)/256` by `float(total)/float(sum) * level`. |
| `005a25f0` | Fire Enchanted hook 1 | `tools/emu/boss_mod_hooks.py` | `tests/game/test_boss_mod_hooks.cpp` | `flag != 0 && (!unit \|\| mode == DT)` queues event 7 at `frame + 4`. |
| `005a29a0` | Lightning Enchanted bolts | `tools/emu/boss_mod_hooks.py` | `tests/game/test_boss_mod_hooks.cpp` | `flag != 0` and `\|frame - last\| >= 10` (clears bit `0x100` at `mon_data + 0x16` when skipped on cooldown); updates `last` and sets bit `0x100`; spawns 8 missile `0xc3` (`lightunique`) at `max(mlvl/2, 1)` along `0x6e2188`/`0x6e2178` x 2 with callback `0x5c9290` and flags `0x21`. |
| `005a2ba0` | Lightning Enchanted event 4 | `tools/emu/boss_mod_hooks.py` | `tests/game/test_boss_mod_hooks.cpp` | `flag != 0 && (!unit \|\| mode != GH)` calls `005a29a0`. |
| `005a2bd0` | Cold Enchanted death nova | `tools/emu/boss_mod_hooks.py` | `tests/game/test_boss_mod_hooks.cpp` | `flag != 0`; spawns missile `0xc2` (`coldunique`) at `max(mlvl/2, 1)` via `0056d400` with velocity from unhooked `00663270(0x77, 0)`. |
| `005a2c20` | Poisondead death cloud | `tools/emu/boss_mod_hooks.py` | `tests/game/test_boss_mod_hooks.cpp` | No `flag` check; clamps `max(mlvl, 1)` and spawns missile `0x9b` (`corpsepoisoncloud`) via `0056ecb0` with flag 1. |
| `005a2eb0` | Scarab hook 1 | `tools/emu/boss_mod_hooks.py` | `tests/game/test_boss_mod_hooks.cpp` | Standalone frameless function (`0x5a2eb0..0x5a2ed7`, absent from `game-functions.tsv`). `!unit \|\| mode == GH \|\| mode == DT` queues event 7 at `frame + 2` with no `flag` check. |
| `005a2ee0` | Scarab bolts | `tools/emu/boss_mod_hooks.py` | `tests/game/test_boss_mod_hooks.cpp` | Spawns 8 missile `0xe1` (`buglightning`) along `0x6e21a8`/`0x6e2198` x 2 with callback `0x5c9290`, flags `0x21`, and raw `stat(0xc)` level (unclamped, unlike `005a2c20`). |
| `005a37d0` | Lightning Enchanted hook 1 | `tools/emu/boss_mod_hooks.py` | `tests/game/test_boss_mod_hooks.cpp` | `flag != 0 && unit && mode == GH` queues event 7 at `frame + 2`. |
| `005a3800` | Poisondead hook 1 | `tools/emu/boss_mod_hooks.py` | `tests/game/test_boss_mod_hooks.cpp` | Skips when `flag == 0 && arg == 0x12`; else `!unit \|\| mode == DT` queues event 7 at `frame + 4`. |

## Non-gameplay edge notes

- `0057e5a0` skips members when `dead_x == 0` or `mem_x == 0`, and checks `unit + 0xc6 & 1` (`gone`) via `005541b0`. `Fight::killed` checks `dead()` (`pmode == DT || pmode == DD`) and `dx*dx + dy*dy <= 0x1900`; live map coordinates are never 0.
- `0057e6c0` awards nothing when total level sum is `0`, while `d2d::rules::party_shares` returns a vector of `0`s (same resulting XP gain).
- `005a2ee0` passes raw `stat(0xc)` to `0059fa30` without clamping to at least `1`; `Fight::boss_events` passes `mlvl = max(stats.level, 1)`. Normal monster rows always have level >= 1.
- `test_party_xp.cpp` replays all 12 share cases through `d2d::rules::party_shares` and 10 of 14 gather cases through `Fight::killed` (using level-10 heroes on a level-10 monster), skipping the 4 cases that cannot happen in live levels (`dead_x == 0`, `mem_x == 0`, `gone`, `dead == nullptr`).
- `test_boss_mod_hooks.cpp` replays 20 of 32 oracle cases through `Fight::boss_events` (checking delays, spawn counts, and missile levels) plus a Fire Enchanted blast damage check, skipping 12 internal hook-only rows (null unit, `flag == 0` guards, `le_ev4_gh_skip`, and `sc_bolts_lvl0_raw`).

## How to re-check

```sh
uv --directory tools/emu run --offline python party_xp.py
uv --directory tools/emu run --offline python party_xp.py --break
uv --directory tools/emu run --offline python boss_mod_hooks.py
uv --directory tools/emu run --offline python boss_mod_hooks.py --break
ctest --test-dir build -R '^(test_party_xp|test_boss_mod_hooks)$' --output-on-failure
```
