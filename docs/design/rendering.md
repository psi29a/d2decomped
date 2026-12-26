# Rendering — what d2d draws, and what game.exe's 3D drivers could add

Status: design notes. First written 2026-09-25; rewritten 2026-11-11 once
game.exe's drivers were traced. What game.exe does is in
[video-drivers.md](../research/re/video-drivers.md) (the four drivers and
their 54 slots) and [lighting.md](../research/re/lighting.md) (the software
light); this page is only what d2d could do with it.

## What game.exe has

Four drivers: GDI (`-w`) and DirectDraw (the default) draw 8-bit pixels
through PL2 tables; Glide (`-3dfx`) and Direct3D (`-d3d`) draw the same
cels as textures. OpenGL and RAVE are names with no driver. The engine
above the drivers is shared: it checks the mode in a few places (the light
path, perspective, the cursor), and the software drivers leave a handful
of slots empty. Those slots are "the 3D look".

## Where d2d stands

d2d copies the software drivers. A frame in the game is a draw list ("The
draw list" below), which the CPU paints onto an RGBA framebuffer, or the GPU
onto a texture of its own; the menus are painted by the CPU either way:

- Floors, walls and roofs lit from the light grid in game.exe's 32-pixel
  blocks (lighting.md). The CPU paints a view's list on up to four threads.
- Tile shadows at a quarter, unit shadows, the COF draw modes, state
  colour shifts and item colours. Blends go through the act's PL2 tables
  (`palette::blend`, components/palette/blend.hpp). Two blend in RGB: the
  roof cut-out (ours, always), and every blend of an act whose `Pal.pl2` is
  missing or too short (`load_act_palettes`).
- Additions: widescreen (`--widescreen`, the world wider than 800, the
  panels at the centre), borderless fullscreen, the window's scale filter
  (`scalemode`), cinematics in a window (game.exe's GDI driver has no
  cutscene mode, so a plain `-w` skips them).
- Gamma and Contrast (Video Options) run DirectDraw's ramp, default
  gamma 155 and contrast 100, saved in d2d.cfg. Gamma 100 is the flat ramp.
- Everything 3D below is there too, off by default.

## Features we want, eventually

Wanted, not scheduled (2026-11-11; PLAN.md "Later research"). Ranked by
what a player sees for the work. All but the last fit the CPU path d2d
has now.

1. **Gamma and Contrast.** Done. Palette lookup runs DirectDraw's ramp
   (`FUN_006be190`; at contrast 100, entry i = min(255, i × gamma / 100),
   and a lower contrast blends in the power curve, video-drivers.md).
   Default gamma 155, contrast 100, saved as `gamma` and `contrast` in
   d2d.cfg. Gamma 100 stays a valid saved value: the flat `-w` look the
   live checks were taken against. The rows start where game.exe does
   (Gamma at 10 of 0..20, Contrast at 99). `tests/test_gamma.cpp`.
2. **The hit silhouette** (Glide / Direct3D only). Done, on every renderer:
   `--toggle hit_flash=on`, off by default (deviations.md improvement 29).
   A monster that's hit or blocks gets its shape drawn behind it, a pixel
   wider all round, in its life's colour for three ticks (video-drivers.md
   "What the 3D drivers add"). `tests/test_hit_flash.cpp`.
3. **Coloured light** (Glide / Direct3D only). Done, on every renderer:
   `--toggle coloured_light=on`, off by default (deviations.md improvement
   30). Each light adds its own colour to the grid (lighting.md "Colour"),
   and a draw's vertex colours (`Tint`: one for a unit, a floor's 6 x 6
   corners, a wall's six) multiply its unlit picture. With it on, the world
   blends in RGB as those drivers do, so no blend looks for the nearest
   palette colour. `tests/test_light_colour.cpp` (`tools/emu/light_colour.py`),
   `test_draw_list`, `test_gpu_renderer`.
4. **Perspective** (Glide / Direct3D only, the Perspective row): done, on
   the GPU renderers; off by default. The world is listed flat as ever,
   then each draw gets a `Warp`: the way from a screen pixel back to the
   flat picture, one plane for a floor, roof or unit, up to three for a
   corner wall (`render/perspective.cpp`). The shader takes a pixel back
   first, so lights, blends and clips are the flat view's. The camera is
   game.exe's to the bit (`rules/world/perspective.cpp`,
   `tests/test_perspective.cpp`, `tools/emu/perspective.py`). The CPU
   painter can do it too, slowly, only to check the GPU's against.
5. **Smooth floors** (Glide / Direct3D only). Done, on every renderer:
   `--toggle smooth_floors=on`, off by default (deviations.md improvement
   32): the floors of a FloorFilter level blended between their pixels.
   `tests/test_floor_look.cpp`, `test_gpu_renderer`.
6. **All of it at once.** Done: `--toggle look_3d=on`, items 2 to 5 and
   Glide's own Contrast, 0 (deviations.md improvement 33).

Not worth doing: OpenGL and RAVE (never built), a live windowed switch
(no game.exe driver has one; d2d has Alt+Enter), the 1344×700 size
(nothing found selects it; widescreen covers it), the texture caches.

## The draw list

Done. The world, the panels, the labels, the weather and the drawn cursor
add draws to one list (`render/draw_list.hpp`): a cel or a plain box, where,
its palette or light, how it mixes with what's under it, and its clip.
Panels and texts go through `Canvas` (`render/canvas.hpp`): pictures, boxes,
lines and glyphs, with no reading back and no pixels handed out. A canvas
over a framebuffer paints each at once (the menus, the CPU's panels); one
over a list keeps them for later. Whoever adds a draw needn't know which.

The two painters give the same pixels:

- **CPU:** `paint` (`render/draw_list.cpp`).
- **GPU:** `GpuRenderer` (`render/gpu_renderer.hpp`), one compute shader
  (`render/shaders/world.comp`) for the whole list, display ramp included.
  Cels, palettes and the PL2 tables stay on the GPU once sent; a frame sends
  its draws, its light, and the few pictures made for it alone. `GpuScreen`
  (`render/gpu_screen.hpp`) shows the result through SDL's GPU renderer, so
  a frame is never copied back; a screenshot is.

If the GPU can't start, or fails later, the CPU paints the same list and
d2d.log says why.

## SDL3 or Vulkan (#1273)

SDL3 is enough; no Vulkan renderer of our own. Tried in two throwaway
prototypes on 2026-12-25 (SDL 3.4.14, one desktop card, an RX 6900 XT,
random sprites, not game scenes):

- **The 3D drivers' look needs no shaders.** SDL's 2D renderer takes an
  8-bit texture with a palette, a colour per vertex, and the drivers' four
  blend states (`FUN_00509500`, `FUN_006b1f40`). Each was within 1 of 255 a
  channel on its OpenGL, Vulkan, GPU and software back ends. 6,000 lit
  64×64 sprites from one texture took under 0.5 ms a frame on the first
  three, 260 ms on the software one.
- **Exact PL2 blends need the GPU API, and a compute shader.** A fragment
  shader can't read the pixel it's drawing over, so each blended sprite
  first copied what's under it: 500 overlapping blends took 4.9 ms a frame,
  slower than the CPU. A compute shader gets the whole draw list at once,
  sorted into 32-pixel tiles. Each pixel starts at its topmost opaque draw
  and goes up through the blends over it, in order, with no copies. Every
  pixel matched the CPU in each run below.

  | 64×64 draws | Screen | GPU, whole frame | CPU, 4 threads | CPU, 1 thread |
  |---|---|---|---|---|
  | 500 blends | 800 | 0.11 ms | 1.45 ms | 4.56 ms |
  | 1,500 opaque, 50 blends | 800 | 0.14 ms | 3.80 ms | 12.30 ms |
  | 1,500 opaque, 500 blends | 1400 | 0.22 ms | 4.88 ms | 17.78 ms |

  Medians, timed while a build ran on the same machine. Light, the roof's
  hole, new cels to upload and the panels aren't in it yet.
- **What Vulkan would add** is reading that pixel in place, without the
  copy. SDL's GPU API already runs on Vulkan (Linux, Windows, Switch, some
  Android devices), Direct3D 12 and Metal.
- **The CPU renderer stays.** It's the reference, and SDL's GPU API
  doesn't list the Vita or the 3DS. It takes 2.0 to 2.5 ms a frame at 800
  wide and 3.9 to 5.9 at 1400 on that desktop, which the GPU has to
  beat.

Whole game frames, panels and all, both presented by the GPU (2026-12-25,
the same desktop, SDL 3.4.14, a scripted walk through a town, its panels, the
Cold Plains in rain and the Catacombs, 900 frames, the best of three runs, 4 ms
apart as a display would have them), in ms from one present to the next:

| 800 wide | Mean | Median | 95% | 99% |
|---|---|---|---|---|
| The CPU, before the panels moved to the list | 2.49 | 1.77 | 2.63 | 4.67 |
| The GPU | 1.15 | 0.51 | 0.80 | 2.81 |

That is the main thread's time, the game's own work in it. No frame that was
painted was slower; the one level load among them takes about 430 ms on both.
Sending an area's new pictures took up to 0.2 ms (1.5 MB).

With Perspective on (2026-12-26, the same machine and frames, medians in
ms): 0.58 on the GPU, against 0.52 flat and the CPU's 1.75 flat.

Not tried: other cards, Direct3D 12, Metal.

The maintainer's rules (2026-12-25): use the hardware wherever it can do
the job, always strive to beat the CPU renderer, and never commit anything
slower than it. So:

- **The GPU back end is the compute pass above,** not a sprite at a time.
- **A scene where the GPU loses is a bug to fix,** not one to leave to the
  CPU. A frame's time runs from the start of building the list to the
  finished picture: building and sorting it, the GPU's own work, the uploads
  and the panels all count. The CPU renderer is timed the same way, before
  and after a change.
- **Weak GPUs count.** Each renderer pull request gives frame times before
  and after for both, worst scenes included, on the weakest GPU we can get.
- **The CPU renderer mustn't get slower either,** the draw list included.
  It's the reference the GPU's frames are compared with, and what draws
  where there's no GPU: a software driver (llvmpipe, WARP) isn't one, and
  took 1.2 to 3.6 times as long as our own four threads.
- **The player picks, in the launcher:** Software (the CPU), Vulkan,
  Direct3D 12 or Metal. Software is the default. What the machine can't run
  is greyed out: the launcher asks d2d (`--list-renderers`), which tries to
  make each device. For Vulkan that sets
  `SDL_PROP_GPU_DEVICE_CREATE_VULKAN_REQUIRE_HARDWARE_ACCELERATION_BOOLEAN`:
  with only llvmpipe installed, `SDL_GPUSupportsShaderFormats` says yes and
  this says no (tried on SDL 3.4.14). It needs SDL 3.4, so Vulkan is greyed
  out on an older one. Direct3D 12's WARP is still to check. When the picked
  one fails to start, or fails during a game, d2d drops it, draws in software
  through SDL's ordinary renderer and logs why. Both give the same picture.
- **Perspective is the exception:** it's for the GPU renderers only. In
  software its row stays greyed and the view flat, as with game.exe's
  DirectDraw driver, and a GPU that fails to start falls back to that flat
  view.
- **One shader source for all three,** put through SDL's converter
  (SDL_shadercross) by whoever changes a shader. Its output is committed as
  text, so building d2d doesn't need it. Direct3D 12 and Metal need testers.

The default look stays DirectDraw's, exact blends included; the 3D drivers'
look is an option.

The order: the draw list, the GPU back end for today's look (its frames
equal to the CPU's), the hit silhouette and coloured light, then
perspective. Each step gets before and after pictures of the same scenes.

Pictures as regression tests, in two kinds:

- **CPU against GPU:** one draw list through both back ends, compared
  pixel by pixel. It needs no clock and no stored picture. Made-up lists
  need no game files, so CI can run them where it has a GPU API; lists
  from real scenes run where the game files are.
- **Before against after a change:** the scenario runner's screenshots
  (modding.md "Scenario runner"), so a scene is on the same tick each
  time. The pictures hold game art: they stay on the machine that made
  them, or in a pull request's body, never in git.

## Widescreen (done, opt-in)

The framebuffer is always 600 high and its width follows the window's
aspect (800–1400). The world draws on the wide buffer around its centre;
the HUD and panels draw unchanged on the canvas of its centre 800×600
(`Canvas::part`), and mouse x counts from that centre, so the UI's hit tests
are untouched. Not yet: panels anchored to the screen's edges, a wider
monster bar and chat, an edge-aware minimap.
