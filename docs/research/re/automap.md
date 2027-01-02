# Automap — game.exe 1.14d (`UI\automap.cpp`)

## AutoMap.txt (`FUN_0061fcf0`)

Each row:

    LevelName, TileName, Style, StartSequence, EndSequence, Type1..4 / Cel1..4

- `LevelName` indexes game.exe's level-type names at `0x6e7d50`
  (16-byte strings): 0 "None", 1 "1 Town", 2 "1 Wilderness", …,
  35 "5 Lava". These match LvlTypes ids; `FUN_0061fc10` does the lookup.
- `TileName` indexes the orientation names at `0x6e7f90` (8-byte
  strings): 0 fl, 1 wl, 2 wr, 3 wtlr, 4 wtll, 5 wtr, 6 wbl, 7 wbr,
  8 wld, 9 wrd, 10 wle, 11 wre, 12 co, 13 sh, 14 tr, 15 rf, 16 ld,
  17 rd, 18 fd, 19 fi (`FUN_0061fc80`).
- Records are 32 bytes:

      int level_type | int orientation | u8 main (0xff any) | u8 sub_lo | u8 sub_hi | u8 | int cel[4] | int n_cels

## Adding cells

`FUN_0061fff0(level_type, orientation, main, sub)` takes the first record
of the level type's run (`0x96c8d0` / `0x96c8d4`: first, past last) whose
orientation is it, main index 0xff or it, and sub range (low 0xff, or
low ≤ sub ≤ high) holds it, and returns `cel[rand(n_cels)]`
(`FUN_0045c3e0`); -1 when none (level type 0 included), with no draw.
The loader (`FUN_0061fcf0`) counts n up to the first cel of -1; a row
with none is fatal (0x50d).

The draw is on the automap's own seed: `0x744504` points at `0x96c8c8`,
which `FUN_0061fcf0` sets to {0, 0x29a} (`FUN_00650e30`, `FUN_00650e40`)
as AutoMap.txt loads with the other tables (`FUN_00619300`). Nothing else
reads `0x744504` and nothing resets it, so the picks are one sequence,
a step for each lookup that finds a record, in the order the tiles are
looked up. (When the table load runs, once or each game, isn't traced: it
is reached through an indirect call.)

`FUN_00457cf0` adds one cell per tile, once: it sets the tile's flag
0x40000 first, then looks the cel up, so a tile is looked up once whether
a record matches or not:
- The tile's level coordinates go through `FUN_00643310`:
  `x = (tx - ty) * 80`, `y = (tx + ty) * 40` (world pixels).
- Both are divided by 10.
- Lower walls (orientation > 15) get y + 24.
- The cell stores `{cel, x, y}`.

The lookup is by the tile's DT1 header (the room tile's +0x18):
orientation `+0x14` (`FUN_00604b60`), main index `+0x18`
(`FUN_00604b90`), sub index `+0x1c` (`FUN_00604c50`); the level type is
the level def's `+0x34` (`FUN_00642750`). The "lower wall" test reads the
room tile's own orientation (`+0x1c`).

That header is whatever the room's walk picked, which may not be the
word's own. Every floor and wall word gets a room tile: `FUN_0066e620`
picks with `FUN_0066d820`, then adds it (`FUN_0066dc50`, floors
`FUN_0066def0`) whatever came back. `FUN_0066d820` searches the room's
DT1s (room `+0x68`, `FUN_00604ae0`) for the word's (orientation, style
bits 20..25, sequence bits 8..15). When nothing matches it takes the
(10, 0, 0) tile instead, and dies with error 0x73 if that is missing too.
So a word with no tile of its own is looked up as (10, 0, 0).

`FUN_00458f40(room, all, layer)` runs it over the room's floors
(`FUN_00619660`), then its walls (`FUN_006196a0`), skipping tiles with
flag 8 (hidden). Unless `all` (or `DAT_007a51a0`) is set, only tiles
with flag 0x20000 count.

Flag 0x20000 is "drawn on screen". The tile draws set it, each tile
by its own draw, so a cell's floors and walls come in apart:
- floors (`FUN_004de730` -> `FUN_004de410` -> `FUN_004dde80`) and roofs
  (`FUN_004dea70`): when the draw's spot (screen x = tile px x + 0x50 -
  view x, y = tile px y - 0x50 - view y, less a roof's height: the
  buffer's top left) is inside the view's box, view `+0x14..+0x20`.
  `FUN_00476000` sets it to `{-0x50, -0x50, W + 0x50, H - 0x2f}` (W, H:
  `0x71146c`, `0x711470`); the 3D modes (`FUN_004f51d0` != 0) take 0x2d
  more off the left and 0x1e off the top, 0x1e onto the right.
- walls and lower walls (`FUN_004df1c0`, `FUN_004dedf0`; `FUN_004df1c0` draws the
  view's grid slots in memory order, row by row, each its walls chain (+0x14) then its
  units chain (+0x18); `FUN_004dd7c0` puts a wall in its own cell's slot, its record's
  px (`FUN_0066dde0`: `FUN_00643310` of (x, y + 1), y + 0x28) one row up, and a unit in
  the slot of the cell it stands in; d2d: `world_view.cpp`'s wall pass,
  `rules::wall_slot`, `test_automap_scroll`): when the
  driver's wall draw (`+0xa0`, DirectDraw / GDI `FUN_005130a0`) drew a
  block: a 32 px block whose top left is in x `[-0x20, W)`, y
  `(-0x21, H + 0x20)` (`0x7c9138`, `0x7c913c`: the draw buffer's W
  and H). A side panel open takes its half: right (`FUN_0045ae90` 1)
  x `< W - W/2`, left (2) x `>= W/2 - 0x20`.

So the map only ever gets tiles that have been on screen. Callers:
- `FUN_00459020`, each client frame (from `FUN_0044c790`), once the
  player has moved 80 client px since the last reveal: on
  `FUN_00620650` / `FUN_006206b0` (the path's screen x, y, +8 / +0xc), the
  larger axis twice plus the smaller, halved, past 0x4f. The last spot
  (`0x7a51fc` / `0x7a51f4`) starts at (0, 0), so a game's first frame
  reveals. Then the player's room (`FUN_004646a0`) and its near list
  (`FUN_00619790`, itself included), each whose level's Levels.txt Layer
  (`FUN_0061e470` +8) is the player's room's, `all` = 0, in the list's
  order. Tiles drawn in between keep the flag, so they come in at the
  next one. While `0x7a51a4` is set it counts down instead and nothing
  comes in, the last spot kept: `FUN_00459140` sets it to 2, its one
  caller `FUN_004654c0` (at 0x465692), the unit's hard teleport, once the
  unit is placed. That runs for any unit (a player not in mode 0 / 0x11,
  a monster not in 0 / 0xc) from S->C 0x15's reassign (`FUN_0045d160`),
  `FUN_00460f10` and `FUN_004c8b80`. So the two client game frames after
  a teleport (warps, waypoints and portals come as 0x15, net-packets.md)
  take nothing in, and the third measures from where the last reveal
  was.
- `FUN_00459150`, the DRLG room callback (act `+0x454`, set in
  `FUN_0044e100`): the whole room, `all` = 1. `FUN_00668100`, a preset
  level coming up: for levels 0x28, 0x67, 0x6d the miniature (below);
  any other whose LvlPrest row has AutoMap (row +0x30; the loader
  `FUN_0061ebb0` puts AutoMap, Scan, Pops, PopPad at +0x30..+0x3c) has
  every room of its list (newest first) brought up and passed to it. In
  1.14d only the five towns set AutoMap, so the Rogue Encampment and the
  Kurast Docks come in whole; Lut Gholein, the Pandemonium Fortress and
  Harrogath get their miniature instead.

Cel files (`FUN_0045a2b0`; a layer's cel file is its `+4`):

| File | DC6 | Cels | Used by |
|---|---|---|---|
| 0 | `UI\AutoMap\MaxiMap` (`0x7a5168`) | 1499 of 16×32 | every act's tiles and icons: lists 0..2 |
| 1 | `Act2Map` (`0x7a516c`) | 40 of 160×100 | Lut Gholein's miniature, list 3 |
| 2 | `Act4Map` (`0x7a5170`) | 4 of 136×90 | the Pandemonium Fortress's |
| 3 | `ExTnMap` (`0x7a5174`) | 6 of 180×170 | Harrogath's (LoD only) |

The `…S` versions, half the size, are used when the automap-size option
is "small" (`DAT_007a5150` = 1, divisor 20 instead of 10). The counts
are at `0x7a5178..0x7a5184` (the saved files' cut, below).

## Town miniatures (`FUN_004591a0`)

Lut Gholein, the Pandemonium Fortress and Harrogath show on the map as
a picture. AutoMap.txt gives Lut Gholein ("2 Town") only 27 rows, all
scattered rock floors (cels 257..259), with no walls or buildings.

**When.** `FUN_0044e100` hands `FUN_004591a0` to the DRLG
(`FUN_006194a0` → `FUN_00642da0`, drlg `+0x488`), beside the room
callback `FUN_00459150` (`+0x454`). `FUN_00668100`, as a preset level
comes up, calls it for levels 0x28, 0x67 and 0x6d with:
- the level id;
- the preset's file (`+4`): Lut Gholein's 1 LutW / 2 LutN
  (`FUN_006772c0`);
- the level's middle in act tiles: x + w / 2, y + h / 2 (`+0x1c` /
  `+0x24`, `+0x20` / `+0x28`).

**What.** It switches to the level's layer (`FUN_00458d40`), sets the
layer's cel file, and adds a grid of cells to list 3:

| Level | Cel file | Grid | Step (x, y) | Offset (x, y) | First cel |
|---|---|---|---|---|---|
| 0x28 Lut Gholein | 1 | 5 × 4 | 160, 100 | 0x35, -0x51 | 0 with file 1, else 20 |
| 0x67 the Pandemonium Fortress | 2 | 2 × 2 | 136, 90 | -3, -0x32 | 0 |
| 0x6d Harrogath | 3 | 3 × 2 | 180, 170 | -0x14, -0x9b | 0 |

- The middle goes to client px (`FUN_00643310`: (x − y)·80,
  (x + y)·80 >> 1) and over 10.
- The grid's top left is (middle x − (step x · columns / 2 + offset x),
  middle y − step y · rows / 2 − offset y). Cels run left to right,
  then down, one step apart.
- Lut Gholein skips the cels listed at `0x6d6608` (0, 10, 15, 16, 19,
  20, 25, 30, 35, 36, 39; -1 ends it), keeping their places: the
  pictures' blank corners.
- Then it switches back to the layer it was on.

**Drawing.** `FUN_00459700`'s fourth pass draws list 3 (layer `+0x14`)
from the layer's cel file, at the same scroll and divisor as the other
lists. Each file's clip is widened by its cel size.

`FUN_00459440`'s centre fade (option 1) applies only when the cel file
is `MaxiMap` (`*param_2 == 0x7a5168`, the full map). So a miniature is
never faded by it. The "everything" and "auto" fades apply to every
file.

## Drawing (`FUN_00459700` → `FUN_00459440`, four passes)

- The scroll (`0x7a5198`, `0x7a519c`) starts from the view's top left,
  not the player: `FUN_0045b440` sets `0x7a520c` = player client x - W/2
  and `0x7a5208` = client y - H/2 + 16. Then
  - x = `0x7a520c` / div - `0x7a5220` / 2 - shift + 0x28 + `0x7a5188`;
  - y = `0x7a5208` / div - `0x7a521c` / 2 + 0xf + `0x7a518c`.
  - `0x7a5220` = W and `0x7a521c` = H - 40 (`FUN_0044ba20`, at the
    resolution change).
  - `0x7a5188` / `0x7a518c` are 0 full size; mini, W/3 - box x - 16 and
    H/3 - box y - 16 (`FUN_00457640`, the box from `FUN_00457520`).
  - shift is -W/4 / +W/4 with a side panel open (`FUN_0045ae90` 1 / 2),
    full size only.
- So the player's cell lands on their feet, (400, 294) at 800 x 600; mini
  at (663, 174), about the box's middle. `tools/emu/automap_scroll.py`
  runs these three on 96 cases; `rules::automap_scroll` matches all
  (test_automap_scroll).
- `screen = cell * 10 / div - scroll`, drawn via `FUN_004f6510` (DC6,
  bottom-left anchoring), clipped to the screen (or to the small map's
  box). A cel is drawn only when that anchor is in a region per cel file,
  and each list in order (y, x, cel): automap-verified.md "The cel draws".
- Cells within ~150 px of the centre use fade draw modes 0/1/2 (the
  "AutoMapFade" option). The centre is (`0x7a5220` / 2, `0x7a521c` / 2),
  y 280 at 800 x 600. The distance is to the anchor plus a point per cel
  file, +8, +16 for MaxiMap (automap-verified.md).

## Unit marks (`FUN_0045a860` → `FUN_0045a7f0`)

The mark is a 13-point polyline at `0x6d6638`:

    (0,-1) (2,-2) (4,-1) (2,0) (4,1) (2,2) (0,1) (-2,2) (-4,1) (-2,0) (-4,-1) (-2,-2) (0,-1)

It is drawn doubled, as lines at `(px/div - scroll_x + 8, py/div -
scroll_y - 8)`.

Colours come from `FUN_004fb180(r, g, b)`, a nearest-palette search
(the same call makes the stamina bar's (f4, c0, 4c) gold and the
portraits' (0, 80, 0) green). A playtest's 1.14d screenshots show your
own mark blue and the merc's teal, so the arguments are (R, G, B); an
earlier reading as (B, G, R) drew you red.

| who | global | colour |
|---|---|---|
| you | `0x7a51b0` | blue |
| party | `0x7a51b3` | green |
| other players | `0x7a51b1` | red |

`FUN_00459bc0` picks the colour and decides whether the unit shows.
Your own mark sits next to the campfire and stash miniatures in the
town map, which confirms the (40, 15) scroll offsets.

### Which units get a mark (`FUN_0045ac90` → `FUN_0045a860` → `FUN_00459bc0`)

`FUN_0045ac90` walks the units of the player's room and its near list
(`FUN_00619790`), then (Party on) the party's members wherever they are
(`FUN_0045ab60`). `FUN_00459bc0` decides whether a unit shows and in
which colour; the colours are made once (`0x7a51b0..b9`, by
`FUN_004fb180(R, G, B)`):

| unit | when | colour (R, G, B) |
|---|---|---|
| player, you | | blue (0, 0, ff) `0x7a51b0` |
| player, your party | Party on | green (0, ff, 0) `0x7a51b3` |
| player, anyone else | | red (ff, 0, 0) `0x7a51b1` |
| player in mode 0x11 (a corpse) | its inventory's owner (`FUN_0063d450(+0x60)`) is itself | magenta (ff, 0, ff) `0x7a51b2` |
| monster, a pet (`FUN_00478d90`: the client's pet list `0x7bb5bc`, PetType automap) | ours | teal (44, 70, 74) `0x7a51b4` |
| monster, a party member's pet | Party on | green (48, a0, 34) `0x7a51b5` |
| monster with MonStats flag 9 (interact) | not 0x219..0x21b (the Ancient statues) | white (f4, f4, f4) `0x7a51b6` |
| object 0x3b (town portal) | | yellow (f4, f4, 0) `0x7a51b8` |
| object 0x3c (red portal) | not on levels 0x6f, 0x70, 0x75, 0x7d..0x7f | yellow |
| object 0x10b (the bank) | Names on | its name, no mark |

A dead monster (mode 0xc) or one with flag 0x200000 (+0xc4) gets none.
An interacting NPC's name (Names on) goes in Font6, colour 4 (gold),
centred, 10 above the mark (`FUN_00464a60`). A monster morphed to a
player's look (`FUN_00645270`, States.txt gfxtype) is judged as one.

### The top right (`FUN_0045ad60`)

With the map open, Font16 (`FUN_00502ef0(1)`), colour 4, right-aligned
16 px in from the screen's right edge, baselines from 0x18 down every 0x10:

1. the game's name and password (`FUN_00459e90`): string 0x1055
   ("Game: ") + config +0x1f, then 0x1056 ("Password: ") + config +0x245
   (`DAT_007a0438`; `FUN_0044b7c0` / `FUN_0044b7f0`, each only when not
   empty; with no name and an empty +0x37 neither). Only the Battle.net
   front end writes those two (`FUN_0043fe40`, `FUN_0043ffa0`); the front
   end's start clears them (`FUN_004359d0`), so a TCP/IP game (types 8 /
   9, net-join.md) and single player show neither line;
2. the level's name (`FUN_0045a050`: `FUN_00453e70` of the level id);
3. "v 1.14d" (`FUN_0045a0a0`: "v %d.%d%c", 1, 0xe, 'd');
4. on Nightmare / Hell, string 0x1057 ("Difficulty: %s") of 0x1423
   ("Nightmare") / 0x1422 ("Hell") (`FUN_0045a190`);
5. for game types 6 and 8 (hosting), the host's own IP address
   (`FUN_0045a120`: `FUN_0040df60`, the same lookup that fills config
   +0x37 at the Host Game button, net-join.md "Game types");
6. on an expansion game, 0x58ca ("EXPANSION") (`FUN_00459ff0`).

`tools/emu/automap_lines.py` runs `FUN_00459ff0`, `FUN_0045a0a0` and
`FUN_0045a190` and checks the above: each draws one line at
`DAT_007a51bc` (then +0x10) in colour 4, its x the screen's width
(`DAT_007a5220`) less the measured text width (`FUN_00501820`, which leaves
the three pushed arguments for the draw `FUN_00502320`, `ret 0xc`) less 0x10;
`FUN_0045a190` draws nothing for difficulty 0 and for 1 / 2 formats 0x1057
with 0x1423 / 0x1422 (`FUN_00526800` its lengths, 299 or more is the assert
at 0xb2a). The string table, the difficulty read and the two text calls are
stubbed; d2d's lines (`session/view.cpp`) agree. `tools/emu/automap_hud_helpers.py
--exe /path/to/Game.exe --mutation-check` checks `FUN_0044b7c0`, `FUN_0044b7f0`,
`FUN_00453e70`, `FUN_00459150`, `FUN_0045a050` and `FUN_0045a120` on synthetic
state with callees hooked (20 cases, 14 mutations; no d2d parity claim).

## Saved maps (`Name.map`, `Name.ma0`..`ma3`)

The automap is kept beside the save, per map seed, not per difficulty.
All file I/O goes through thin Win32 wrappers: `FUN_00406960` CreateFileA,
`FUN_00406990` DeleteFileA, `FUN_004069a0` CloseHandle, `FUN_004069b0`
ReadFile, `FUN_004069d0` WriteFile, `FUN_004069f0` SetFilePointer.

### Picking the file (`FUN_00457f40`)

- Directory: the save path (`FUN_00407050`, registry "NewSavePath" /
  "Save Path"). If `DAT_007a0500` (a subdirectory) is set, it tries
  `<save>\<sub>\` first (made with `FUN_00406a10`) and falls back to
  the save dir. The name is `DAT_007a05c4`, the character's.
- `"%s%s.map"` (`0x6d6710`) opened read/write, OPEN_ALWAYS. It's 24 bytes:

      u32 version (12) | u32 next | u32 seed[4]

- If 24 bytes came back and version is 12:
  - the map seed (`*DAT_007a0638`, game +0x7c from the 0x03 load-act
    packet; `FUN_0044e100` stores it) is looked for in `seed[]`. Found at
    i: slot i, the file isn't touched.
  - Not found: slot = next, `next = (next + 1) % 4` (signed), `seed[slot]`
    = seed, `"%s%s.ma%d"` (`0x6d6704`) of the slot is deleted, the 24
    bytes written back at 0.
- Otherwise: version 12, next 1, `seed[0]` = seed (seed[1..3] keep what
  was read), all four `.ma0..3` deleted, slot 0.
- `.ma<slot>` is opened read/write, OPEN_ALWAYS, and its handle returned.

Run on game.exe by `tools/emu/automap_index.py` (400 scripted file systems: the subfolder fallback, found / not found / reset, `next` 0..3, 4, 5, 6 and negative; bugs.md #40).

So the last four seeds keep their maps. A character keeps its seed game
after game (drlg.md), so the map stays until the seed changes.

### The .ma file

    u32 head[100]            // by layer: offset of its first record, 0 none
    records...               // appended

A record:

    u32 next                 // offset of the layer's next record, 0 last
    u32 layer
    u32 cel_file             // the layer's +4: 0 the act's cels, 1..3 a town miniature's
    u32 object_seed          // game +0x80 (DAT_007a0638[1])
    u32 bytes[4]             // byte counts of the four lists
    u16 cel, x, y ...        // list 0, then 1, 2, 3

The layer is the level's Levels.txt Layer (level def +8, via
`FUN_0061e470`). A layer's map (`FUN_00458cf0`/`FUN_00458d40`, 0x1c
bytes: id, cel file, four cell trees, next) holds four AVL trees of 0x14-
byte cells (`FUN_00457c30`): `+0` saved flag, `+4` s16 cel, `+6` s16 x,
`+8` s16 y, `+0xa` balance, `+0xc`/`+0x10` children. The lists:

| list | layer + | added by | what |
|---|---|---|---|
| 0 | 0x8 | `FUN_00458f40` → `FUN_00457cf0` over the room's floors (`FUN_00619660`) | floor cells |
| 1 | 0xc | the same over its walls (`FUN_006196a0`) | wall cells |
| 2 | 0x10 | `FUN_00458dc0` → `FUN_00457e80` | units' icons: objects with an Objects.txt automap cel (`+0x1bc`; 0x10b, 0x16e, 0x192 have conditions), monsters with one at their MonStats2 row's `+0x118` (via MonStats `+0x18`) |
| 3 | 0x14 | `FUN_004591a0` | the town miniatures: level 0x28 (cel file 1), 0x67 (2), 0x6d (3) |

Checked against game.exe's own code by `tools/emu/automap_tree.py`
(`tests/test_automap_tree.cpp`, 600 random runs of inserts over the four
trees, the in-order walks compared). The oracle ran `FUN_00457c30` (a cell
from the chunk pool: 0x2804 bytes, 0x200 cells each, chained at +0x2800, so
`DAT_007a515c` counts the cells made, dropped ones too), `FUN_00457b00`,
`FUN_00458470` (the walk, at `DAT_007a5154`) and `FUN_00458440` (its count
of flag-0 cells, 6 bytes each, equal to the bytes the walk wrote),
`FUN_00458680` (one free per chunk, the pool, the count and the layer's four
trees zeroed) and `FUN_00458cf0` (a layer's map: id, zeros, `+0x18` the
previous head `DAT_007a5160`). After `FUN_0045a4c0` the group table at
0x7a3150 is the 0x711258 pairs and -1 elsewhere (0x800 entries), and the
options it reads from the registry default to AutoMapFade 0, Centers 1,
Party 1, Party Names 1, Left 1 (`FUN_0045a2b0`, the miniature cel loader,
stubbed: not traced here).
Before this d2d dropped a cel against the cells at its (x, y); in 22 of 600
runs game.exe kept one that d2d dropped, since the tree meets only the cells
on its search path (run 0 of `tests/automap_tree_cases.inc`: list 0 keeps
cel 169, group 10, at (-1, -1) beside a 120 and a 121).

`FUN_00457b00` inserts by y, then x; at the same (x, y) a cel whose
group (`DAT_007a3150`, filled by `FUN_0045a4c0` from the {cel, group}
pairs at `0x711258..0x7113e0`) is -1 or the same as the cell there is
dropped, otherwise the cel decides.

**Writing** (`FUN_004584c0` → `FUN_00458200`):
- Only cells with flag 0 (added since the layer was loaded) go out:
  `FUN_00458440` counts 6 bytes each, `FUN_00458470` copies cel, x, y in
  order (in-order walk: y, x, cel). With all four lists empty the file
  isn't opened.
- The 400-byte head is read; short, it's zeroed and written.
- The record's offset is the file size. head[layer] is set to it, or the
  layer's chain is walked to its last record, whose `next` gets it.
- head written at 0, then the record at the end.

**Reading** (`FUN_00458750`):
- head short: nothing. Otherwise from head[layer] along `next`:
  - each 32-byte record header is zeroed, then read as eight unchecked
    4-byte words; EOF leaves any missing trailing words zero, so a header
    cut after `cel_file` still applies that value and ends at its zero `next`;
  - a record of another layer cuts the chain (`FUN_004586e0`: the previous
    record's next, or head[layer], set to 0) and stops;
  - list 2 is read only if the record's object seed is the game's (game
    +0x80, `FUN_00546c60`'s draw); else skipped;
  - a cel at or past its cel file's count (`DAT_007a5178[0]`, list 3:
    `[cel_file]`) cuts the chain at that record;
  - a short read is fatal;
  - each cell goes in its tree with flag 1.

**When:**
- `FUN_00458d40` (switching to a layer): save the current one, free its
  trees (`FUN_00458680`), load the new one. Revealing a room of another
  layer (`FUN_00459150`, the DRLG room callback set up in `FUN_0044e100`)
  switches there and back.
- `FUN_0045a5c0`, from leaving the game (`FUN_00456d80`): save, free.

## d2d

- Tab toggles the automap.
- What render_world drew last frame (`g_drawn`, with the level it
  drew) is marked drawn, as game.exe's flag 0x20000, tile by tile (each
  `DrawnCell` names its pick or DS1 layer cell): a floor or roof by the
  view box, a wall by its DT1 blocks (`dt1::Tile::blocks`) with the side
  panel's half, each above (`automap_mark`). W is the screen's width, as
  game.exe's box takes `0x71146c`: a wider screen marks more there too.
- The reveal is `automap_reveal.cpp` (`AutomapReveal` on the Town: its
  state outlives a layer's `Automap`): `automap_step` each frame
  (`rules::automap_moved`, test_automap_step), over `game::automap_rooms`
  (the near list d2d's rooms already use) on the player's Layer, each
  room by `automap_room`: its floors, then its walls, in its lists'
  order, the drawn ones not hidden, each once (keyed by level, room, list
  and place, so a shared edge tile is looked up by both rooms, as
  game.exe's), the cel by `automap_cel` on `AutomapReveal::seed`
  (`rules::Rng`, {0, 666} for the process).
- A generated level's lists are `Level::room_tiles`, kept as `lay_tiles`
  lays the picks (the DT1 tiles game.exe's rooms take, in their order), by
  their DT1 header like `FUN_00457cf0`. A maze level's (caves, crypts,
  Jail, Cathedral, Catacombs) DS1 is blank, so reading the DS1 left
  their maps empty.
- A preset level (the towns) has its 8x8 rooms walked by
  `game::preset_rooms` (`level_room_tiles` on the town's preset, as
  `camp_rooms` lays the camp beside the Blood Moor). Each tile is picked
  from the preset's Dt1Mask files (`GameData::prest_automap_dt1s`, the
  level's LvlTypes row, loaded with the act's tables) by `pick_tile`, as
  `FUN_0066d820`, on the room's DRLG seed (`generate_preset`, as the camp
  draws: `test_preset_room_seeds`), and the automap reads the picked
  tile's header. In
  1.14d every floor and wall word of the camp has a tile of its own, so
  none falls back to (10, 0, 0) (`test_preset_room_picks`).
  `automap_whole` brings the Rogue Encampment and the Kurast Docks in
  whole once a game
  (`GameData::prest_automap`, LvlPrest AutoMap). Both are DrlgType 2 in
  Levels.txt; d2d grows the Docks with the jungle, so its rooms are the
  generated ones.
- `automap_step` runs `rules::automap_frame` once per 40 ms game frame;
  the player's own teleports (the host's reassign, `ev::LevelChanged`,
  `ev::Reassigned`, each beside `rain.reassign`) call
  `rules::automap_pause`.
- Not ported: another unit's teleport pausing it (d2d's client hears only
  its own player's). Before 2026-11
  d2d revealed each frame what was drawn, with a tile hash for the cel.
- Your own mark is drawn, but not while dying or dead (a local co-op
  ghost, d2d's own, keeps its mark).
- The options (Options → Automap, the key config's automap functions;
  kept in d2d.cfg `automap_*` as game.exe keeps them in the registry):
  - Mini (`DAT_007a5150`): divisor 20 and `MaxiMapS`. The map is in a
    third of the screen's corner (`FUN_00457520`): top right at
    (W·2/3, 0x4e), or with "AutoMap Left" (Toggle MiniMap, `0x468ad0`)
    top left at (0, 0x60 with portraits up, else 0). Cels are clipped
    to `{W-0x119, 0x39} + (0x117, 0xe1)`, or the left one.
  - With a side panel open, the full map moves a quarter screen away
    (`0x7a5210`: 1 right, 2 left) and the mini map takes the other
    corner.
  - Fade (`FUN_004576c0`, Fade Automap cycles it): Centre gives cels
    within an octagon of 150 round the centre draw mode 2 / 1 / 0 (from
    100 / 50 in). Everything is mode 1. Auto is 2 in acts 1 and 3
    (mini: 1), else whole. The mini map has no Centre: it becomes nothing
    when the value last chosen since the start (`0x7a51ac`) isn't None, else
    Everything. As the map draws, the saved value stays; choosing Centre on
    the mini map saves what it becomes (`FUN_004576f0`; automap-verified.md
    "The cel draws").
  - Marks (`ClientSession::automap_frame`) as the table above: the player's
    corpses, our merc and pets (PetType automap), interacting NPCs with
    their names in gold (Names on), town portals and red ones, the other
    players. Player names (Names and Party on) are in font6, centred, 10
    above the mark (`FUN_0045a760`): green for your party, red for other
    players and your corpses. Your own mark is left out while dying or
    dead, but for a local co-op ghost's.
  - Object icons (`automap_icons`): objects with an Objects.txt AutoMap
    cel (shrines, wells, the Cairn Stones, the Tree of Inifuss, ...) go
    in list 2 at their px / 10 + (1, -3), with `FUN_00458dc0`'s
    conditions, once drawn: game.exe's unit flag 0x10000000, set by
    `FUN_004dc7b0` for each unit of the view's draw list (`FUN_004df1c0`;
    0x20000000 then marks it added). `FUN_00471ec0` returns 1 whenever
    the unit has a frame (0 only for Objects.txt Draw off or no graphics),
    so "drawn" is "in the list", not "on screen". A monster (unit type 1)
    takes the same path with no other condition: its MonStats row's +0x18
    (MonStatsEx) names a MonStats2 row (0x134 bytes) whose +0x118
    automapCel, when not 0, is the cel; in 1.14d only barricadetower
    (MonStats 436) has one, cel 1258. `FUN_004ddb70` ->
    `FUN_004dd7c0` fill it from the player's room's near list
    (`FUN_00619bd0`): a room whose client px box (`FUN_00619c40`, corners
    by `FUN_006433c0`) meets the view's, widened 200 left and 400 down,
    puts each unit whose tile (`FUN_00643340`) is in the view's unit grid:
    W/160 + 11 + (H-40)/80 + 11 tiles square (`FUN_004dce60`), from the
    view's tile less 3 in x and less W/160 + 11 in y. At 800 x 600 that is
    x -9..+24, y -17..+16 tiles round the player: well past the screen
    toward its bottom right. `rules::in_unit_grid` / `room_in_view`, and
    `automap_icons` over the near rooms (`game::missile_rooms`), the
    neighbour levels' objects too.
  - The top right's lines (above), but the game name / password and the
    game type 6 / 8 line.
- The town miniatures: `rules::automap_miniature` (test_automap_miniature)
  and `automap_town` (panels/automap.cpp). Each frame (`ClientSession::automap_frame`), a
  town on the current layer adds its grid to list 3 once its level is
  built, as game.exe adds it when the level comes up. Lut Gholein's
  preset file is `drlg::lut_gholein_file`. The layer's cel file goes
  out with the saved map.
- Not yet: other players' pets' marks, the bank's name.
  Cel lists draw a pass each (lists 0..3; list 3 from the layer's cel
  file). The centre fade is `MaxiMap`'s alone, as game.exe's. The
  fade's inner distances read the octagon's half (`ECX` there, unverified).
  Center Automap does nothing: d2d's mini map box never moves.
- The scroll is `rules::automap_scroll`, game.exe's to the pixel. Before
  2026-10-28 d2d started it from the player instead of the view's top
  left, so the map sat 40 px left and 8 up of the player (each mark on
  its cell, the map off the world).
- devctl `debug automap` reveals the whole level.
- Saved maps: `d2s_automap.hpp` reads and writes the files above, by the
  map seed and the game's object seed (`automap_seeds`: a new one each game,
  so a kept map's list 2 starts empty, as game.exe's);
  `load_automap` / `save_automap` (panels/automap.cpp) run on entering the game,
  on a layer change and on saving. Cells go in `rules::AutomapTree`
  (`automap_cells.hpp`), `FUN_00457b00`'s AVL tree, so a cel is dropped
  only against the cells on its search path, as game.exe's. A file's miniature cells are cut at their cel file's
  count, as `FUN_00458750` does. No subdirectory
  try. test_automap checks the format.
