# Act 5 opening (`a5q0`) and Siege on Harrogath (`a5q1`) verified against game.exe

Verified 2026-12-31 against stock `game.exe` 1.14d (issue #1271).

`tools/emu/quest_siege_steps.py` runs Act 5's town introductions (`a5q0`,
record `0x26`, word `0x2a`) and Siege on Harrogath (`a5q1`, record `0x1f`,
word `0x23`) on records initialized by `0x0058ea50` and `FUN_005876e0`,
using `tools/emu/_quest_world.py` for three players in the game's player
hash and party list. Intro bit storage is wired so `FUN_005723c0` and
`FUN_00572360` run unhooked.

`tests/game/test_quest_siege_steps.cpp` replays the frozen cases from
`tests/quest_siege_steps_cases.inc` against `d2d::rules::Act5Opening`,
`d2d::rules::SiegeQuest`, and `d2d::game::World` with no game data.

Result: 3,009 generated cases (1,314 distinct answers, seed 5), 0 differences;
17/17 byte-level mutants caught.

## Fixes

1. **`World::act5_said` (`FUN_00586e70`, `0x586ed0`):** When Larzuk's
   `kTold` (`20077`) is heard, `game.exe` calls `FUN_005537d0` with
   `0x586de0` to mark every player in the game (bit `2`, or `4`/`3` at
   state `3` depending on `log == 2`). d2d only marked the acting player.
2. **`World::act5_enter` (`0x005873e0`, `0x587423` / `0x5874c1`):**
   When entering Bloody Foothills..Arreat Plateau (`110..112`) at state
   `1`/`2` or leaving Harrogath (`109`) at state `2` without bits `0`/`1`,
   `game.exe` calls `FUN_005537d0` with `0x586de0` to mark every player
   in the game. `SiegeQuest::enter` now returns `bool` so
   `World::act5_enter` marks all players when state moves.

## Verified functions

| Address | Function | Role |
| --- | --- | --- |
| `0x00586b50` | `a5q0_talk` | Town intro NPC talks by class and intro bits |
| `0x00586c40` | `a5q0_log` | Returns `0` |
| `0x00586c50` | `a5q0_alert` | Malah's `!` until intro bit 31 is set |
| `0x00586c80` | `a5q1_log_filter` | Log send filter (skips done/closed without 13/14) |
| `0x00586ce0` | `a5q1_log` | Quest log state (`0`, `3`, `4`, `12`, or `log`) |
| `0x00586d80` | `a5q1_talk_closed` | Log `1` after `20077`, `4` after `20090` |
| `0x00586de0` | `a5q1_mark` | Per-player bit `2` / `3` / `4` state marking |
| `0x00586e70` | `a5q1_said` | Larzuk `20077` (marks all players) and `20090` (reward/chain) |
| `0x00586ff0` | `a5q1_talk` | NPC talk block selection |
| `0x00587100` | `a5q1_killed_cb` | Shenk death near-room credit (`bit 1`, `bit 13`) |
| `0x005871c0` | `a5q1_party_cb` | Party member credit in Act 5 |
| `0x00587240` | `a5q1_party_outer` | Dispatches party callback for credited players |
| `0x00587290` | `a5q1_bit14_cb` | Marks remaining players with `bit 14` |
| `0x005872f0` | `a5q1_voice_cb` | Sends unit sound event `0x50` to credited players |
| `0x00587330` | `a5q1_shenk_death` | Orchestrates Shenk's death callbacks and log update |
| `0x005873e0` | `a5q1_enter` | Level transitions (marks all players on progress) |
| `0x005874e0` | `a5q1_alert` | Larzuk's `!` |
| `0x00587560` | `a5q1_chain` | Passes control to `a5q2` at state `5` or shut |
| `0x005875f0` | `a5q1_join` | Join initialization from bits `0`/`1`/`2`/`3`/`4`/`15` and Malah intro |
| `0x005876e0` | `a5q1_init` | Record `0x1f` setup and handler table |
| `0x00587900` | `a5q1_shenk_seen` | Advances log to `2` when Shenk (superunique `0x2a`) thinks |
| `0x0058e990` | `a5q0_said` | Sets intro bits `30..34`; Malah opens `a5q1` |
| `0x0058ea50` | `a5q0_init` | Record `0x26` setup and handler table |

## Not covered

- Network packets and sound playback beyond cue emission.
- Larzuk's socketing action (`FUN_005877c0`, already verified separately).
- `record + 0x1c` list membership (`FUN_00545200` / `0x005870d0`), which
  `a5q1_talk` never reads.
- `SiegeQuest::shenk_seen()` has no AI/World caller yet (`components/rules/ai/thinks/act5.hpp`
  notes `0x00587900` is not called from the Overseer think; the test invokes
  `SiegeQuest::shenk_seen()` directly when `super == 0x2a`).
