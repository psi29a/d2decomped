# Weather cycle, wind, drops, splashes, bubbles, RGB, and trig verified against game.exe

Verified 2027-01-01 against stock `game.exe` 1.14d (issue #1271).

`tools/emu/weather_cycle.py` runs the client weather subsystem unhooked with
the CRT heap initialised (no MPQ files required) and the real `D2Pool`
allocator created by `FUN_00472320`. It covers `trig` (`sin512`/`cos512`
float32 bits), `rgb` (`rain_rgb`, `snow_rgb`, `flake_tone`), `join`, `decide`,
`reassign`, `set_off`, `enter`, `full`, `drop`, `splash` (`splash_spawn`,
`bubble_spawn`, `rain_splash_tick`, `mud_bubble_tick`), and multi-tick `tick`
simulations (including 500-tick rain and snow runs).

`tests/test_weather_cycle.cpp` replays the 720 frozen cases from
`tests/weather_cycle_cases.inc` (plus live case-file mode) against
`d2d::rules::Rain`, `sin512`, `cos512`, `rain_rgb`, `snow_rgb`, and
`flake_tone` with no game data.

Result: 2,000 generated cases (1,620 distinct answers, seed 5), 0 differences
across all 720 frozen cases and 2,000 live cases (seed 1); 28/28 byte-level
mutants caught.

## Fixes

1. **`Rain::tick` (`FUN_00473f50` / `FUN_004732c0`, `0x47403a..0x474044` and
   `0x47345e`):** only increment `sway` (`0x7a8a34`) when drops were present
   (`!drops.empty()`). Previously `components/rules/world/weather.hpp`
   incremented `sway` unconditionally every tick, differing on 175/2,000 live
   cases.
2. **`Rain::reassign` (`FUN_00472c20`, `0x472c23..0x472c3e`):** clear
   `splashes` (`0x7a89fc`) and `bubbles` (`0x7a8a00`), not `drops` (`0x7a8a04`)
   unconditionally. `decide` (`FUN_004726f0`) clears `drops` only when snow
   changes or is forced on. Previously `components/rules/world/weather.cpp`
   cleared `drops` and left `bubbles`, differing on 25/2,000 live cases.

## Hooked sinks

Player/room/level/act/mode getters (`0x463dd0`, `0x463de0`, `0x4646a0`,
`0x620bb0`, `0x61a1b0`, `0x6427f0`, `0x61dba0`, `0x61dc20`, `0x61c100`,
`0x4f5140`, `0x4f51d0`, `0x44db00`), palette/sprite sinks called by `join`
(`0x4fb180`, `0x478950`, `0x6019f0`, `sprintf` via `0x6cc468`), and CRT heap
bootstrap hooks (`0x681b00`, `0x681baf`).

## Verified functions

| Address | Name (`names.tsv` / entry) | Role |
| --- | --- | --- |
| `0x0040b330` | `fog_cos` | 512-step cosine table lookup (`0x707800`) |
| `0x0040b350` | `fog_sin` | 512-step sine table lookup (`0x707800`) |
| `0x00472280` | `seed_roll_base` | LCG range roll `base + rand(span)` |
| `0x00472320` | `FUN_00472320` | Creates drop (`0x100`), splash (`0x200`), and bubble (`0x80`) pools |
| `0x00472400` | `FUN_00472400` | Full weather density and wind ranges by Act 5 level |
| `0x00472590` | `lightning_disable` | Disables lightning/hold and clears drop pool when snow changes |
| `0x00472610` | `FUN_00472610` | Picks initial wind delay, strike delay, and angle (`92..162`) |
| `0x004726f0` | `FUN_004726f0` | Decides snow/big/held flags for Act 5 levels |
| `0x00472890` | `FUN_00472890` | Join init: sets cycle base/spread, computes RGBs, calls `decide` |
| `0x00472c20` | `FUN_00472c20` | Reassign: clears splash and bubble pools, calls `decide(level)` |
| `0x00472c50` | `initialize_once_7a8a08` | Starts a lightning sequence if none is active |
| `0x00472c80` | `rain_splash_tick` | Scrolls splashes and advances frame/wait timers |
| `0x00472d10` | `mud_bubble_tick` | Scrolls mud bubbles and advances frame/wait timers |
| `0x00472da0` | `splash_spawn` | Spawns a splash centered on `(x, y)` (see `bugs.md` #10) |
| `0x00472ec0` | `bubble_spawn` | Spawns a mud bubble centered on `(x, y)` with `y - 30` |
| `0x00472fb0` | `FUN_00472fb0` | Software-mode flake palette index from time of day and size |
| `0x00473090` | `FUN_00473090` | Spawns one rain drop or snow flake |
| `0x004732c0` | `FUN_004732c0` | Advances active drops/flakes, wraps `x`, increments `sway` |
| `0x004737b0` | `FUN_004737b0` | Refills drops to density, eases wind, counts down wind/strike |
| `0x00473d00` | `FUN_00473d00` | Enters weather cycle state `0..3` (respecting `held`) |
| `0x00473e50` | `FUN_00473e50` | Advances cycle state, interpolates density, updates volume |
| `0x00473f50` | `FUN_00473f50` | One client weather tick (gates `fall` on active drops) |
| `0x006bca10` | `FUN_006bca10` | Allocates a `D2Pool` |
| `0x006bcac0` | `slot_pool_reset` | Clears all active slots in a `D2Pool` |
| `0x006bcb40` | `FUN_006bcb40` | Allocates a slot from a `D2Pool` |
| `0x006bccc0` | `slot_pool_lock_reset` | Locks and resets a newly created `D2Pool` |
| `0x006bccd0` | `FUN_006bccd0` | Frees a slot in a `D2Pool` |

## Not covered

- First-launch `0x7a8a30 == 0` path in `FUN_00472890`, which calls
  `FUN_00472610` (`winds`) a second time after `FUN_004726f0`.
- Draw functions (`0x473470`, `0x473a70`, `0x473c00`) and non-software
  (`0x4f5140 <= 0` or `> 3` and `!= 6`) palette lookup in `FUN_00472fb0`.
- `FUN_00472c20` (`reassign`) with `level == 0` (which skips `FUN_004726f0`),
  and `FUN_004726f0` (`decide`) null player/room early returns.
- `Rain::centre = false` (the DirectDraw/GDI left-edge offset in `bugs.md`
  #10); `tests/test_weather_cycle.cpp` runs `splash` cases with
  `rain.centre = true`, matching `FUN_00472da0` / `FUN_00472ec0` directly.
- `FUN_00473910` (lightning flash state machine), covered separately by
  `tools/emu/weather_flash.py` and `tests/test_weather_flash.cpp`.
- `Rain::floors` frame-gate cadence (`0x4de730`).
- `0x4f51d0 != 0` perspective/isometric coordinate path in `splash_spawn` /
  `bubble_spawn`.
