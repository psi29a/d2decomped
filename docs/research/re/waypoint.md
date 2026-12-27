# Waypoint panel

game.exe FUN_0049c9c0 draws it; FUN_0049c580 loads the art (ui\menu\
waygatebackground, waygatetabs or expwaygatetabs, waygateicons into
0x7bf071/75/79). Numbers below are at 800x600: game.exe adds
0x7a2858 = 80 to x and subtracts 0x7a285c = −60 from y.

## Layout

- **Background**: 4 frames, 2×2, bottoms at 316 and 510 (the left-panel
  spot, top 60).
- **Act tabs**, bottom 94:
  - expansion: 5 tabs at x 80 + {3, 67, 129, 191, 253}; hit x−80 / 64;
  - classic: 4 tabs at x 80 + {3, 81, 159, 237}; hit x−80 / 80;
  - hits only for y ≤ 90 (FUN_0049c490);
  - frame 2i when active, 2i+1 otherwise;
  - a tab is drawn only once its act is open: quest 7, 15, 23 or 26
    done (bit 0, FUN_0065c310).
- **Rows**: up to 9, from the table at 0x7224e8 (6 ints each: icon x,
  icon bottom, text x, text baseline, hit x, hit top):

  | row | icon bottom | text baseline | hit top |
  |-----|-------------|---------------|---------|
  | 0   | 89          | 84            | 60      |
  | 1   | 125         | 119           | 96      |
  | 2   | 161         | 154           | 132     |
  | 3   | 197         | 189           | 168     |
  | 4   | 234         | 224           | 205     |
  | 5   | 270         | 259           | 241     |
  | 6   | 306         | 294           | 277     |
  | 7   | 342         | 329           | 313     |
  | 8   | 378         | 364           | 349     |

  Icon x = 17, text x = 80, hit x = 17 (all +80; y +60).
  - Icon frames: 0 for the level you're in; 3 activated, 4 hovered;
    none when not activated.
  - Name: Levels.txt LevelName in font16. Colour 5 (grey) when not
    activated, 3 (blue) when hovered or the current level, else white.
  - Hover and click (FUN_0049c510): activated rows only, x in
    (17, 297), y in (top, top + 30).
- **Title**: font16, centred at x 160, baseline 48.
  - "Choose your destination" (0xf96) when another waypoint is
    activated (0x7bf08e);
  - otherwise "No Other Waypoints Activated" (0xf97).
- **Cancel**: buysellbtn frame 10 (11 pressed) at 0x111, bottom 0x1a1.
  Hovering (0x111..0x135, 0x183..0x1a5) shows "Cancel" (0x1022).

## Clicks (`FUN_0049d160` press, `FUN_0049d010` release), traced 2026-12-26

Both mouse buttons run the same two handlers (waypoint-panel-key-close.md's
table). `tools/emu/waypoint_clicks.py --mutation-check` runs them for real, with
the hit tests, the tab clamp and the row list. **Not ported:** the last column is what
d2d does today.

| Click | game.exe | d2d (`Session` update.cpp, `waypoint_tab_at`, `waypoint_row_at`) |
|---|---|---|
| a row | Sounds.txt 4 (cursor_button_click) on the press; let go on the same row it sends 0x49, shuts the panel and plays Sounds.txt 0x8b7 (player_townportal_enter). Let go anywhere else: nothing | travels on the press, no sound |
| the row of the level you're in | not a row (`FUN_0049c7f0` leaves it off): nothing | sends 0x49 and shuts the panel |
| Cancel | Sounds.txt 4 on the press; shuts when let go on it, if the press was on it too | shuts on any release over it, no sound |
| another act's tab | on the press, Sounds.txt 6 (cursor_switch) | no sound |
| the tab of an act not open yet | the clamp `FUN_0049c760`: down to the first act whose quest records are done (7, 15, 23, and 28 for act 5, checked from the tab down) | nothing |
| act 5's tab once Diablo is dead (26, so the tab is drawn) but Harrogath not reached (28) | act 4's list | act 5's list |
| x past W / 2, or y past H - 0x31 | sends 0x49 with level 0 and shuts the panel; the message is left, so the click goes on to the world | the panel stays up |

The tab test has no lower bound on x or y (`FUN_0049c490`: y <= 0x1e, x <= 0x140,
signed), so a click on the border left of the tabs, or over them, picks a tab too.

## Data

- Levels.txt: the `Waypoint` column is the index (0..38), `Act` the tab,
  `LevelName` the string key; rows are sorted by index within each act.
- d2s: `WS` at 0x279 + 6 bytes, then 24 bytes per difficulty (`02 01` +
  the activated bitfield at 0x283 + 24·d, LSB first).
- Waypoint objects: objects.txt OperateFn 23.

## d2d

- Touching a waypoint activates its level's bit (and the town's, index 0).
  Outside the towns it starts dark (InitFn 17): the first touch lights it
  (mode OP → ON) without the panel, the next opens it (FUN_00584e30).
- Tabs switch acts; Cancel or Esc closes the panel. An activated row sends
  C→S 0x49 {object, level}; the server refuses it within 10 s of the
  player's last hostile declaration (player data +0x160, set only by
  FUN_0055b720; never in single player; `World::toggle_hostility` calls
  `Player::declare_hostile`, and `World::apply(cmd::Waypoint)` tests
  `rules::waypoint_refused` before the target and cues `Fight::impossible`
  for `FUN_00553380` event `0x13` at `0x54c61c`), or silently for the
  current level or an inactive waypoint, else arrives at
  the destination waypoint's tile + 3 subtiles (≈ +0.6 cells), nearest free
  spot, and lights that waypoint if it's dark (docs/research/re/act1-end.md §3).
- The bits save with the character (d2s 0x283 + difficulty·24).
- Another act's row (Lut Gholein from Act 1's waypoints and back) arrives
  like any other; the arrival sets the save's act (`World::arrive`). The
  act change (`FUN_0053aec0` → `FUN_0053acc0`) puts the client in state 5
  (`FUN_005386d0`) and sends S→C 0x05 (unload) and 0x03 (load act); the
  flush sends nothing else to it till `FUN_0052d440` sends 0x04 once the
  arrival's rooms are up (`FUN_0061a460`), state 4 again. The client's 0x05
  clears `0x7a061c` (no game frame: `FUN_0044efa0` skips `FUN_00481600`) and
  sets `0x7a0624`; its 0x03 (`FUN_0044e100`) builds the act behind the
  loading screen (`FUN_004565e0`); its 0x04 (0x45c9a3) sets `0x7a061c`
  back. d2d builds the rooms in the arrival's frame (`rooms_up`), so the
  View goes on; the client draws the loading screen's first frame for that
  frame and sends no command (`ClientSession::act_loading`). The
  panel opens on the player's act's tab. Act 2's levels all build in play
  (the desert 41–46, the mazes 47–73, the Arcane Sanctuary 74); its other
  waypoints work as Act 1's, but none past Lut Gholein has been checked
  live yet.
