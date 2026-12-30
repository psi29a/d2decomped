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
  starts at 2400. The app's clock starts at its first frame's wall time (under `--frame-clock stepping`, at one tick),
  so a rule that read the clock's origin would make two app runs differ.

The World takes time only through `World::tick(orders, now, last)`, and
reads no clock of its own.

## The one game-visible clock: the session's mapping

game.exe's game time is its frame count: one frame (`FUN_0052d870`)
adds one to the game's counter (`+0xa8`). The server loop (`FUN_0052fc20`)
runs a frame once 40 ms of wall time have passed and catches up at most
one frame (network.md "The server loop"). In a local game the game menu
stops the server's frames (`FUN_0044efa0`, `apps/d2d/session/update.cpp`). In
both cases wall time that passes without frames is not game time.

d2d's session keeps a game clock (`rules::GameClock`,
`components/rules/world/game_clock.hpp`): the frame clock (the wall; under `--frame-clock stepping`, one tick a frame), less the time
game.exe runs no frames for. Each frame (`ClientSession::update`) it moves
on by the wall time that passed, except

- in a local game under the game menu or the controls, where it stands
  still (a hosted or joined game goes on);
- after a stall of more than a second, which counts as one tick;
- in a frame longer than five ticks (200 ms), which moves it five ticks:
  the most the session runs in one (`ClientSession::walk`). Time is never
  taken back off the clock, which would put a time stamped this frame (a
  speech's start, an animation's) ahead of the next frame's.

The World ticks every 40 ms of that clock, and its clock (`world_ms`)
moves only with its ticks, so it stays within a tick of the session's.
No timer the World keeps in milliseconds (a state's end, a missile's
life, an object's next event, a quest's wait) counts time the World never
ticked through, and everything the session compares with a World time
uses the same clock: a unit under the game menu stands still, as game.exe's
do. What must run on regardless reads the frame clock (`ClientSession::wall_ms`: the wall by default):
the game menu's and the controls' own animations, Light Quality's row, the
joined game's transport and the pad and touch hold timers. `test_game_clock`
checks the clock; todo.md #57 is done.

## Every clock read, and what it times

From `git grep -n -E "SDL_GetTicks|steady_clock|system_clock|std::time\(|random_device" -- apps components`.
"Presentation" means it times only what the player sees or hears, the
input, or the transport; the World never sees it.

| Where | What it times | Kind |
|---|---|---|
| `apps/d2d/main.cpp`, the frame's `now_ms` (`FrameClock::now_ms()`, `frame_clock.hpp`) | the frame clock every screen draws by; the session ticks the World from it. By default the wall (`SDL_GetTicks() - start`); `--headless --frame-clock stepping` gives one 40 ms tick a frame | game-visible through the session's mapping (above); the source is injectable |
| `apps/d2d/main.cpp`, `std::random_device` | each new game's map seed, when `--seed` isn't given (`d2s::MapSeeds`) | game-visible on purpose: game.exe makes a new seed for each game too; `--seed` fixes it |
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
