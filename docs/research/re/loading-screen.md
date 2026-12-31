# Loading screen and warp fade — game.exe 1.14d

Two different effects show when the player changes place:

- **The loading screen**, shown when a game starts and when an act loads
  (a waypoint or portal into another act). It is a 10-frame DC6 that moves
  forward one frame for each step of loading work and stops on its last
  frame. Nothing in it is timed.
- **The warp fade**, after a hard teleport inside the act that is already
  loaded (a waypoint or portal in the same act). A black rectangle over the
  world that fades from opaque to clear over 500 ms.

In d2d: an act change draws the loading screen's frame 0 for one frame,
in the loading palette (`ClientSession::act_load`, waypoint.md), and a
warp in the same act fades the world in (`rules::WarpFade`,
`ClientSession::warp_fade`, `draw_warp_fade`; `tests/test_warp_fade.cpp`).

## The loading screen

### The art

`loading_screen_begin` (`FUN_00456550`) loads
`DATA\GLOBAL\UI\Loading\Loadingscreen` into `DAT_007a2888`, or
`DATA\LOCAL\UI\LoadingScreen` when `FUN_00525150` is true (the language
test: `rules::loading_screen_path`). First it calls `loading_screen_end` and `FUN_00454740`, which
switches to the loading palette `DATA\GLOBAL\Palette\Loading\pal.dat` /
`pal.pl2` (`FUN_004fb500`). It sets the frame `DAT_007a2a6c` to 0 and the
"shown" flag `DAT_007a2868` to 1, resets the bar (`FUN_00478130` → 0), and
copies `DAT_007a0624` into `DAT_007a27b8`.

In the 1.14d MPQs, both DC6 files are 666 014 bytes long and hold 1
direction of 10 frames, each 256 × 256 with offset (0, 0). Every pixel is
opaque. Read with the loading palette, the frames get brighter in order:
the average brightness (mean of B, G and R) goes 30.0, 30.6, 31.0, 32.6,
38.7, 46.2, 56.0, 63.6, 70.0, 73.9 from frame 0 to 9. So the image seems to
"glow up" as loading goes on. That brightening is drawn into the frames;
no code fades anything.

### Drawing one frame (`FUN_004565e0`, fastcall ECX = advance)

1. While the window is active (`FUN_004f6070` returns 0), clear the buffer
   (`renderer_clear` `FUN_004f63b0`, driver slot `+0xc4`).
2. `FUN_0044cd70`: at most every 5000 ms, `FUN_00477dd0`, the ping (C->S 0x6d), which keeps its own 5000 ms too
   (0x477e8b). d2d: `JoinSession::tick`.
3. Still active: `FUN_004fb0d0` (the palette re-upload timer, below), then
   begin the scene (`FUN_004f60f0`, slot `+0x18`). If the scene began:
   - Load the DC6 first if it isn't loaded (`loading_screen_begin`).
     Failing that is a fatal error (string 0x19c2).
   - **Progress bar**, only when the game type `DAT_007a0610` is 6, 7, 8 or
     9 and `DAT_007a27b8` is 0. Its two colours are found once from the
     palette (`FUN_004fb180`): (0x60, 0, 0) for the fill in `DAT_007a2a70`,
     (0xff, 0xff, 0) for the frame in `DAT_007a2a71`. The frame is a
     rectangle from (W/2 − 0x82, H/2 + 0x9e) to (W/2 + 0x82, H/2 + 0xb2),
     in draw mode 1. Inside it, (W/2 − 0x80, H/2 + 0xa0) to
     (W/2 + 0x80, H/2 + 0xb0) is drawn in colour 0, mode 5. Then, when
     `load_bar_width` (`FUN_00478150`, 0..256) is not 0, a fill 0x10 high in
     mode 5 (`FUN_0046efd0`; its x and y come in ECX/EDX: not traced).
     W and H are `DAT_0071146c` / `DAT_00711470`, the screen size.
   - **The cel:** if the frame is at or past the cel count
     (`FUN_006019f0`), set it to count − 1. Draw that frame at
     (W/2 − 0x80, H/2 + 0x80) in draw mode 5 (`FUN_004f6480`). A cel's y
     is its bottom edge, so the 256 × 256 image sits in the middle of the
     screen.
   - Present (`FUN_004f6190`), then `FUN_0044da40` and `FUN_0044da70`
     (`0x70f2bc` and `0x70f234` = 0x10, `0x7a0650`, `0x7a0654`,
     `0x7a066c`, `0x7a0670` = 0; what those hold is not traced).
4. When ECX is not 0, frame + 1, whether or not anything was drawn.

The frame only goes up, and the count clamp holds it on frame 9. Once
loading has taken 9 advancing calls, the screen stops changing.

### Who draws it, and with what ECX

From the `MOV ECX` before each `CALL 0x004565e0`:

| Call site | Function | ECX | When |
|---|---|---|---|
| `0x0044e185` | `FUN_0044e100` | 1 | An act loads. First `set_loading_act` (`FUN_00454790`, ECX = the act in BL) |
| `0x0044e287` | `FUN_0044e200` | 1 | The client starts a game: right after `loading_screen_begin` |
| `0x004700dd` | `gfx_preload_near` `FUN_00470070` | 1 | Once per room near the player, skipped when the room counter's low 5 bits are 0. Only when `DAT_007a8920` is set (with it clear, the loop has no draw), and only when the function's EAX argument is 0 or `DAT_007a8928` is set |
| `0x004781a7` | `FUN_00478160` | 0 | The bar's 8 steps, `Sleep(250)` between them (below) |

Two of these advance on their own call: the game start and the act load.
On top of that, `gfx_preload_near` advances once per room while its preload
flag is set. It runs from `gfx_preload_tick` (`FUN_00470350`, from the
client frame `FUN_0044c790`): every frame when `0x7a8920` is set, else at
most every 600 ms. Who sets `0x7a8920` is not traced. The bar's own loop
never advances the frame.

### The bar (game types 6..9)

`FUN_0044e200` calls `FUN_004781d0` for game types 6..9. That function
sends a buffer (`FUN_00478040`, fatal 0x232 when null) in packets
`0x6c, len, offset, up to 0xff bytes` (`FUN_0052ae50`). With a nonzero ECX
it calls `FUN_00478160` between packets. That loop sets the bar to
`(ECX << 11) / (EDX × 8)`, adding 0x100 to the numerator each time, and
redraws the loading screen without advancing it, 8 times, 250 ms apart. At
the end it sets the bar to full (0x100, or 0 for an empty buffer).
`FUN_0044f360` starts a thread (`FUN_0044cf20`) for types 6 and 8, so these
are network game types. Which menu choice gives which type is not traced.

### The end (`loading_screen_end`, `FUN_004547b0`)

The world draw `FUN_0044c990` calls it first, every frame, so the loading
screen is gone on the first frame the world draws. When the DC6 is loaded,
it frees it (`FUN_00478a00`) and loads the act palette (`FUN_004fb480`:
`DATA\GLOBAL\palette\act<n>\pal.dat`). It calls `FUN_00600c00` (not traced) with
`DAT_007a288c`, the act that `set_loading_act` stored. Then
it reruns the palette colour setups: `automap_colours_init` `FUN_0045a620`,
`FUN_00483960`, `FUN_00499e10`, `FUN_00499e30`, `FUN_004ab2f0`,
`FUN_00497250`, `FUN_00497270`, `FUN_004972b0`, `FUN_00497290`,
`FUN_00472890`, and `FUN_0044db40`. Last, it clears `0x7a2884`, the DC6
pointer and the shown flag `0x7a2868`.

`FUN_0044e100` also sets `DAT_0070f2c0` = 1. While that is above 0, the
world draw clears the buffer (`renderer_clear`) before presenting, then
counts it down. So the first world frame after an act load starts from
black, not from the loading image.

Other callers of `loading_screen_end`: `FUN_0044e380` (leaving the game,
which also starts a 2500 ms timer `0x7a0684` / `0x7a0688`; `tick_window_check`
(FUN_0044e040, game-frontier.md) checks that pair, and `FUN_0044f360` reads
it) and `FUN_00456300`.

### Not a fade: `FUN_004fb0d0` / `palette_fade_start`

The name `palette_fade_start` (`FUN_004fb130`, frontier-ring.md) suggests a
fade, but there isn't one. With ECX ≠ 0 it saves a tick and sets a count of
2. `FUN_004fb0d0`, called before each loading-screen and world frame, then
uploads the current palette again (`FUN_004f63d0(0x81e668)`, slot `+0x70`)
every 2001 ms or more, until the count runs out. Its callers are the
window resize (`FUN_004f90a0`), activation (`FUN_004f9f20`) and the client
message `FUN_0044c5e0`. It puts the palette back after the window changes.
Nothing on screen dims.

## The warp fade (same act)

`screen_fade_draw` (`FUN_004dc000`) runs from the world draw `FUN_00476bc0`.
While `DAT_007c89cc` is set and still in the future, it draws a colour-0
rectangle from (x0, 0) to (x1, H − 0x2f) with alpha `left × 255 / 500`,
where `left` is `DAT_007c89cc − GetTickCount()`. It uses
`FUN_004f6340` (slot `+0xbc`). x0 = 0 and x1 = W. With the panel view
state (`FUN_0045ae90`, panel_view.hpp) 1, a right panel open, x1 loses half
the width; with 2, a left one, x0 is half the width. The bottom 0x2f rows (the control panel) stay uncovered. Once
the deadline passes, it clears `DAT_007c89cc`. So the world fades in from
black over 500 ms.

The DirectDraw driver's `+0xbc` (`FUN_005128b0`) turns the alpha byte into
a draw mode: 0xc0 and up mode 5 (a solid fill), 0x80 mode 2, 0x40 mode 1,
any other above 0 mode 0, and 0 draws nothing. `FUN_00512710` draws the
rectangle through the PL2 alpha table of that mode (`FUN_00511d70`: mode 0
`[2]`, a quarter of the colour; 1 `[1]`, half; 2 `[0]`, three quarters).
It clamps both far edges to the screen size less one, so the last column
is never covered. Over the 500 ms that is solid black while 377 ms or more
are left, then 75, 50 and 25 % black, about 125 ms each. The 3D drivers
use the byte as the vertices' alpha instead (video-drivers.md,
`FUN_006b7980`).

`hold_500ms` (`FUN_004dbfe0`, `DAT_007c89cc` = now + 500) has one caller,
the client's hard teleport `FUN_004654c0` (ECX unit, EDX x, stack y, flag).
It starts the fade only when all of these hold:

- the unit is the player the client controls (`DAT_007a6a70`);
- the unit is a player (type 0; for any other type the fade branch is a
  fatal error, line 0x17d);
- the unit already has a room (`FUN_00620bb0`), so this is a move inside a
  loaded act. Whether the 0x15 that follows an act's load finds the player
  in a room is not traced;
- the unit has no current skill (the skill list's `+0x10`, `FUN_00620250` →
  `skill_record` `FUN_00644140`), or that skill's record has byte `+8` bit
  0x40 clear. That is Skills.txt `warp`: the loader `FUN_00613f80` gives
  the column (string `0x6e6df8`) bit 0x26 at `0x616282`, and bit n is byte
  `+4 + n / 8`, mask `1 << n % 8` (skills.md "Can the skill go now"). In
  1.14d only Teleport (row 54) and Dragon Flight (row 275) set it. The
  current skill is the last one used, not what caused the move;
- the flag argument is not 0.

The flag is byte `+0xa` of S→C **0x15 reassign player** (`FUN_0045d160`:
`MOVZX ECX, byte [EDI+0xa]` pushed as the last argument at `0x0045d18a`).
On the server, the reassign builder `FUN_0053bc10` takes the flag as its
last stack argument:

| Call site | Function | Flag |
|---|---|---|
| `0x005395ad` | `FUN_005394a0` | 1 (`PUSH 0x1` at `0x005395a0`) |
| `0x00548081` | `FUN_00548010` | its stack argument: 0 from the C→S 0x5f handler (`PUSH 0x0` at `0x0054ce1c`); from `FUN_00580860` (`0x005808a3`), 1 when the unit's `+0xc8` has bit 0x10000, else 0 when it has bit 0x800 and isn't the client's own unit |
| `0x005497aa` | the location check `FUN_005496f0` | 1 (net-packets.md "Location handlers") |
| `0x005982a8` | `FUN_00598220` | 1 (`PUSH 0x1` at `0x0059829e`) |

`FUN_00554ea0`, the server's "put a unit there" (act1-end.md "Travel"),
sets `+0xc8` bit 0x10000 (0x800 with its last argument). A waypoint in the
same act calls it with 0 (`FUN_0053aec0`'s same-act branch), so its player
update (`FUN_0053a500` → `FUN_00580860`) sends 0x15 with flag 1 and the
client fades. A Teleport goes the same way, and the client skips the fade
by the skill's `warp`. A refused walk packet's reassign (`FUN_005496f0`)
also has flag 1, so it fades too unless the current skill blocks it.

For the own player, the 0x15 handler also calls `FUN_0044db40(3000)`, which
pushes `DAT_007a04bc` to at least now + 3000 ms. `FUN_0044e100` does the
same with 10 000 ms. The game's main loop reads `0x7a04bc` at 0x44f0cc: until then a late frame
restarts its clock instead of skipping frames; 0x44e1ea reads it too. d2d's clock (rules::GameClock)
drops a stall by itself, so it has no counterpart.

## Addresses

| Address | Name | What |
|---|---|---|
| `FUN_0044c990` | world draw | Calls `loading_screen_end` first; clears the buffer while `0x70f2c0` |
| `FUN_0044da40` | state reset | `0x70f2bc`, `0x70f234` = 0x10; clears `0x7a0650`, `0x7a0654`, `0x7a066c`, `0x7a0670` |
| `FUN_0044e100` | act load | `set_loading_act`, the loading screen (ECX 1), `0x70f2c0` = 1, `FUN_0044db40(10000)` |
| `FUN_0044e200` | client game start | `loading_screen_begin`, the loading screen (ECX 1), the bar upload for types 6..9 |
| `FUN_00454740` | loading palette | `Palette\Loading\pal.dat` / `pal.pl2` |
| `FUN_00454790` | `set_loading_act` | `0x7a288c` = ECX |
| `FUN_004547b0` | `loading_screen_end` | Frees the DC6, act palette, `FUN_00600c00(act)`, colour setups |
| `FUN_00456550` | `loading_screen_begin` | Loads the DC6, frame 0, bar 0 |
| `FUN_004565e0` | loading screen draw | One frame; ECX ≠ 0 advances it |
| `FUN_0045d160` | S→C 0x15 | The hard teleport with byte `+0xa` as the fade flag |
| `FUN_004654c0` | client hard teleport | Starts the warp fade (conditions above) |
| `FUN_00470070` | `gfx_preload_near` | Advances the loading screen once per room while `0x7a8920` |
| `FUN_00478130` | bar set | `0x7bb3b4` = ECX × 256 / EDX |
| `FUN_00478150` | `load_bar_width` | `0x7bb3b4` |
| `FUN_00478160` | bar steps | 8 redraws, 250 ms apart, ECX 0 |
| `FUN_004781d0` | bar upload | Packets 0x6c with the bar between them |
| `FUN_004dbfe0` | `hold_500ms` | `0x7c89cc` = now + 500 |
| `FUN_004dc000` | `screen_fade_draw` | The 500 ms black fade-in over the world |
| `FUN_004fb0d0` | palette re-upload tick | Palette again every ≥ 2001 ms while the count lasts |
| `FUN_004fb130` | `palette_fade_start` | Starts that count (2); not a visible fade |
