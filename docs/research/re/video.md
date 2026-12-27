# Cinematics — game.exe 1.14d

Bink files in d2video.mpq / d2xvideo.mpq. d2d decodes them with ffmpeg
(binkvideo, binkaudio_rdft: 24 fps, 44.1 kHz stereo) through
`apps/d2d/frontend/video.hpp`. The file streams from the MPQ (`mpq::File`); the
D2 intro is 94 MB.

## Startup (`FUN_00435230`)

When videos are enabled (`FUN_004f9050`: the driver's cutscene mode,
slot +0x34, which the GDI driver doesn't have, so `-w` without `-3dfx` skips this;
video-drivers.md):
1. `Data\Local\Video\New_BLIZ640x480.bik`, then `BlizNorth640x480.bik`.
   The 640x240 versions play in "interlaced" video mode
   (`FUN_0040eb10`), which uses mode 2.
2. With no "Diablo II\Aux Battle.net" registry value (`FUN_0042fa40`,
   which then writes `216.148.246.34`, n = 0x22), with d2video.mpq:
   `%s\video\%s\d2intro%s.bik` (`FUN_00433640`, e.g.
   `ENG\d2intro640x292.bik`). So the D2 intro plays on the first run only.
3. Otherwise, for LoD (`FUN_00408f20`: d2exp.mpq is there), when the
   value's n has 0x10 set and 0x80 clear (`FUN_0042fab0`):
   `D2x_Intro_%s.bik` (`FUN_004334e0`, which then ORs 0x80 into n,
   0x4335e9). game.exe's own writes never leave n that way:
   `FUN_00482ca0` (a cinematic seen) writes 0x26 / 0x62 / 0x2a / 0xb2 /
   0x23 per level, Terror's End and Search for Baal both 0xb2. So the LoD
   intro plays at startup only after a writer outside game.exe (not
   traced) sets n. `tools/emu/aux_bnet_bits.py` checks all three
   functions over every n and the bytes they reach.
4. Then the frontend.

Playback goes through the renderer's vtable (`+0x38`,
`FUN_004f5d90(path, mode, …)`).

## Playback (`FUN_0050fdf0`, one frame `FUN_0050fd10`)

`_BinkSetSoundSystem(_BinkOpenDirectSound)`, then `_BinkOpen` on the file
handle (flags 0x800000, plus 0x30000000 / 0x10000000 / 0x40000000 for
modes 1 / 2 / 3). The loop runs while the last frame isn't done
(`DAT_00880c18`) or less than 500 ms have passed since it began
(`GetTickCount`), and no quit is pending (`DAT_007c9144`). With no window
message waiting, `_BinkWait` decides: 0 shows a frame (`_BinkDoFrame`,
`_BinkCopyToBuffer` into the locked surface, then `_BinkNextFrame`,
except on the last frame (Bink +0xc equal to +8), which sets
`DAT_00880c18` instead), otherwise `Sleep(1)`. Messages
0x201 / 0x204 / 0x207 (left / right / middle button down) and 0x102
(WM_CHAR) end the video; 0x12 (WM_QUIT) marks it done. The timing and the
sound's sync are binkw32's (`_BinkWait`), not game.exe's: d2d paces frames
by the wall clock against their pts and queues the audio as it decodes
(deviations.md approximation 17).

Other videos: `Act02start` / `Act03start` / `Act04start` / `Act04end` /
`D2x_Out_%s.bik` (act transitions and the LoD ending), plus the
Cinematics menu (`CinematicsSelection[EXP]` panels).

## d2d

- The startup sequence is the one above. "Seen" is kept in
  `<user dir>/cinematics_seen`; the byte game.exe would hold for it is
  `cinematics_bits` (apps/d2d/frontend/cinematics_rules.hpp), so the LoD
  intro doesn't play at startup.
- Frames: the 640x480 video mode is shown at 800x600, with the 640x292
  intros letterboxed at 800x365.
- Audio: an OpenAL streaming source (8 × 4096-frame buffers).
- Controls: a click or key skips the current video; Esc goes to the
  title.
- The cursor is hidden while a video plays.
- `--no-video` or `video = 0` in d2d.cfg turns the videos off.
- In game: S->C 0x61 {n} (`FUN_0053d940`) plays the client's cinematic n
  (table 0x721d9c) and goes back into the game, marking it seen. The
  server sends it the first time each act opens, while the client isn't
  busy (pcdata +0x4c, set to 1 with it, off on C->S 0x48): Warriv's caravan {2} and Meshif's
  boat {3} (`FUN_005467e0`), the hellgate from the Durance {4}
  (`FUN_00546ac0`), Tyrael's portal {5} (d2d's reading of `FUN_005b5880`, LoD: ACT04END,
  then D2X_INTRO; that function sets no +0x4c and sends no 0x61, town-npcs.md
  "A busy player"), the last portal {7} (`FUN_0058e740`). `FUN_005467e0`
  also has a {5} for Tyrael (0x16f) as a caravan, but the client's menu
  table (0x7253e0) gives him no travel entry. d2d's own quests and a host's
  0x61 both go through the player's `movie`, which the screen takes
  (`World::take_movie`): local co-op's players share it, a co-op partner's
  ending plays there and takes them alone out of the game, and a LAN joiner
  gets none yet (d2d's view has no movie).

## Cinematics menu (LoD: `FUN_00431600` → `FUN_004313d0`)

Built from frontend records by index (`FUN_0042f430(i)` = record
`0x708d10 + i*0x30`). Records use bottom-left y:

| record | what |
|---|---|
| 8 | title background |
| 0x3d | `FrontEnd\CinematicsSelectionEXP` panel: 2×2 frames, 326×427, at (237, 505) |
| 0x3e | text box, (262, 153) 272×35: "SELECT CINEMATICS" (0x13fa, `FUN_004fd060`) |
| 0x3f..0x45 | WideButtons at x 262, bottoms 181/224/268/310/353/396/439, strings 0x5525..0x552b |
| 0x46 | CANCEL (0x13ef), MediumButton at (334, 488) |

The seven entries, their strings (0x5525..0x552b) and handlers
(`0x434320..0x434560`):

| # | string | video |
|---|---|---|
| 1 | The Sister's Lament | d2intro |
| 2 | Desert Journey | Act02start |
| 3 | Mephisto's Jungle | Act03start |
| 4 | Enter Hell | Act04start |
| 5 | Terror's End | Act04end |
| 6 | Search for Baal | D2x_Intro |
| 7 | Destruction's End | D2x_Out |

The first N entries are enabled and the rest disabled (`FUN_004f96f0`).
N comes from the "Aux Battle.net" registry bits:

| bit | N |
|---|---|
| 0x01 (LoD ending seen) | 7 |
| 0x80 (LoD intro) | 6 |
| 0x10 | 5 |
| 0x08 | 4 |
| 0x40 | 3 |
| 0x04 | 2 |
| otherwise | 1 |

d2d applies the same chain to `cinematics_seen`. Choosing an entry
plays it and returns to the menu.
