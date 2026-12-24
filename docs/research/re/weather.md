# Weather (rain) — game.exe 1.14d

The client's weather, 0x472320..0x473fc3. d2d: `components/rules/world/weather.hpp`
(`Rain`, test_weather), `ClientSession::update` (the tick and sound), `draw_rain`
(ingame.hpp) and the splashes in `render_world`.

## Where and when

- Levels.txt `Rain` (Act 1: the camp, the wilderness, the graveyard,
  Tristram); `Mud` for bubbles. Act 5 snows instead (levels 109..112, 117,
  120, 121; not built).
- **The cycle** (`FUN_00473e50`, state 0x7a8a24): 0 clear, 1 rising,
  2 full, 3 falling. On entering a state it lasts base + rand(spread)
  ticks (bases 0x7a8970 {7500, 250, 3000, 125}, spreads 0x7a8958 {7500,
  250, 3000, 50}; full rain's base is tripled in Acts 3 and 5). The state
  is a process global, so the first game after launch starts it rising
  on its first tick in a rain level. It only moves while the player is in
  one.
- **Entering a state** (`FUN_00473d00`): 0 no drops; 1 the wind
  (`FUN_00472610`: turn timer 0x7d + r%0x177, lightning delay, angle
  0x5c + r%0x47) and the full density 32 + r(224); 2 the full density;
  3 nothing (lightning off).
- **Density** rises linearly over state 1 and falls over state 3.
  Volume = density / 256 (0x7a89a0).

## Drops (screen space)

- **Spawn** (`FUN_00473090`): x = r(width); lands at y 40 + r(height − 87);
  starts at −20 + r(lands + 20); f = (lands − 40) / (height − 87); length
  4 + ⌊8f⌋, speed 15 + ⌊15f⌋ (nearer drops longer and faster); a colour
  from 12 by the phase type when it fell (`FUN_00472890`): day (98 − c,
  123 − c, 98 − c) drawn half see-through, dusk/dawn (45 − c', 55 − c',
  45 − c'), night (25 − 2i, 30 − 2i, 25 − 2i).
- **Each tick** (`FUN_004732c0`): v = ⌊speed × (0.85 + 0.15 × volume)⌋;
  it moves (cos, sin)(wind) × v (the 512-step sine table at 0x707800) less
  the view's scroll, wraps across the width, and lands past its y. A
  landed drop stays 3 ticks as a dot, then goes; a new one replaces it
  while there are fewer than the density. Missing drops are made up each
  tick (`FUN_004737b0`).
- **The wind** eases 2 a tick toward its target; every 125..499 ticks a
  new target 92..162 (straight down is 128).
- **Drawn** (`FUN_00473470`) over the world, before the UI: a line
  (length × (cos, sin) wind), cut where it lands; not over the bottom 47
  pixels.

## Splashes

Drawing a floor tile whose DT1 material flags have 2 (water: River.dt1)
rolls rand(1000) < density for a splash (`FUN_004de410` → `FUN_00472da0`,
given the point the tile is drawn at: Kurast's 128-high water tiles 48 px
above their cell's top corner):
Rain3 or Rain4 (UncompOverlays), a frame every 2 ticks, drawn additive after
the floors. Its x runs from the tile's top corner rightward by the row's
width (bugs.md #10).

## Sound

`FUN_004e42e0`: while it rains, Sounds.txt 64 `scene_rain` (rain2.wav)
loops at volume × 255, easing 6 a sound tick.

## Snow (Act 5)

- **Snow or not** (`FUN_004726f0`, on rising and with a flag from the join
  and every S→C 0x15 reassign, which carries 1 in all logged packets but
  two): in Act 5, rand(100) on the player's seed at least the level's bar
  (25 in 109..112, else 0) snows (0x7a8a14), the flag always; 117 / 120 /
  121 make flakes a size bigger (0x7a8a18); 120 / 121 hold the cycle full
  (0x7a8a1c: `FUN_00473d00` refuses any other state, though the refused
  fall's density is taken once). Elsewhere it rains. Rain ↔ snow clears
  the drops; snow ends the lightning.
- **Full** (`FUN_00472400`) by level: 109..112 density 32 + rand(56), wind
  42 + rand(170); 117 32 + rand(112), wind 170 + rand(56); 120 / 121
  density 256, wind 28 + rand(28) and now 28. Full's base is tripled for a
  game joined in Act 3 or 5 (`FUN_00472890`).
- **Flakes** (`FUN_00473090`): one more seed draw, speed 8 + ⌊28f⌋, shape
  (lands − 40) × 7 / (height − 87) (+1 big), 1 tick landed. They move at
  max(|cos wind|, 0.25) of their speed and sway 2 sin(frame × 512 / 25 +
  phase); the wind eases 1 a tick and turns every 250..1124 ticks. Drawn
  as lines 0x6d6e78[shape] and [shape + 1] (16-byte stride), grey 120 +
  80 i / 12 at index shape × 12 / 8, halved at dusk / dawn, a quarter at
  night (`FUN_00472fb0`, the software modes). No rain sound
  (`FUN_00473c40`).
- **Lines** (`FUN_006c8c80`, GDI; DirectDraw's the same): a solid
  Bresenham in a palette index; the alpha byte (0x7f / 0xff and the
  snow's) is unused in the software modes. The colours are the palette's
  nearest (`FUN_004fb180`), made once at the join.

## Splash and bubble passes

`FUN_004de730` per floor pass: splashes when 3 client frames have passed
since the last such pass, at int(volume × 1000) in 1000; bubbles in a
Levels.txt Mud level when 25 have. Each drawn material-2 floor rolls
rand(1000) once for both: a bubble (`FUN_00472ec0`: bubble3, y 30 higher,
a frame every 2 ticks; ticked by `FUN_00472d10` in Mud levels) under 100.
Splashes and bubbles draw moved by ∓W/4 with a side panel open (bugs.md
#38). The world moves by the same quarter (menu.md "The view with panels
open"), so in d2d they stay on their tiles.

## Spawning a splash (`FUN_00472da0`) and the pools

`FUN_00472da0` takes ECX, EDX the tile's draw point (x, y pixels, the
arguments 4 and 5 of `FUN_004de410`) and two stack words, the tile's
subtile (x, y) << 16 (the 3D path's coordinates). Read from its decompile,
`tools/emu/disasm.py 472da0` and the call at 0x4de5f1:

1. It takes a slot from the splash pool `DAT_007a89fc` (`FUN_006bcb40`) and
   **does nothing more if the pool answers −1**: no roll is made, so the
   seed does not advance.
2. Software modes (`FUN_004f51d0` = 0): row = rand(80) (`FUN_00472280`, base 0),
   x = x + rand((80 − 2·|row − 40|) · 2), y = y + row; so a right-pointing
   triangle 160 wide and 80 high: every row starts at the given x (a vertical left
   edge) and the row's width grows from 0 at row 0 to 160 at row 40, then back to 0
   (bugs.md #10).
   Perspective on: x and y are the two stack words plus rand(5) · 0x10000 each.
3. The kind is `(next low word & 1) + 2` from one more step of the same seed
   (the pair at `FUN_00463dd0() + 0x20`; `FUN_00463dd0` returns `DAT_007a6a70`,
   weather.hpp's "player unit's seed"): Rain3 or Rain4. The record gets frame
   0 and a wait of 2.

The pools are made once by `FUN_00472320` (`FUN_006bca10`: ECX a name,
EDX the capacity, stack the record size): drops `DAT_007a8a04` 0x100 × 0x28,
**splashes `DAT_007a89fc` 0x200 × 0x18, bubbles `DAT_007a8a00` 0x80 × 0x18**.
`FUN_006bcb40` scans from the pool's lowest-free hint (`+0x10c`, which a
free, `FUN_006bccd0`, lowers) for a slot whose first word is 0 and returns
−1 when it reaches the capacity.

d2d: `Rain::floor` (weather.hpp) caps them the same way: a splash or
bubble only while there are fewer than `Rain::kSplashPool` (512) or
`kBubblePool` (128), and a spawn into a full pool rolls nothing past the
floor's rand(1000). `tools/emu/weather_pools.py` runs `FUN_00472320`, then
`FUN_00472da0` and `FUN_00472ec0` past capacity on a fake player's seed:
512 and 128 move the seed, the rest don't, and one freed slot takes one
more. On the spawn itself d2d reads the same, cited from the decompile (the
same row, width, y and kind rolls, in the same order; the x matches only
with `--toggle splash_centre=off`, as the bubble's below, deviations.md
improvement 14). Whether a real scene reaches 512 live splashes was not
measured: it needs many water tiles under full rain. The cap: verified
(oracle); the spawn rolls: cited.

### Spawning a bubble (`FUN_00472ec0`)

The same arguments as the splash's; `FUN_004de410` calls it after the splash
(tested `rand(1000) < 100` on the same roll as the splash's). Read from its
decompile and `tools/emu/disasm.py 472ec0`:

- A slot from the bubble pool `DAT_007a8a00` (0x80 × 0x18, above); −1 ends it
  with no roll.
- Software modes: row = rand(80), x = x + rand((80 − 2·|row − 40|) · 2),
  y = y + row − 30. Perspective: the two stack words plus (rand(5) − 2) · 0x10000
  each.
- The record gets kind 2 (not drawn from the seed: bubble3), frame 0, wait 2.

d2d reads the same on the software-mode placement, cited from the decompile, no
oracle run (`Rain::floor`'s bubble branch: the row, width, x, y and kind 2);
it has no perspective placement (always the row-and-width formula). The
128-slot cap matches, as for the splash above (`weather_pools.py`). The x also matches only with
`--toggle splash_centre=off`: by default (`centre` on, world_view.cpp) d2d
subtracts half the row's width, deviations.md improvement 14. Cited.

## Lightning

A Thunder Storm strike (skill 57's client do 84, `FUN_004e3c50`) sets off
`FUN_00472c50` (ECX 0: the first strike silent) unless it's on. Each drawn
frame (`FUN_00473910`) with a flash due draws the view white (colour 0xff,
mode 5, at over 9 fps, instead of the rain); a strike's second flash is 3
ticks on, then the next strike 500 + rand(1500) ticks on with
event_thunder_1 (202) 25 + rand(50) sound ticks later at ±200 each way.
Full rain, falling and snow put it out.

The globals, read off `FUN_00473910`'s decompile and disassembly:
lightning `DAT_007a8a08`, the flash left `DAT_007a89e8`, the second flash's
due flag `DAT_007a896c`, the next strike's countdown `DAT_007a8968`, heard
`DAT_00712b4c` (not the first strike's). `RollBetweenMinAndMax` (`FUN_00472280`)
is `d2d::rules::Rng::operator()`'s `min + roll(bound)`, not an inclusive
range, confirmed against `d2d`'s formula (`roll(0x5dc) + 500` for the
countdown, `roll(0x32) + 25` for the delay).

The thunder's two position rolls land **y then x**: the disassembly at
0x473a02..0x473a2b rolls once (pushed on the stack) then again (left in
EAX), moves the second roll into EDX and the first's pushed word stays on
the stack, and `SOUND_PlayEnvironmentSound` (`FUN_004b99a0`, confirmed
`nSoundId` ECX, `nPosX` EDX, `nPosY` Stack[0x4], `nPosZ` Stack[0x8]) reads
EDX as `nPosX` and the stack word as `nPosY`: first roll → y, second → x.
d2d's `Rain::frame` (weather.hpp) **DISAGREED**: it rolled x then y
(`out.x = roll(400) - 200; out.y = roll(400) - 200;`), landing each
strike's thunder at the swapped position (same two numbers, x and y
exchanged) with no effect on later rolls (the seed advances the same
either way). Fixed to roll y then x. Oracle: `tools/emu/weather_flash.py`,
`tests/test_weather_flash.cpp` / `weather_flash_cases.inc`
(`uv run python tools/emu/weather_flash.py > tests/weather_flash_cases.inc`
to re-check against game.exe).

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_00473c90` | one word stored | its UI state is plain members of ClientSession and the panels' state structs (session.hpp), read and set in place |
| `FUN_006bca90`, `FUN_006bcac0`, `FUN_006bcc10`, `FUN_006bccc0` | slot pool reset, get, free and delete (DataArrays.cpp); only the weather uses it | keeps its rain drops, splashes and bubbles in vectors (components/rules/world/weather.hpp) |
