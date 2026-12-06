# Determinism: the World's clock and the wall clock

Modding plan item 1.5 (`docs/design/modding.md`): every game-visible time
comes from the World's tick, so the same run gives the same game. This page
says where d2d stands.

## The World is deterministic

`tests/game/test_world_determinism.cpp` plays one scenario twice: a
Barbarian in the Blood Moor walks at the nearest monster and hits it, for
750 ticks (30 s of game time), with kills, drops and missiles in it. Both
runs give the same event log and the same state hash at every tick (the
players', monsters', missiles' and ground items' positions, life and
seeds, and the World's rng). The second run:

- runs on the same `GameData`, after the first, so state a World leaves
  behind in the tables would show. GameData's levels are mutable (their
  walk grids, the client rooms' seeds, NPCs a quest adds);
- runs with the heap shifted, so an order that follows addresses would
  show;
- starts its clock at 123457 ms, off the 40 ms grid, where the first
  starts at 2400. The app's clock starts at its first frame's wall time,
  so a rule that read the clock's origin would make two app runs differ.

The World takes time only through `World::tick(orders, now, last)`, and
reads no clock of its own.

## The one game-visible clock: the session's game clock

game.exe's game time is its frame count: one frame (`FUN_0052d870`)
adds one to the game's counter (`+0xa8`). The server loop (`FUN_0052fc20`)
runs a frame once 40 ms of wall time have passed and catches up at most
one frame (network.md "The server loop"). In a local game the game menu
stops the server's frames (`FUN_0044efa0`). In both cases wall time that
passes without frames is not game time.

The session plays by a game clock (`apps/d2d/session/game_clock.hpp`,
`GameClock`), not by the wall's:

- under the game menu or the controls screen a local game's clock stands
  still. A hosted game's goes on, since its joiners are playing;
- after a stall of more than a second it moves one tick;
- it never runs more than six ticks past the World's last tick, so the
  five ticks a frame catches up (`ClientSession::walk`) always take it
  within a tick of the World.

`world_ms` moves only with ticks. Every timer the session keeps (the unit
animations, the lights, the alerts, the cues, the speech and chat) runs
on the game clock, so a unit under the game menu stands still, as game.exe's
do. Only the menus and the gamepad cursor run on wall time, as does the
audio, which keeps its own. In a joined game the host's game.exe keeps the
time, so the clock follows the wall's there, and a frame with more than
five ticks due still skips the rest.

Before, `world_ms` was wall time: a stall, the game menu or a long frame
moved it on without ticks, so the World's millisecond timers (a state's
end, a missile's life, an object's next event, a quest's wait) counted
time game.exe never ran. A 10 s jump at tick 100 of the scenario above
changed its outcome (8 kills and 1 drop without it, 10 and 3 with).
`tests/test_game_clock.cpp` checks the clock.

## Every clock read, and what it times

From `git grep -n -E "SDL_GetTicks|steady_clock|system_clock|std::time\(|random_device" -- apps components`.
"Presentation" means it times only what the player sees or hears, the
input, or the transport; the World never sees it.

| Where | What it times | Kind |
|---|---|---|
| `apps/d2d/main.cpp`, the frame's `now_ms` (`SDL_GetTicks() - start_ticks`) | the frame clock every screen draws by; the session's game clock is made from it | game-visible through the game clock (above) |
| `apps/d2d/main.cpp`, `std::random_device` | the map seed, when `--seed` isn't given | game-visible on purpose: game.exe makes a new seed for each game too; `--seed` fixes it |
| `apps/d2d/main.cpp`, `SDL_GetTicksNS` (frame start, elapsed) | the frame cap | presentation |
| `apps/d2d/main.cpp`, the title's `SDL_GetTicks` | the title screen before the frame clock starts | presentation |
| `apps/d2d/main.cpp`, `pad_last_ms` / `pad_now` | the gamepad cursor's speed | presentation (input) |
| `apps/d2d/main.cpp`, the watchdog's heartbeat | a stall report on stderr | presentation (diagnostics) |
| `apps/d2d/main.cpp`, `t_after_input` / `t_after_render` / `t_after_present` | the frame's timing report | presentation (diagnostics) |
| `apps/d2d/main.cpp`, `steady_clock` in the crash-frame capture | at most one capture a second | presentation (diagnostics) |
| `apps/d2d/main.cpp`, `system_clock` | the net log's file name | presentation (diagnostics) |
| `apps/d2d/audio/audio.hpp` (4) | fades, the music's place | presentation (sound) |
| `apps/d2d/input/gamepad.cpp` | the pads' refresh | presentation (input) |
| `apps/d2d/render/world_view.cpp`, `std::time` | the stars' seed, as game.exe mixes `time()` in | presentation (client only) |
| `apps/d2d/netgame.cpp`, `steady_ms` | a joined game's receive deadline | presentation (transport; the host's game.exe keeps the game's time) |
| `apps/d2d/session/lan.cpp`, `steady_ms` | a LAN joiner's save interval | presentation (saves) |
| `apps/d2proxy/main.cpp` (5) | idle timeout, log name | presentation (transport) |
| `components/game/world/view.cpp`, `std::time` | the save's last-played field, as game.exe writes it | not game time: the save header |
| `components/net/lan.cpp`, `lan.hpp` | heard / pinged / closing timeouts | presentation (transport) |
| `components/net/net_log.cpp`, `components/log/log.cpp` | log timestamps | presentation (diagnostics) |

## Seeds

The World's rolls come from the seeds game.exe keeps: each player's unit
seed (`Fight::Hero::seed`), each monster's (`Monster::seed`), the client
unit seed (`client_unit_seed`) and the World's own `rng`. Where d2d still
rolls on a stand-in, it's todo.md #14.
