# UI\automap.cpp: functions checked against game.exe

Functions d2d had ported with no oracle (issue #1271), run in tools/emu on
game.exe 1.14d and, where d2d has a function to call, diffed with it. Each
section names its oracle and what the check does not cover. The behaviour
itself is in automap.md; where this page and that one disagree, this page was
run on game.exe.

## The cel draws (FUN_00459440, called by FUN_00459700)

FUN_00459700 draws the layer's four trees in turn, each in order (y, x, cel).
FUN_00459440 takes a cel whose bottom-left anchor (x, y) is inside a region
(FUN_00459700 builds it: the screen, or in the mini map the box's third,
widened by a margin per cel file), and draws it clipped to the screen, or to
the mini map's box. A cel outside the region is not drawn, however much of it
would show.

| cel file | margin x, y | fade point (from the anchor) |
|---|---|---|
| 0 MaxiMap | 16, 32 (mini: 8, 16) | +8, +16 (mini: +4, +8) |
| 1 Act2Map | 160, 100 | +80, +50 |
| 2 Act4Map | 136, 90 | +68, +45 |
| 3 ExTnMap | 180, 170 | +90, +85 |

The fade (DAT_007a51a8), asked of FUN_004576c0 for each cel:
- 1, centre: MaxiMap on the full map only; the octagon of 150 is measured to
  the **fade point**, not the anchor.
- 1 on the mini map: FUN_004576c0 rewrites the option for good, to 0 (no fade)
  when DAT_007a51ac (the value last set this session) is not 0, else to 2
  (everything). DAT_007a51ac is 0 after a start: FUN_0045a4c0 loads the saved
  value into DAT_007a51a8 alone.
- 3, auto: by the player's **act** (unit +0x18, as FUN_00574cc0 reads it), not
  by town: acts 1 and 3 get mode 2 (mini: 1), acts 2, 4 and 5 are whole.

Checked: `tools/emu/automap_draw.py` and `draw_automap`
(`tests/test_automap_draw.cpp`, which builds apps/d2d/panels/panels.cpp):
3000 layers, both screen sizes, both map sizes, four fades, both side panels,
the left mini map, portraits, all four cel files. game.exe agrees with the
reading above on all of them. The frozen test holds 80 layers d2d agrees on
(fade none or everything, cells in tree order and clear of the edges).

Not covered: the DC6 draw itself (FUN_004f6510: its clipping, blend tables and
pixels), the cels' real sizes (stand-ins of automap.md's sizes), cells sharing
a place (the drop rule is `automap_tree.py`'s), and the scroll beyond what
`automap_scroll.py` checks.

### Differs, not fixed

`apps/d2d/panels/panels.cpp` is held by an open pull request. As it stands
d2d differs on 2171 of the 3000 cases (2026-12-27); with the five changes
below (tried locally, then reverted) it differs on none. All five are in
`draw_automap`:

1. **Order.** It draws a list's cells as added. Draw a copy sorted by
   (y, x, cel) (`std::stable_sort`). Visible wherever cels overlap, which
   neighbouring 16x32 cels do all over the map.
2. **Cull.** Replace the rectangle test against the clip box with the anchor
   test: full map `-mx <= x <= W + mx`, `-my <= bottom <= H - 40 + my`; mini
   `box_x - mx <= x <= W / 3 + box_x + mx`,
   `box_y - my <= bottom <= (H - 40) / 3 + box_y + my`, box_x = 0 on the left
   or W * 2 / 3, box_y = 0x4e, or on the left 0x60 with portraits else 0.
   Visible as cels d2d draws past the mini map's edge and, at the foot, under
   the HUD.
3. **Centre fade point.** Pass `mode_of` the anchor plus the table's fade point.
   Visible: the faded disc sits (8, 16) px off.
4. **Auto fade.** `in_town` must become "act 1 or act 3" (`Automap` in
   panels.hpp, set in session/view.cpp, both held). Very visible with Fade
   Automap on Auto: d2d fades only in town, game.exe everywhere in acts 1 and
   3 and nowhere in the other towns.
5. **Mini map with Centre fade.** d2d always takes Everything. game.exe takes
   no fade when the option was set this session, Everything when it came from
   the registry; `Automap` needs to know which, and the rewrite also stays
   when the map goes back to full size.
