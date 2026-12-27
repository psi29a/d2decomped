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

## Unit marks (FUN_0045a860, FUN_00459bc0, FUN_0045a7f0, FUN_0045a760, FUN_0045a620)

For each unit of the walk: a player that is dead (FUN_00464820) shows only in
state 7, so a corpse shows and a dying player, you included, doesn't.
FUN_00459bc0 then picks whether it shows and in which of FUN_0045a620's
colours (automap.md's table holds; a dead monster means mode 0xc or +0xc4 bit
0x200000; a pet whose PetType isn't automap, or a stranger's, gets none).

The mark is at (client x / div - scroll x + 8, client y / div - scroll y - 8),
division toward zero, and shows when that lies in FUN_00457520's box: full map
x [-16, W], y [-16, H]; mini map x [box_x - 8, box_x + W/3], y [box_y,
box_y + H/3]. **On the mini map FUN_0045a7f0 then draws it 1 left and 5
down.** Names keep the spot before that move, centred, 10 above, in font 6:

| unit | name's text colour | when |
|---|---|---|
| player of your party, not you | 2 | Names and Party on |
| any other player, corpses (yours too) | 1 | Names and Party on |
| interacting NPC | 4 | Names on |
| bank (object 0x10b) | 0, and no mark | Names on (off: a mark in palette colour 0) |

Checked: `tools/emu/automap_marks.py`, 3000 cases of 21 unit kinds, both map
sizes, side panels, Party and Names, on and past the box's edges; and
`draw_automap`'s placement (`tests/test_automap_marks.cpp`, 80 full-map cases).

Not covered: the line's pixels (FUN_004f6380) and the font's; names' places in
d2d (no test draws them; by reading, panels.cpp centres them and puts them 10
above as game.exe does); the walk and its order (FUN_0045ac90: your own mark
is one of its units there, d2d draws it last); a party member out of the near
rooms (FUN_0045ab60); the shapeshift transform and the state 0x25 branch
(hooked off); d2d's picking of units and colours (session/view.cpp's, not
callable from a test: compared by reading only).

### Differs, not fixed

`apps/d2d/panels/panels.cpp`, `draw_automap`'s `mark` (held by an open pull
request). On 1500 cases of its own placement d2d differs on 1016
(2026-12-27), and on none with 1-3 (tried locally, then reverted; off-screen
pixels ignored):

1. Truncate, don't round: `int(std::lround((unit_x - unit_y) * 80)) / divisor`
   and the same for y. 1 px off otherwise.
2. The box above instead of the clip rectangle; marks just off the top or
   left, and round the mini map's edge.
3. Mini map: draw at (x - 1, y + 5), return the unmoved spot for the name.
   Every mini map mark is (1, -5) off, your own too.

By reading, `apps/d2d/session/view.cpp` (held):

4. `view.others` not of your party, and `view.corpses`, should carry their
   name in red text (colour 1) when Names and Party are on. d2d gives neither
   a name. Seen by any single player with a corpse: game.exe writes your name
   on it.
5. Your own mark should be left out while you are dying or dead (hidden by
   the death screen in practice).

## Writing the .ma file (FUN_004584c0, FUN_00458200)

As automap.md "Writing" has it, and **d2d agrees**. Checked:
`tools/emu/automap_save.py` and `save_automap` with `append_automap`
(`tests/test_automap_save.cpp`): 600 runs of up to five saves into one file
(60 frozen) agree on every byte: which saves write (none when every cell is
already saved), the head, the chain through a layer's records, the sizes and
each list's cells in (y, x, cel) order.

Not covered: the record's object-seed word (d2d draws it from the map seed,
game.exe holds the game's: the test swaps it in), the reading back
(FUN_00458750, automap_read_header.py has its header), picking the file
(automap_index.py), a file that can't be opened, and lists past 0x2000 bytes.

## Layer switch and leaving (FUN_00458d40, FUN_0045a5c0)

FUN_00458d40 finds the layer's map in the chain at DAT_007a5160 or makes one
(all zero, at the head); unless it is the current one it saves the current,
frees its trees, makes it current and loads it. FUN_0045a5c0 saves, frees the
trees, the loaded cel files and every map, and zeroes the globals.

Checked: `tools/emu/automap_layers.py`, 500 walks over layer ids, callees
hooked. d2d was compared by reading only (session/walk.cpp, setup.cpp): it
saves the layer it leaves but keeps each layer's cells in memory, loading a
layer's file the first time only, and drops them all on a new game. The same
cells show either way, except that with saving off d2d's maps survive a layer
change and game.exe has no such mode; a reloaded tree can also admit a later
cel at an occupied spot differently (the drop depends on the tree's shape), not
measured.

## A unit's icon cell (FUN_00457e80)

A list 2 cell {cel, client x / 10 + 1, client y / 10 - 3}, division toward
zero; any of the three past a signed word is an assert. **d2d agrees.**

Checked: `tools/emu/automap_icon.py`, 3000 cases (both signs, past the
limits), and `automap_icons` with one object (`tests/test_automap_icon.cpp`,
120 cases). Not covered: which units get an icon (FUN_00458dc0: the
conditions, the unit flags, the view's draw list), and a client px between
whole values (d2d rounds its float position first; game.exe holds an integer).

## The game's name and password (FUN_00459e90)

From the launch record at DAT_007a0438: nothing without a record, or with both
the name (+0x1f) and the address string (+0x37) empty; else "Game: " + name
when the name isn't empty, then "Password: " + password (+0x245) when that
isn't, in the right-aligned lines' place and colour. **d2d agrees** for what
it runs: single player and TCP/IP games have no name or password, and it draws
neither line.

Checked: `tools/emu/automap_lines.py --mutation-check`, the 16 combinations.
d2d isn't run (session/view.cpp pushes no such line).

## Loading the cel files (FUN_0045a2b0)

It frees the four handles held, then loads MaxiMap, Act2Map, Act4Map and,
in the expansion, ExTnMap; with the small map (DAT_007a5150 1) all four `S`
files, ExTnMapS **even in a classic game**. Each file's frame count goes to
DAT_007a5178.. (0 with no handle).

Checked: `tools/emu/automap_cel_files.py`, 96 states. d2d was compared by
reading (load.cpp): the same names; it loads both sizes at once, and ExTnMap
whenever the MPQs hold it. No visible difference found.
