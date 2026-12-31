# Act 3 opening (`a3q0`) and Lam Esen's Tome (`a3q1`) verified against game.exe

Verified 2026-12-31 against stock `game.exe` 1.14d (issue #1271).

`tools/emu/quest_lam_esen_steps.py` runs Hratli's greeting (`a3q0`,
record `0xe`, word `0x10`) and Lam Esen's Tome (`a3q1`, record `0xf`,
word `0x11`) on records initialized by `FUN_005b7010` and `FUN_005b7e90`,
using `tools/emu/_quest_world.py` for three players in the game's player
hash and party list. `LamEsen::carried` extends `_quest_world.py` with
`"bbb "` (`0x20626262`).

`tests/game/test_quest_lam_esen_steps.cpp` replays the frozen cases from
`tests/quest_lam_esen_steps_cases.inc` against `d2d::rules::HratliGreeting`,
`d2d::rules::LamEsenQuest`, and `d2d::game::World` with no game data.

Result: 3,006 generated cases (1,010 distinct answers, seed 5), 0 differences;
19/19 byte-level mutants caught.

## Fixes

1. **`LamEsenQuest::join` (`FUN_005b7c10`, `0x5b7c8c..0x5b7c95`):** a joining
   player carrying `"bbb"` is enlisted on `holders_list` (`data + 0x1c`).
2. **`LamEsenQuest::enter` (`0x005b7620`, `0x5b7648` / `0x5b76ca`):** leaving
   Kurast Docks (`75`) unlists the player from `rewarded` (`FUN_00545310`)
   before checking `state == 2`, and returning `true` causes
   `World::act3_enter` to mark every player in the game via `each_in_game`
   (`0x005b73a0`).
3. **`LamEsenQuest::said` (`FUN_005b7740`, `0x5b77cb`):** Alkor's `549`
   (`kInit`) marks every player in the game (`told_all`).
4. **`LamEsenQuest::said` (`FUN_005b7740`, `0x5b78cc..0x5b78e0`):** Alkor's
   `564` (`kSuccess`) enlists the player on `rewarded` unconditionally (not
   only when carrying the tome).
5. **`LamEsenQuest::said` / `World::act3_said` (`FUN_005b7740`,
   `0x5b7907..0x5b795a`):** moving to state `5` triggers `act3_chain()`
   (`chain`), and the `first` hand-in walk runs unconditionally over
   `each_in_game` using each player's own act (`their_act == 2`), not gated
   on `takes_tome || stat_points`.
6. **`LamEsenQuest::talk_closed` (`0x005b76e0`):** tracks `flourish_player`
   (`data + 0x10`) and returns whether unit sound event `0x43` plays on
   Alkor's talk close (suppressed for Druid `5` and Assassin `6`).
7. **`LamEsenQuest::log_state` / `World::act3_log` (`FUN_005b7d70` /
   `0x005b7d40`):** a party member carrying `"bbb"` also shows log `2`.

## Verified functions

| Address | Name (`names.tsv` / entry) | Role |
| --- | --- | --- |
| `0x005b6ed0` | — | `a3q0` said: sets word `0x10` bit `0` and game bit `13` on `465`/`466` |
| `0x005b6f20` | `FUN_005b6f20` | Hratli greeting (`466` for sorceress, `465` otherwise) |
| `0x005b6f90` | — | `a3q0` log callback (returns `0`) |
| `0x005b6fa0` | `a3q0_hratli_greet_check` | Hratli's `!` until word `0x10` bit `0` |
| `0x005b6fd0` | — | `a3q0` join: sets game bit `13` if word `0x10` bit `0` is set |
| `0x005b7010` | `FUN_005b7010` | Record `0xe` setup and handler table |
| `0x005b72b0` | `alkor_alert` | Alkor's `!` |
| `0x005b7340` | `FUN_005b7340` | Log send filter (skips done/closed without 13/14) |
| `0x005b73a0` | — | Per-player bit `2` marking at state `2`/`3` |
| `0x005b7400` | `FUN_005b7400` | NPC talk block selection |
| `0x005b74e0` | `FUN_005b74e0` | First hand-in bits `13`, `0`, `1` in Act 3 |
| `0x005b7580` | — | Grants 5 stat points (stat `4`) for bit `1` |
| `0x005b75d0` | — | Marks remaining players with bit `14` |
| `0x005b7620` | — | Lower Kurast open, Docks unlist, and told marking |
| `0x005b76e0` | — | Alkor thanks flourish (suppressed for Druid/Assassin) |
| `0x005b7740` | `FUN_005b7740` | Alkor `549` (told all) and `564` (credit, reward, chain) |
| `0x005b7970` | `FUN_005b7970` | Tome pickup (`state 4`, `log 2`, enlist holder) |
| `0x005b7a00` | — | Tome drop (`state 3`, `log 1`, unlist holder) |
| `0x005b7a60` | `FUN_005b7a60` | Operate tome stand (drop `"bbb "`, `mode 2`, `log 1`) |
| `0x005b7c10` | `FUN_005b7c10` | Join init, game bit `13`, and holder enlistment |
| `0x005b7cd0` | `FUN_005b7cd0` | Passes control to `a3q5` at state `5` or shut |
| `0x005b7d40` | — | Checks whether a party member carries `"bbb"` |
| `0x005b7d70` | `FUN_005b7d70` | Quest log state (`0`, `1`, `2`, `8`, `9`, `11`, `12`, `13`) |
| `0x005b7e90` | `FUN_005b7e90` | Record `0xf` setup and handler table |

## Not covered

- `World::act3_talk_closed` does not yet call `LamEsenQuest::talk_closed`
  (the test exercises `LamEsenQuest::talk_closed` directly).
- The `elsewhere` branch of `World::act3_log`'s `party_tome` scan is not
  exercised (all three test players share `players` in the `log` case).
- Later-player join (`0x005b7bc0`) and carrier leave (`0x005b7b80`), which
  trigger log resends when the last carrier leaves.
- Network packets, sound playback, and item drop placement on the stand.
- `record + 0x1c` leave handler (`0x005b7610`), covered separately by
  `tests/game/test_quest_leave.cpp`.
