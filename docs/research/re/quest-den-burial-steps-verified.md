# Den of Evil (`a1q1`) and Sisters' Burial Grounds (`a1q2`) verified against game.exe

Verified 2027-01-01 against stock `game.exe` 1.14d (issue #1271).

`tools/emu/quest_den_burial_steps.py` runs Act 1's Den of Evil (`a1q1`,
record `1`, word `1`) and Sisters' Burial Grounds (`a1q2`, record `2`, word
`2`) on records initialized by `FUN_00590720` and `FUN_00591210`, using
`tools/emu/_quest_world.py` for three players in the game's player hash and
party list.

`tests/game/test_quest_den_burial_steps.cpp` replays the frozen cases from
`tests/quest_den_burial_steps_cases.inc` against `d2d::rules::DenQuest`,
`d2d::rules::BurialQuest`, and `d2d::game::World` with no game data.

Result: 3,012 generated cases (1,659 distinct answers, seed 1), 0
differences; 27/27 byte-level mutants caught (seed 5).

## Fixes

1. **`DenQuest::rewarded` (`FUN_0058fdd0`, `FUN_0058ff90`, `FUN_00590470`, `LAB_005901f0`):**
   `game.exe` adds the player to record `+0x1c` on Akara's reward (`76`),
   serves block `4` while listed (`0x590015`), removes them when leaving town
   for a non-Den level (`0x59050a`), and removes them on disconnect
   (`LAB_005901f0` at `0x59020a`). d2d only tracked `participants`.
2. **`DenQuest::active` gates (`FUN_0058ff90`, `FUN_00590260`, `FUN_00590470`, `FUN_005905b0`):**
   d2d checked `active` on join/chain/took_part but not in `talk`
   (`0x590049`), `alert` (`0x5905d6`), `killed` (`0x59026a`), or
   `enter_den` (`0x590483`).
3. **Multiplayer state marking and ordering (`FUN_0058fdd0`, `FUN_00590470`, `FUN_00590980`, `LAB_00590920`, `FUN_00590fa0`):**
   `game.exe` calls `FUN_005537d0` to mark every player in the game on
   Akara `64` (`0x58fe3f`), Den entry/leave-town (`0x5904ec`, `0x59056a`),
   Kashya `81` (`0x5909ec`), Kashya talk-close (`0x59096b`), and Burial
   enter/leave-town (`0x59105f`). `DenQuest::enter_den`,
   `DenQuest::left_town`, `BurialQuest::talk_closed`, and
   `BurialQuest::enter` now return `bool` so `World` marks every player.
   On Den `left_town`, `game.exe` marks all players with the previous
   `log` (`0x590576`) before setting `log = 1` (`0x590595`);
   `World::act1_enter` now temporarily restores the previous `log` while
   marking every player.
4. **`BurialQuest::closing` (`LAB_00590920`, `FUN_00590ec0`):**
   d2d did not model record `+0xa8` clearing on talk-close (`0x590961`) or
   Blood Raven's death (`0x590f71`).
5. **`World::den_count` and `World::blood_raven_died` (`FUN_00590260`, `FUN_00590ec0`):**
   `game.exe` sets `game_bits` bit `13` on both clears (`0x590375`,
   `0x590f8f`; read by Flavie in `World::act1_talk`). On Den clear,
   `game.exe` also credits `participants` (`FUN_005455f0`) and sends unit
   event `0x23` (`LAB_005900e0`) to every player in the game, not only
   players currently on the Den level, and only updates the remaining count
   (`data +0x88` / `den_left`) while active and not yet cleared
   (`0x59026a`, `+0xc0` cleared at `0x590367`).

## Verified functions

| Address | Function | Role |
| --- | --- | --- |
| `0x0058fbe0` | `FUN_0058fbe0` | `a1q1` log send filter (skips done/closed without 13/14) |
| `0x0058fc40` | `LAB_0058fc40` | `a1q1` talk-close hook (Akara `64` → log `1`, clears `+0xa8`) |
| `0x0058fc90` | `LAB_0058fc90` | `a1q1` per-player bit `2` / `3` / `4` state marking |
| `0x0058fdd0` | `FUN_0058fdd0` | `a1q1` Akara `64` (marks all) and `76` (skill pt, respec, `+0x1c`, chain) |
| `0x0058ff90` | `FUN_0058ff90` | `a1q1` NPC talk block selection (including `+0x1c` block `4` and `+9`) |
| `0x00590080` | `FUN_00590080` | `a1q1` sets bit `14` on remaining players |
| `0x005900e0` | `LAB_005900e0` | `a1q1` sends unit event `0x23` to players with bit `13` |
| `0x00590120` | `LAB_00590120` | `a1q1` party member credit in Act 1 |
| `0x00590190` | `LAB_00590190` | `a1q1` dispatches party credit for players with bit `13` |
| `0x005901e0` | `FUN_005901e0` | `a1q1` returns remaining Den monster count |
| `0x005901f0` | `LAB_005901f0` | `a1q1` leave hook (removes from `+0x1c` and participants) |
| `0x00590230` | `LAB_00590230` | `a1q1` timer callback (log `5` when still at state `4`) |
| `0x00590260` | `FUN_00590260` | `a1q1` Den monster death handler (count, clear, credit, timer) |
| `0x00590470` | `FUN_00590470` | `a1q1` Den entry and town exit (clears `+0x1c`, marks all) |
| `0x005905b0` | `FUN_005905b0` | `a1q1` Akara's `!` alert (gated on `+9` at state `1`) |
| `0x00590620` | `FUN_00590620` | `a1q1` chain to `a1q2` at state `5` or inactive |
| `0x00590690` | `LAB_00590690` | `a1q1` join initialization from bits `0`/`2`/`3`/`4`/`15` |
| `0x00590720` | `FUN_00590720` | `a1q1` record `1` setup and handler table |
| `0x00590830` | `FUN_00590830` | `a1q2` log send filter (skips done/closed without 13/14) |
| `0x00590890` | `LAB_00590890` | `a1q2` per-player bit `2` / `3` / `4` state marking |
| `0x00590920` | `LAB_00590920` | `a1q2` talk-close hook (Kashya `81` → log `1`, marks all, clears `+0xa8`) |
| `0x00590980` | `FUN_00590980` | `a1q2` Kashya `81` (marks all) and `92` (hireling, `+0x1c`, chain) |
| `0x00590b10` | `FUN_00590b10` | `a1q2` NPC talk block selection |
| `0x00590bf0` | `LAB_00590bf0` | `a1q2` timer callback (log `3`) |
| `0x00590c10` | `LAB_00590c10` | `a1q2` leave hook (removes from `+0x1c`) |
| `0x00590c40` | `FUN_00590c40` | `a1q2` Blood Raven near-room credit (`bit 1`, `bit 13`) |
| `0x00590d60` | `LAB_00590d60` | `a1q2` party member credit in Act 1 |
| `0x00590dd0` | `LAB_00590dd0` | `a1q2` sets bit `14` on remaining players |
| `0x00590e30` | `LAB_00590e30` | `a1q2` sends unit event `0x22` to players with bit `13` |
| `0x00590e70` | `LAB_00590e70` | `a1q2` dispatches party credit for players with bit `13` |
| `0x00590ec0` | `FUN_00590ec0` | `a1q2` Blood Raven death handler (credit, game bit `13`, timer, `+0xa8`) |
| `0x00590fa0` | `FUN_00590fa0` | `a1q2` Burial Grounds entry and town exit (clears `+0x1c`, marks all) |
| `0x00591080` | `FUN_00591080` | `a1q2` Kashya's `!` alert |
| `0x005910f0` | `FUN_005910f0` | `a1q2` chain to `a1q4` at state `5` or shut |
| `0x00591180` | `LAB_00591180` | `a1q2` join initialization from bits `0`/`2`/`3`/`4`/`15` |
| `0x00591210` | `FUN_00591210` | `a1q2` record `2` setup and handler table |

## Not covered

- Network packet serialization (`0x27`, `0x5d`, `0x89` via `FUN_00545760`) and sound playback beyond cue emission.
- Hireling grant internals (`FUN_00579180`) and stat allocation internals (`FUN_006272b0`).
- Room-population counting internals (`FUN_0061abf0`) and room-adjacency lookup (`FUN_00619790`).
