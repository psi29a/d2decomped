# Deaths and party XP functions verified against game.exe 1.14d

Checks for issue #1271 covering party XP gathering/sharing (`UNIT/SUnitDmg.cpp`).
All entries in the table below are in address order.

| Address | Function | Oracle | Test | Notes |
|---|---|---|---|---|
| `005405a0` | party level walker | `tools/emu/party_xp.py` | `tests/game/test_party_xp.cpp` | Runs unhooked under `0057e6c0`; leaves room/level/party-list lookups (`00620bb0`, `0061a1b0`, `00554630`, `00540290`, `00552f60`) hooked. |
| `0057e5a0` | party XP gather callback | `tools/emu/party_xp.py` | `tests/game/test_party_xp.cpp` | Runs unhooked including `005541b0`, `0045adf0`, `0045ae20`, `006488c0`, `00648900`. Checks `gone` (`unit + 0xc6 & 1`) and `DT`/`DD` mode liveness, `dx*dx + dy*dy <= 0x1900`, `dead_x == 0` / `mem_x == 0` skip, and `dead == nullptr` unconditional gather. |
| `0057e6c0` | party XP share | `tools/emu/party_xp.py` | `tests/game/test_party_xp.cpp` | Runs unhooked including `005405a0`, `0057e5a0`, and `00682fd0` (`_ftol`). Hooks `00625480`, `0057e480`, `0057e510`. 0 survivors or 0 level sum awards nothing; 1 survivor awards killer full unshared exp; 2..8 share `exp + int32((n-1)*exp*0x59)/256` by `float(total)/float(sum) * level`. |

## Non-gameplay edge notes

- `0057e5a0` skips members when `dead_x == 0` or `mem_x == 0`, and checks `unit + 0xc6 & 1` (`gone`) via `005541b0`. `Fight::killed` checks `dead()` (`pmode == DT || pmode == DD`) and `dx*dx + dy*dy <= 0x1900`; live map coordinates are never 0.
- `0057e6c0` awards nothing when total level sum is `0`, while `d2d::rules::party_shares` returns a vector of `0`s (same resulting XP gain).
- `test_party_xp.cpp` replays all 12 share cases through `d2d::rules::party_shares` and 10 of 14 gather cases through `Fight::killed` (using level-10 heroes on a level-10 monster), skipping the 4 cases that cannot happen in live levels (`dead_x == 0`, `mem_x == 0`, `gone`, `dead == nullptr`).

## How to re-check

```sh
uv --directory tools/emu run --offline python party_xp.py
uv --directory tools/emu run --offline python party_xp.py --break
ctest --test-dir build -R '^test_party_xp$' --output-on-failure
```
