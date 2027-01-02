# DRLG — game.exe 1.14d

Level generation: `.\DRLG\Drlg.cpp` (0x641800..0x643600), `Preset.cpp`,
`Maze.cpp`, and the outdoor files `Outdoors.cpp` / `OutPlace.cpp` /
`DrlgGrid.cpp` / `OutRoom.cpp` (0x673000..0x67e000).

## Seeds

All of it rolls D2's seed (`rules::Rng`): 64 bits `{low, high}`, a step is
`low · 0x6AC690C5 + high` split back into low/high (FUN_0045c370); a roll
below n takes `low & (n−1)` for powers of two, else `low % n`
(FUN_0045c3e0). A fresh seed's high word is 666 (0x29a).

An act's seed (FUN_00642da0) starts `{init, 666}` from the game's map
seed (passed down through FUN_006194a0, Dungeon.cpp) and is stepped
once; its low word is kept at act +0x470. A level's seed (+0x1c4) is
`{act+0x470 + level id, 666}` — set when the level record is made
(FUN_00642ae0) and set again just before it's generated (FUN_006424a0),
so every level's contents depend only on the map seed and its id.

A separate value accompanies that seed. On the server, FUN_0053ac70 passes
game +0x1c as FUN_006194a0's sixth argument. FUN_006194a0 stores it at
dungeon +0x5c; FUN_00619550 returns `[ECX+0x5c]`, and its sole caller
FUN_00642da0 copies the result to act +0x478. This is not the map seed
(game +0x7c); what game +0x1c means is not traced.

## The game's map seed

- **A new game** (`FUN_0052c280`, from `FUN_00530930` as it's made): the game
  seed (+0xd0) is `{FUN_00650de0(QueryPerformanceCounter's low word), 666}`
  stepped once, and the map seed (+0x7c) `FUN_00650de0` of its low word
  (0x52c2b6..0x52c2e3). `FUN_00650de0` adds the time and GetTickCount and
  steps an LCG three times, 31 bits kept. A forced seed (`DAT_00731004`, set
  by `FUN_0052c320`) is both, unstepped, and sets game +0x84.
- **A single-player join** (`FUN_0056a090`): when the game is type 3, the
  seed wasn't forced, and the save's difficulty byte for this game's
  difficulty (d2s +0xa8) has 0x80, the game takes the save's map id
  (d2s +0xab) as its map seed, +0x7c alone (0x56a217). So a character keeps
  its Act 1 layout (the camp's side, where the Blood Moor goes) game after
  game on one difficulty, while the game seed, and the region, object, proxy
  and quest seeds `FUN_00530930` drew from it before the join, are the new
  game's: no drop or roll comes again with the map.
- **Saving** (PlrSave2.cpp, `FUN_00568f20`): d2s +0xab = game +0x7c.

d2d: `MapSeeds` (d2s/new_game.hpp) picks both, `set_map_seed`
(gamedata_load.hpp) lays act 1 out again and rebuilds the camp when the map
is another, and keeps the game's own seed (`GameData::game_seed`), which
`new_game_seed` starts the game's rolls on; the World writes the map's back
on saving. `--seed` forces both (`test_game_seed`; game.exe's:
`tools/emu/new_game_map.py`).



Allocates the act (0x48c bytes), seeds it, then FUN_00641f60
(town_tiles_path_load: its own act number at +0x480 picks that town's tile-set path,
town-tiles-path-load.md), FUN_0061b7e0 and **FUN_00678ad0 (act placement, by act 0..4)**. A level's
own record (FUN_00642ae0, 0x230 bytes) comes from its Levels.txt row;
FUN_006424a0 generates it by DrlgType: 1 maze (FUN_00673b30), 2 preset
(FUN_00668100), 3 outdoor (FUN_00675360). FUN_00642d10 positions a level
at its OffsetX/Y plus its Depend level's position; size is SizeX/SizeY
for the difficulty.

**A level's Vis/Warp node** (FUN_00642860, ECX act, EDX level id; the chain
driver FUN_006772c0 and FUN_006775c0 call it for each level before linking):
a find-or-create over the singly linked list at act +0x90. A node is
at least 0x48 bytes (from `.\DRLG\Drlg.cpp` line 0x3e0, every dword set):
`[0]` level id, `[1..8]` the Levels.txt Vis0..7 (level def +0x48..+0x64, def
from FUN_0061e470), `[9..0x10]` Warp0..7 (def +0x68..+0x84), `[0x11]` next
(+0x44). A level already listed is left as it is; a new one is pushed at the
head. FUN_00642920 then fills the slots (a pair goes in the slot already
holding that vis level, else the first free one). Cited from the decompile
only, no oracle: not proven.

## Act 1's layout (FUN_00677750)

Two chains, each run through FUN_006772c0 on a **copy** of the act seed
(so both start from the same seed), then FUN_00677680 links neighbours.

Chain records are 16 bytes `{place fn, level, link record, -}`:

| table | records |
|---|---|
| 0x6f0750 | 4 Stony Field (anchor), 3 Cold Plains ← 0, 2 Blood Moor ← 1, 1 town ← 2, 17 Burial Grounds ← 1 |
| 0x6f0840 | 39 Moo Moo Farm (anchor), 26 Monastery (anchor), 7 Tamoe Highland ← 1, 6 Black Marsh ← 2, 5 Dark Wood ← 3 |

**Placement** (dir 0 below, 1 left, 2 above, 3 right of the link L;
W/H the new level's size):

- anchor (FUN_006760f0): at its Levels.txt Offset.
- beside (FUN_00676150): first side rolled `seed & 3`, then the next side
  each retry until back at the first. Spots: (L.x−16, L.y2),
  (L.x−W, L.y−16), (L.x2−W+16, L.y−H), (L.x2, L.y2−H+16).
- Blood Moor (FUN_00676650): side and alignment (`seed & 3`, then
  `& 1`); retries step (dir + flip) & 3 and flip ^ 1 through all 8. Size
  96×56 left/right, 56×96 above/below. Spots, flip 1 as beside; flip 0:
  (L.x2−W+16, L.y2), (L.x−W, L.y2−H+16), (L.x−16, L.y−H), (L.x2, L.y−16).
- town (FUN_00676450): as the Blood Moor with 8-tile offsets: flip 1
  (L.x, L.y2), (L.x−W, L.y+8), (L.x2−W, L.y−H), (L.x2, L.y2−H−8);
  flip 0 (L.x2−W, L.y2), (L.x−W, L.y2−H−8), (L.x, L.y−H), (L.x2, L.y+8).
- fixed (FUN_006768c0): sets dir 0 before its switch, so always below
  the link, left-aligned; returns 1 (never retried).

**Driver** (FUN_006772c0): place record i; if its function has tried
every side, reset it and back up to i−1 (which tries its next side);
else if the check passes, move to i+1. Afterwards each level gets its
rectangle; the town's LvlPrest file index = its dir (File1 townN1,
File2 townE1, File3 townS1, File4 townW1 — named for the Blood Moor's
side); Black Marsh (6) sets level 27's variant from a roll.

**Checks** (FUN_00676dd0, chain 1): clear of every earlier level except
its link (FUN_0066b800: per-axis gap, overlap unless a gap ≥ 0); the town
only where 0x6f1158[dir + 4 flip + 8 bm_dir + 32 bm_flip] is 1; the
Burial Grounds not on the same side of Cold Plains as another level from
it. Chain 2 (FUN_00676eb0): clear of every earlier level except its
link, then (record > 0) clear of record 0, the Moo Moo Farm, grown 200
tiles upward (y − 200, h + 200). The chains aren't checked against each
other. d2d: place_chain's farm_margin.

**Outdoor flags** (FUN_00677180, table 0x6f1258, 15 rules of
`{level or 0, not, not, dir[i], dir[i+1], flag}`): OR'd into DrlgType-3
levels' outdoor flags (0x4, 0x8, 0x10, 0x80, 0x100, 0x200, 0x400) — the
outdoor generator reads these (phase B).

d2d: `components/drlg` `place_chain` / `act1_layout` / `town_file`,
`tests/test_drlg.cpp`.

## Act 2's layout (FUN_00677790)

FUN_00678ad0 picks the act's layout: act 1 FUN_00677750, act 2
FUN_00677790, act 3 FUN_006789b0, act 4 FUN_00678a20, act 5 FUN_00678a70.

**The tombs first** (FUN_00642da0, act 2 only, before the layout): two
rolls of `rand(7)` on the act seed, again in pairs until they differ;
the first + 66 is the boss tomb (act +0x94), the second + 66 the staff
tomb (+0x484). The maze grower makes the boss tomb ×3 rooms and the
staff tomb ×2 (FUN_00671210). Act 3 rolls one `& 1` there instead
(+0x474). So act 2's chains start two (or more) steps later than act 1's.

Two chains, no outdoor flags (the third argument is 0), each check
FUN_00676f50 / FUN_00676fc0: clear of every earlier record but its link
(FUN_0066b860 → FUN_0066b800, gap 0) — act 1's check without the town
and Burial Grounds rules. Then FUN_00677680 links neighbours for levels
40..46.

| table | records |
|---|---|
| 0x6f0930 | 40 Lut Gholein (anchor), 41 Rocky Waste ← 0 (FUN_006769a0), 42 Dry Hills ← 1, 43 Far Oasis ← 2, 44 Lost City ← 3 (FUN_00676280), 45 Valley of Snakes ← 4 (FUN_00676ae0) |
| 0x6f0a20 | 46 Canyon of the Magi (anchor) |

**Placement** (L the link's rect, W/H the new level's size):

- Rocky Waste (FUN_006769a0): first `(seed & 1) + 1`, the retry the
  other; 1: (L.x − W, L.y) left, top-aligned; 2: (L.x, L.y − H) above,
  left-aligned.
- shifted (FUN_00676280): first `seed & 7`, retries (d + 1) & 7; with
  a = W/2 + 8, b = H/2 + 8: 0 (L.x − a, L.y2), 1 (L.x + a, L.y2), 2
  (L.x − W, L.y − b), 3 (L.x − W, L.y + b), 4 (L.x − a, L.y − H), 5
  (L.x + a, L.y − H), 6 (L.x2, L.y − b), 7 (L.x2, L.y + b).
- flush (FUN_00676ae0): as shifted for the rolls; d / 2 picks 0 (L.x,
  L.y2), 1 (L.x − W, L.y), 2 (L.x, L.y − H), 3 (L.x2, L.y).

**Lut Gholein's file** (FUN_006772c0, for a DrlgType-2 level 40): the
next record's dir, the Rocky Waste's — LvlPrest 301 File2 LutW (1, the
Rocky Waste to the west) or File3 LutN (2, north). Level 1 takes its own
dir the same way (act 1's town file).

d2d: `components/drlg` `act2_layout` / `roll_act2_tombs` /
`lut_gholein_file`, `tests/test_drlg.cpp`; `diff_drlg.py 1-2000 40
layout` (drlg.layout_dump; drlg.act_of picks a level's act for every
dump): 2000/2000 seeds, rectangles, file and tombs.

## Act 3's layout (FUN_006789b0)

FUN_00642da0 first rolls `next & 1` on the act seed (act +0x474). Then the
Kurast Docks (75) sits at its Levels.txt Offset (1000, 1000), and
FUN_00677880 (OutPlace.cpp) grows the jungle from it, on the act seed
itself (not a copy):

1. **Pieces.** Piece 0 is the jungle level's size (64x192) right above the
   docks. Two more, each off `rand(count)` earlier pieces (`& (n-1)` for a
   power of two) with `next % 5` (FUN_006777d0): 0 above; 1 / 2 left /
   right and H/3 up; 3 / 4 left / right and 2H/3 up (the asm's rounding:
   −64 / −128). A piece that isn't clear of every earlier one (FUN_0066b860,
   gap 0) is rolled again. A parent keeps up to three children.
2. **The grid.** Cells of 32 tiles over the pieces' bounds plus a margin of
   one (four int grids: owner, path number, mark, link bits). Per piece:
   the way in from below (`mark 1` on the bottom row at `side`, `mark 2`
   beside it; piece 0's side is `next & 1`, others' `dir` odd), the ways
   out by each child's dir (0 top-left, 1 / 2 row 3 left / right, 3 / 4
   row 1). The river climbs from the bottom row: each cell numbered
   (piece+1)·100 on; after the first step `next % 3 == 0` moves it a
   column over (same row); after two steps in a column, the cell beside it
   becomes a branch (`mark 2`) when free and the row > 1. Under two
   branches the piece is redone; over three, `rand(n)` drops one.
3. **Links** (8 up, 4 down, 2 right, 1 left): consecutive path numbers;
   a `mark 1` cell joins its lowest-numbered neighbour of its piece and
   links to a `mark 1` of another piece.
4. **Branches**, every cell in order, `next & 3` each: a `mark 2` cell
   joins a path cell (links 1..14) of its piece, trying the four sides from
   that roll (0x80 up, 0x40 down, 0x20 right, 0x10 left, the neighbour
   gets the opposite bit). Joining nothing restarts the grid (step 2). A
   clearing (no links) may also open into another piece's `mark 2`, else on
   `next & 1` into one more path cell (a fresh `next & 3`).
5. **Defs**: links only → 529 + links (530..544, "Jungle W".."NSEW"); no
   links → 0x6f13bc[bits >> 4] (575..584, the clearings); links and a
   branch → 0x6f13f0[links][branch] (545..572). A second branch would
   index that table by a Def (never seen; d2d flags it `failed`).
6. Each piece copies its 2x6 cells (level +0x1bc; +0x1b8 counts Defs past
   574). The pieces sort by y, lowest first: 76 Spider Forest, 77 Great
   Marsh, 78 Flayer Jungle.

FUN_00678910 stacks 79..83 (Lower Kurast, Bazaar, Upper Kurast, Causeway,
Travincal) up from the Flayer Jungle, each centred on it
(`x = top.x + top.w/2 − w/2`). FUN_006775c0 / FUN_00677680 link 75..83 as
neighbours.

d2d: `components/drlg` `act3_layout`; `diff_drlg.py 1-2000 75 layout`:
2000/2000.

## Act 4's layout (FUN_00678a20)

Two chains through FUN_006772c0 (as act 2's: the third argument 0, no
outdoor-flag rules), each check clear of every earlier record but its link
(FUN_006770a0 / FUN_00677110 → FUN_0066b860, gap 0):

| table | records |
|---|---|
| 0x6f0c00 | 103 Pandemonium Fortress (anchor, 1000,1000), 104 Outer Steppes ← 0 (FUN_00676c00), 105 Plains of Despair ← 1 (beside), 106 City of the Damned ← 2 (beside) |
| 0x6f0cf0 | 108 Chaos Sanctuary (anchor, 1500,1000) |

**Outer Steppes** (FUN_00676c00): one try, dir fixed 3 (right of the
fortress); `next & 1` on the chain seed: 1 → (L.x + L.w, L.y + L.h − H + 8)
and DAT_0096d66c = 0x800000; 0 → (L.x + L.w, L.y − 8), 0x400000.
FUN_00678a20 then ORs DAT_0096d66c into level 104's outdoor flags, and
FUN_00677680 links neighbours for 103..106 (`beside` as act 1's).

The River of Flame (107) isn't in a chain: its maze build places it
(FUN_00673320 below). Emulated (seeds 1–8): 104 at y 968 (0x800000) or 992
(0x400000); 105 / 106 on beside's four sides.

## Act 4's outdoors (FUN_0067e890, LevelTypes 27 / 28)

Contact spans (FUN_00675770) for every level; borders (FUN_00675850) for
all but 108. Border column 3 (LevelType 27; 0x6f0630: 799..810 Mesa
Border 1..12); exits as act 1's (`+0x2c` file 3, 0x30400). FUN_006743c0's
border flag doesn't cover 799..810 (only 4..15, 0x16c..0x177).

**104..106, the Mesa:**

1. FUN_0067e660: 104's flags 0x400000 → FortMesa (798, 8x24) at cell
   (0, 1); 0x800000 → at (0, 4) (file −1, not border). Only 104 has them.
2. Border LvlSub FUN_006752a0 types 1, 2, 3, base 0x31f (799).
3. FUN_0067e6a0, `anywhere(def, −1, 0, 0xf)` (FUN_00674730) in order, with
   M = 0x6f22b0[lid − 104] (812, 817, 823: the 24x24 "Mesa n") and P =
   0x6f22a4[lid − 104] (828, 832, 832: the pits): 106 only 0x32b (811,
   WarpLava); M, M+1, M+1, M+2, M+2, M+3, M+3; 105 only 0x336 (822,
   Izual's 8x8); M+4 ×4; P, P+1 ×2, P+2 ×2, P+3 ×4.
4. The finish: plain rooms LevelType 27 (DT1 mask 1, ground 0xa00000).

**108, the Chaos Sanctuary** (FUN_0067e840): no borders; 25 presets of 24x24,
i = 0..24 at cell ((i % 5)·3, (i / 5)·3), def 0x6f22c0[i], file −1:

```
836 836 836 836 836
836 836 861 836 836      861 Arm N?   857 Entry
836 858 862 859 836      858 Arm W  862 Diablo  859 Arm E
836 836 860 836 836      860 Arm S
836 836 857 836 836      836 LavaX filler
```

## Act 4's River of Flame (107, LevelType 28, maze)

FUN_00673b30 case 28: the first room (24x24, LvlMaze rooms 6 / 6 / 6,
Merge 500) and grow (FUN_00671210); no ring, no specials. Defs are
836 + link mask (836 LavaX .. 851 NSEW, FUN_006709b0). Then, in place of
FUN_00642590, FUN_00673320 (skipped when act +0x480 is 4):

1. FUN_00670de0(def 852 WarpMesa, file −1, set_def 1) on side 3 (below) of
   FUN_006724a0's room: the lowest (greatest y; ties keep the first)
   non-special room with no side-3 link a probe fits below (FUN_00672340).
2. The same with 855 BridgeLava on side 1 (above) of FUN_006723e0's room:
   the topmost (least y).
3. Two rooms (856 Bridge 2, file −1, special) chained above it, each
   `alloc, place side 1, link 1, add` (a failed place frees it; the next
   then has no room to go from — never seen).
4. FUN_0066b790(last bridge, Chaos Sanctuary 108, side 1, is_town 0): the
   Chaos Sanctuary becomes its neighbour node.
5. Shift (computed now, applied after 7): dx = 2·bridge.w − bridge.x +
   108.x, dy = 108.h − bridge.y + 108.y — the last bridge's top-left at
   (108.x + 48, 108.y + 108.h), right under the sanctuary's entry.
6. Level seed stepped once; FUN_006724e0 with 0x6f0474[low & 1]: {837 W →
   853 ForgeW, else attach on side 2} or {838 E → 854 ForgeE, else side 0}:
   the first non-special room of that def becomes the forge (file −1).
7. FUN_00671320(836, last bridge): for each room listed before (level +8
   count, list order) except the last bridge, sides 0..7 in turn (4 up-left,
   5 up-right, 6 down-right, 7 down-left: FUN_00670880's eight cases), a
   24x24 LavaX room (special, file −1) where it fits; linked, no set_def.
8. Rooms moved by (dx, dy); the level's rect = its rooms' box (FUN_00642520).

Then theme rooms / presets as every maze. Emulated (seeds 7, 8): 306 / 288
rooms, 23 / 21 LavaX fill rooms; 107 at 1524,1120 (144x192, 96x216).

## Act 5's layout (FUN_00678a70)

Three chains (FUN_006772c0, no chain check but the third's FUN_00677030,
the plain overlap one), each from the act seed:

| table | records |
|---|---|
| 0x6f0de0 | 109 Harrogath (anchor), 110 Bloody Foothills (anchor ← 0: both at their Levels.txt offsets), 111 Frigid Highlands ← 1 (FUN_0067d830), 112 Arreat Plateau ← 2 (FUN_0067d980) |
| 0x6f0ed0 | 117 Frozen Tundra (FUN_0067d8e0) |
| 0x6f0b10 | 134 Forgotten Sands, 136 Uber Tristram (anchors) |

Records are 16 bytes {placer, level, link, link 2}. One roll (`& 1`) gives
the side and the shape: 0 is 64x160, 1 is 160x64.

- **111** (FUN_0067d830, never retried): x = L.x − w, y = L.y + L.h − h − 16.
- **112** (FUN_0067d980, the two-sided retry): its own roll, then
  (L.x, L.y) + 0x6f1f7c[dir + 2·L.dir]: (0, −160), (−96, −64), (−64, −96),
  (−160, 0).
- **117** (FUN_0067d8e0): the roll, at its Levels.txt offset.

FUN_006772c0 adds no Vis links in act 5 (act index 4 skips them). The links
come from FUN_006775c0's edge shares, in this order: (111, 112), then
FUN_00677680 makes 111's and 112's neighbour nodes, then (110, 111),
(109, 110). So 111's Vis is [112, 110], but 110 is never one of its nodes.
d2d: `level_vis` gives the made act's list, `neighbours_pass` the one
FUN_00677680 reads (`test_level_vis_links`; 111's list read through
FUN_0066c040 on game.exe, map seed 0x1234).
`drlg-dump <data> 1-2000 109 layout`: 2000/2000.

## Act 5's levels

- **Presets** 109, 120, 121, 124, 131, 132, 136 (LvlPrest's "Act 5 - "
  rows load only with d2exp.mpq: FUN_0061ebb0 skips expansion rows unless
  FUN_00408f20 finds it). Harrogath's main gate (object 449) is a door row
  (FUN_0066d960: 0x6eefc8 level 109 → rows 23..24); the barricades' doors and
  towers are rows 24..33 (levels 111, 112, 117; type 1 rows are MonStats
  rows: 432..435, 524, 525).
- **Mazes** (FUN_00673b30): the temple (32: 122, 123) rings, no grow, its
  defs by link mask from 0x6ef6d8 (8-byte rows), specials FUN_00673000
  (turn rand(3); 0x6f02f8, 123 also 0x6f0328). The ice caves (33: 113, 115,
  118) ring, grow, defs 0x3ea + mask, specials FUN_00673530 (turn & 3:
  0x6f0498, 0x6f04d8, 0x6f0518; 115 0x6f0558; 113 / 115 / 118 0x6f0598); 114,
  116, 119 are one room (114's def 0x40f − (rand(2) ≠ 0) on the level seed,
  116 0x410, 119 0x411). The Worldstone Keep (34: 128..130) as the tombs
  (FUN_006718c0: three arms, the entrance from 0x6ef88c), defs 0x422 + mask,
  specials FUN_006730b0 (0x6f0368; 129 also 0x6f03a8). The hell levels (35:
  125..127, 135) FUN_00671430: two rooms off the first by a roll of its seed
  (0x6ef828, {def, side, file} twice), then FUN_00671320's 836 fill as the
  River of Flame's; their defs by mask from 0x6ef6dc. No theme rooms; the
  rotation (FUN_006738c0) covers types 33 (0x3ea), 34 (0x422), 35 (0x41c).
- **Warps**: act 5's LvlWarp rows come in pairs, Direction `l` and `r`;
  FUN_0066e1c0 asks FUN_0066af50 for `r` on an orientation-11 wall, else
  `l` (the unit's offset differs).
- **134** is a desert level (FUN_00675360 counts it as act 2): the canyon's
  gate (0x18a) at (4, 4), the subs, FUN_0067f920's lists, the shrines.
- **110** (FUN_0067e560): the 15 siege strips 865..879 right to left from
  the east edge, file 0; nothing else.
- **111, 112, 117** (FUN_0067e600): contacts, then
  1. FUN_0067dcf0: every outline edge in 2-cell steps (881 + kind; the
     Tundra's 957 + kind, 0x6f06f0's two columns), corners 880 + row
     (FUN_00675600, the same rows as act 1's); a contact span flags 0x400 on
     two cells 4 cells from its far end; 111 also (w − 2, h − 4 / h − 3).
  2. FUN_0067def0: from (w − 2, 0) to (0, h − 2), each piece its +12 twin,
     the next by its kind (0x6f1fd8); 906 / 905 at the two ends (982 / 981).
  3. FUN_0067db50: the first 0x400 cell on the top, bottom (h − 2), left and
     right (w − 2) edges takes 909, 908, 910, 907.
  4. FUN_0067da70 (0x6f1f9c): 112's 913 / 914 and 117's 983..986 by the
     level's shape.
  5. 111: FUN_0067e4b0, 880 in the bottom right corner, 896 above it.
  6. FUN_0067e0e0: LvlSub type 12 (4x3barricade_rules.ds1, GridSize 2)
     through FUN_00670750 with its own callbacks: every rule tile's wall is
     style 48 / 49, its seq a def by 0x6f2038 (FUN_0067e000: seq 30 none,
     31 any); FUN_0066f3b0 / f520 step `GridSize` cells a tile and snap the
     spot to it. A def 0 placed writes only the def (LvlPrest's None is 0x0).
  7. 111: FUN_0067e240, three of 915..922 become their doors (+16): 90
     random even cells, then a sweep from a random one.
  8. FUN_0067e160 (0x6f2100): each row's def (tall / wide) anywhere `count`
     times.

d2d: `act5_layout` (drlg.hpp), `Gen::lay_siege` / `lay_barricade`
(outdoor.hpp), maze.hpp's act 5 cases. `ACT=5 tools/emu/sweep.sh`.

## Outdoor levels (DrlgType 3) — FUN_00675360

The level's outdoor record (0x268 bytes, FUN_00675320) holds four cell
grids of (w/8)×(h/8) ints (FUN_0067cb80; a grid is `{cells, row offsets,
w, h}`), and an outline:

| grid | holds |
|---|---|
| +0x04 | the LvlPrest Def placed with its top-left in this cell (0 = none) |
| +0x18 | per-cell value bits: 1 << (neighbour vis slot + 4) on contact spans, 0x10000 / 0x20000 markers, the 0x1000.. table values |
| +0x2c | flags: 1 border, 2 (with 1) town side, 0x80 road, 0x100 no room, 0x200 part of a preset (file index in bits 16..19), 0x400 exit, 0x800 / 0x1000 reserved; 0x1b81 = "taken" |
| +0x40 | a third per-cell value handed to plain rooms |

Cell writes go through an operator table at 0x749bac (FUN_0067c4f0):
0 OR, 1 AND, 2 XOR, 3 SET, 4 set-if-zero, 5 clear bits.

FUN_00675360: cell grids of (w/8)×(h/8) (+0x5c, +0x60; rect +0x54 =
{0, 0, w, h}), the outline, then by act (FUN_006427f0; level 134 counts
as act 2): act 1 FUN_006807f0 … act 5 FUN_0067e600, then the finish
FUN_006750f0.

**Neighbours** (FUN_00677680, per outdoor level): every Vis slot with a
level and Warp −1. Side (FUN_00642240, a = this level, b = it): b.x <
a.x and a.x = b.x + b.w → 0 (left); b.x ≥ a.x and b.x = a.x + a.w → 2
(right); else by y: 1 (above) / 3 (below); else −1 (fatal later).
Nodes `{level, side, is_town, 0, &level.rect, next}` go into the list
at +0x264 (FUN_0066b720): empty → head; one node → before it when
cmp(new, it), else after; longer → after the head, before the first
later node where cmp holds (the head itself is never passed). cmp
(FUN_0066b6a0): side ascending; same side 0: a.y < b.y, 1: a.x > b.x,
2: a.y > b.y, 3: a.x < b.x.

**Outline** (FUN_0067d050, DrlgVer.cpp): vertices `{x, y, byte style,
flags, next}`, rect with w, h less 1 (and each neighbour's too, for the
duration): v0 (x, y+h), v1 (x, y), v2 (x+w, y), v3 (x+w, y+h), closed —
up, right, down, left. FUN_0067ce20 splices each neighbour into the
edge of its side (0: v0→v1, 1: v1→v2, 2: v2→v3, 3: v3→v0), working in
c-space (c = −1 on the up and left edges, else 1) with the edge from s
to e and the neighbour's span [A, B] on that axis (A its near end): A
≤ s ≤ B → the corner vertex gets flag 1 (| 2 when the neighbour is a
preset level, DrlgType 2: the town, the Monastery Gate — FUN_00677680) and, if B <
e, a vertex at B is inserted after it; s < A ≤ e → a vertex at A is
inserted after the corner, flagged the same, then one at B if B < e.
Inserts always go right after the corner, which is why the list is
sorted far-to-near. Then everything is made level-relative, and
FUN_00675080 divides by 8 (toward zero) and merges equal neighbours
(flags OR'd, the later style kept). Style stays 0 except where
FUN_00680070 sets 1 (cliffs).

**Contact spans** (FUN_00675770): each vertex v with flag 1: its side
from its cell — x = 0: 1 if y = 0 else 0; y = 0: 2 if x = w−1 else 1;
x = w−1: 3 if y = h−1 else 2; y = h−1: 3 — then the neighbour of that
side whose rect holds the probe (level + 8v + (−4, 4) / (4, −4) /
(12, 4) / (4, 12)) gives bit 1 << (its Vis slot + 4). The span v → next
(FUN_0067c760): the cells strictly between, then v, then next (its last
argument, 1 here), so both ends are inclusive; +0x18 |= bit, +0x2c |= 1, or 3 with a
style.

**Borders** (FUN_00675850), for each outline vertex v (from the list
head) with n = v.next, m = n.next: (dx1, dy1) = sign(n − v), (dx2, dy2)
= sign(m − n) (FUN_0067d280); len = |n − v| on the moving axis.

- style column: act 1 wilderness (LevelType 2) → 1 (fence) when
  v.style is 0, else 0 (cliffs); preset table 0x6f0630, 4 columns,
  rows = kind 0..3 then corner rows 5..12 (1-based row r at 0x6f0620 +
  16r):

  | row | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 |
  |---|---|---|---|---|---|---|---|---|---|---|---|---|
  | cliff (col 0) | 0 | 16 | 17 | 0 | 18 | 19 | 22 | 0 | 0 | 23 | 0 | 0 |
  | fence (col 1) | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 |

  (columns 2, 3 are other acts' defs 364.. / 799..);
- **edge**: kind = 0x6f0fd0[dx1 + 3·dy1] (left 0, up 1, right 2, down
  3), preset = row kind+1; unless v has flag 2 (town contact), step
  (x, y) += (dx1, dy1) until n, each cell getting the preset
  (FUN_006743c0 file −1, not border) and +0x2c |= 1, or 3 when v.style;
- **exit**: v flag 1 without 2, act 1 (and act 4): the cell at the
  edge's lower end + len·|d|/2 along it (min of v, n per axis) → +0x2c
  clear 0xf0000, |= 0x30400 (file 3, exit; 0x40400 file 4 for level
  17); act 2 places a pair from 0x6f112c instead;
- **corner** at n: flags b = 1, | 2 if v.style or n.style; column from
  v.style, or n.style when v's is 0. With sx(t) = t + 2·sign(t):
  - v, n without flag 2: e = sx(2dx1) + 9·(sx(2dx2) + 2dy2) + 2dy1;
  - n flag 2: e = sx(2dx1) + 9·(sx(dx2) + dy2) + 2dy1;
  - v flag 2: e = sx(dx1) + 9·(sx(2dx2) + 2dy2) + dy1;
  - both: e = sx(dx1) + 9·(sx(dx2) + dy2) + dy1;

  row = 0x6f1088[e] (−1 = nothing), nonzero entries: −40 1, −39 9, −38
  9, −35 1, −34 8, −31 12, −26 12, −25 4, −22 5, −21 2, −20 2, −19 10,
  −14 10, −13 1, −12 9, −11 9, 11 11, 12 11, 13 3, 14 12, 19 12, 20 4,
  21 4, 22 7, 25 2, 26 10, 31 10, 34 6, 35 3, 38 11, 39 11, 40 3. The
  preset from that row; 19 becomes 19 + (n.style ≠ 1) when v.style is
  1, else 21; 0 → nothing; else placed at n (file −1), +0x2c |= b.

After the last vertex: FUN_00675670 scans in from each side and marks
cells 0x100 (no room) until it meets a border cell (bit 1) — the
outside of a non-rectangular outline; a no-op on rectangles (d2d:
Gen::blank_outside; tiles diff exact on 19 outdoor levels, seeds 1-25).

**Placing presets.** A def covers LvlPrest SizeX/8 × SizeY/8 cells.

- place (FUN_006743c0(x, y, def, file, border)): file −1 → the def's
  rotation (FUN_00674320, list at level +0x1cc): the first use rolls
  `rand(Files)` on the level seed, every use (the first too) steps it to
  (f + 1) % Files. Each covered cell: +0x2c clear 0xf0000, |= file << 16
  | 0x200, | 1 when border and def 4..15 (or 0x16c..0x177); +0x04 = 0.
  Then +0x04[x, y] = def.
- fits (FUN_00674230(x, y, def, margin, mask)): def 0 → 1×1; the
  margin grows the box — mask 1 up (y −= m, h += m), 2 right (w += m),
  4 down (h += m), 8 left (x −= m, w += m); every cell in the grid and
  free of 0x1b81.
- inner shuffle (shared by FUN_00674730 / 00674920 / 00674b70 /
  00674e40): list the (w−2)(h−2) inner cells row-major, then n times
  swap entries `rand(n)`, `rand(n)`; visit in order at (x+1, y+1).
- anywhere (FUN_00674730(def, file, margin, mask)): the first shuffled
  cell that fits gets placed (not border).
- by a road (FUN_00674920(def, file)): shuffled cells; on a road cell
  (+0x2c & 0x80), offsets (−1,0) (0,−1) (0,1) (1,0) (−1,−1) (1,1)
  (1,−1) (−1,1) (0x6f0614 x / 0x6f060c y), the first that fits(def, 0,
  0xf) gets placed; none → anywhere(def, file, 0, 0xf).
- farthest (FUN_006744f0(rect, def, file, margin, mask)): sx =
  `rand(w−2)`, then sy = `rand(h−2)`; for i 0..h−2 and j 0..w−2
  (inclusive, so one row and column come round twice), y = (i + sy) %
  (h−2) + 1, x = (j + sx) % (w−2) + 1; each fit scores d = (min + 2·max)
  / 2 of |level + 8·cell + 4 − (rect.pos + rect.size/2)| per axis; a
  strictly greater d wins; placed not border.

**Act 1 (FUN_006807f0)** — levels 2..7 (the Blood Moor is 2):

1. cliff styles (FUN_00680070) unless level 2, 3 or 17: walking the
   outline from its first vertex, find a vertex v that starts a run —
   (v.x < next.x and v.y < prev.y) or (next.y < v.y and v.x < prev.x),
   neither v nor prev flagged 1 — then follow edges while each goes
   right or up (next.y ≤ v.y, next.x ≥ v.x) with no flag-1 vertex,
   remembering the last vertex where the following edge turns (right
   then up, or up then right). Found → style 1 (cliffs) on every vertex
   from v to it, outdoor flags |= 0x20 (a cliff cave may come). Stops
   once the walk passes the first vertex. Then contact spans, borders
   (above);
2. border LvlSub type 0 (Border - Cliffs); FUN_00680200:
   - flags & 0xc: the **river** in column w−2 (FUN_0067fe90), if no cell
     of columns w−2, w−1 is on the town side (FUN_0067fc70): per row,
     River Upper (26) at x and River Lower (27) at x+1, the file by the
     def already there — none: 3, or 0 on a 0x100 cell; Wild Border 4
     (def 7) opening (file 3): 3; else table 0x6f2680[def] {upper,
     lower} (defs 4..15: {2,2} {0,3} {1,1} {3,0} {0,2} {0,1} {1,0}
     {2,0} {2,3} {1,3} {3,1} {3,2}); flags & 0x14 also gets a bridge
     (FUN_0067fd20): r = rand(h−2), rows (i + r) % (h−2) + 1 in turn,
     the first where (x−1, y) is free of 0x1b81 — and (x+2, y) too
     unless flags & 4 (that branch jumps past the x+2 setup) — and
     both river cells hold file 3 gets def 28
     file 1 at x, file 2 + (flags & 4 ≠ 0) at x+1;
   - flags & 0x20 (no entrance yet): a cliff cave (def 25 on a def-16
     cell, 24 on 17), scanning rows or columns first on `rand & 1`;
   - flags & 0x1c (no entrance yet): r = rand & 3, the cave / Den
     entrance (51 + (level == 2)) at (r & 1 ? 3 : w − 4 − !(flags &
     0x10), r >> 1 ? 3 : h − 4); flags |= 0x40;
   then border types 1, 2 (Middle, Corner);
3. FUN_006803d0: flag 0x10 → the river in column w/2 − 1 (as above);
   the town transition from the layout flags — 0x80 def 3 (Transition
   S) file 1 at (0, 0), 0x100 def 3 file 2 at (w−7, 0), 0x200 def 2
   (Transition E) file 1 at (0, 1), 0x400 def 2 file 1 at (0, h−6);
   no entrance yet → the Den of Evil (52) as far from the town's
   rectangle as it fits (FUN_006744f0(52, −1, 1, 0xf)), other levels a
   cave (51) anywhere (FUN_00674730); flags |= 0x40;
4. border type 3 (Border - Border); roads (FUN_00681420, below);
5. levels 3..6: a waypoint (FUN_00674b70) — the Blood Moor has none.
   Cold Plains (3): the first cell (rows, then columns) with the Blood
   Moor's contact bit in +0x18 (1 << (its slot in the level's Vis list
   + 4)) and the exit flag 0x400, clamped to x 1..w−2, y 1..h−2, gets
   +0x18 |= 0x20000 (Act 1 Waypoint S) and +0x2c |= 0x800. Otherwise
   (and levels 4..6): shuffle the inner cells as for shrines; the first
   free of 0x1b81 gets 0x10000 (Waypoint L) and 0x800;
   shrines (FUN_00674e40, 5): k = rand & 3; shuffle the inner cells
   ((w−2)·(h−2), n swaps of two rolls), then the first 5 free of 0x1b81
   get +0x18 |= 0x1000 << k (table 0x6f061c), +0x2c |= 0x1000, k = k+1
   & 3 — the plain room there stamps that SubShrine row;
6. FUN_00680580, per level. FUN_006804e0(extra, def): `rand & 3 == 0`
   → two of def by a road, else one (when extra, a second roll `& 1` adds
   def 49 by a road). The Blood Moor: Pond (46) by a road
   (FUN_00674920(46, −1)), FUN_006804e0(0, 47), Stone Fill 1 and 2 (29,
   30) anywhere (FUN_00674730(def, −1, 0, 0xf)). Cold Plains:
   FUN_006804e0(1, 48), Fallen Camp Bishibosh (44), 29, 30 anywhere.
   With `a(d)` anywhere, `r(d)` by a road, `c(e, d)` FUN_006804e0 —
   Stony Field (4): r(160 Cairn Stones), r(45), a(162), c(1, 47),
   c(0, 42), a(31), no 29 / 30; Dark Wood (5): a(161 Inifuss), a(41),
   a(40), c(1, 48), c(0, 43), 29, 30; Black Marsh (6): a(163 Tower),
   a(38), a(39), c(1, 47), c(0, 42), 29, 30; Tamoe Highland (7):
   c(1, 48), c(0, 43), a(31), no 29 / 30; Burial Grounds (17): def 108
   at (1, 1) only; Moo Moo Farm (39): a(50), a(46), a(31), a(38),
   a(39), 29, 30.

Steps 2–4 and the shrines are levels 2..7 only; Burial Grounds (17) gets
the outline, borders and fills, Moo Moo Farm (39) those plus border
types 0..3 in a row.

**Border LvlSub** (FUN_006752a0(type) → FUN_00670750): the LvlSub
engine on the cell grid. For each LvlSub row of the type (Border*.ds1,
substitution type 2, GridSize 1): BordType 0 → start at group
`rand(groups)` and stop after the first placement; 1 → one placement per
group; 2 → every match of every group (FUN_0066f990). Per group
(FUN_0066f690): spots x 0..(w − gw + m − 1), y 0..(h − gh), m = −1 for
Border - Middle when the level has flag 0x4 or 0x8, else 1; shuffled
(n swaps of two rolls, level seed); Border - Middle in act 1 skips
(2, 2) when both counts are ≤ 5. A spot matches (FUN_0066f3b0) when,
per group cell: a wall tile (bit 1) of sequence s wants preset def
4 + s − 1 there (s − 1 = 62 matches anything) and the cell not an exit
(0x400); a floor-only tile (bit 2) wants the cell free (FUN_00674230);
nothing = don't care. On a match, variant k = `rand(variants)` at x +
(gw+1)(k+1) is applied (FUN_0066f520): wall tile → place def 4 + s − 1
(file 0, border); floor-only → +0x04 = 0, +0x2c = 0; empty → +0x04 = 0,
+0x2c = 0x100 (no room).

The finish (FUN_006750f0) turns cells into rooms: a preset anchor
(+0x2c 0x200 and +0x04 set) becomes a preset room (FUN_00666ed0 on the
level seed, FUN_00667ed0: when the LvlPrest row has Scan or Pops,
FUN_00667970 first rolls its DS1's units to stay (FUN_00667620) on the
level seed, then the rooms are allocated). For that anchor, FUN_00666ec0
sets the new room's +0x04 to `(cell +0x2c >> 16) & 0xf`
(`006751ce`..`006751db`). Other preset cells become nothing, 0x100 cells
nothing, the rest plain 8×8 rooms (FUN_0067d540 with +0x18, +0x2c,
+0x40 and a LevelType word: 2 → 0x44103).

**Room slot flags** (room2 +0x28 & 0xff0, read by the near list
FUN_0066c370). The anchor's call hands FUN_00667ed0 its cell's +0x18
value (`006751e0`), and FUN_00667970 ORs into it 0x10 << n for each slot
n whose Vis (FUN_0066c040: the act's override list +0x90, else Levels.txt)
is set and whose warp (FUN_0066af30) is −1 (`006679b0`..`006679d3`), then
fills every cell of the preset's grid with that (FUN_0067c590, operator 0)
before its warp walls add their own bits. So every room of a preset, in
any level, holds its level's walk-across slots: each Blood Moor preset room
0x30 (the camp, the Cold Plains), each Cold Plains one 0x70. A plain room
gets its cell's +0x18 alone (FUN_0067d540's sixth argument, `0067521a`):
a contact span's slot on the level's edge, 0x30000, the table values.
Run on game.exe (`room_vis.py`, rooms as generated, before they come up):
d2d's `Level::room_flags` agree on every room of levels 2, 3, 26, 27, 41,
47 and 111 for map seeds 1-3.
Preset towns take the same path: `FUN_00667ed0` splits a large DS1 into
8-by-8 rooms, and each room receives the slot word `FUN_00667970` built for
its cell.  The Rogue Encampment's Act 1 layout supplies walk slot 0, so the
35 checked rooms have `+0x28 & 0xff0 == 0x10` in the townW1 and
townE1 layouts.  `FUN_0066c220` also reads the level's Vis/Warp arrays to find
the destination level and its reciprocal slot.  d2d keeps those arrays and
the room words when `lay_camp_picks` reconstructs the split.  `camp_room_flags.py` compares the
35 room words and recorded `FUN_0066c370` near lists for map seeds 1-3; its
missing-table mutation is rejected.
The near list (FUN_0066c370) walks every slot those flags hold, a walk
across as a warp: FUN_0066c220 takes the slot's level's rooms holding a
slot of theirs naming this level, and for a walk only those under 6 tiles
away (FUN_0066be80); a close room without the bit isn't taken. d2d:
`near_list` (`test_room_near_flags`; `near_rooms.py` against
`test_room_near --near` on acts 1-5's outdoor levels, map seeds 0x1234
and 77, every list the same).

### Act 2's desert (FUN_0067f980, LevelType 16, levels 41–46)

FUN_00675360 picks the act's body (act 1 FUN_006807f0, 2 FUN_0067f980, 3
FUN_0067f450, 4 FUN_0067e890, 5 FUN_0067e600; level 134 runs act 2's).
The desert has no cliffs and no roads; contacts and borders as act 1 but:

- **Border column 2** (0x6f0630 / 0x6f0620): edges 364 + kind, corners 363
  + row (364..375); FUN_006743c0's border flag covers 4..15 and
  0x16c..0x177.
- **Exits**: no 0x400 cell; a pair of presets from 0x6f112c[dx + 2 + 2dy]
  (up 373 / 372, left 372 / 375, right 373 / 374, down 374 / 375) at the
  edge's middle and one step on.
- **Border substitution** FUN_006752a0(type, base) with the border base
  0x16c (act 1: 4): types 2, 1, 3 (FUN_0067f630).
- **Per level** (`x` in EDX, then `y, def, file, border` for
  FUN_006743c0):
  - 41 Rocky Waste: by Lut Gholein (its neighbour node's side 3: 0x16b at
    (0, h − 1), else 0x16a at (w − 1, 0)); subs; FUN_0067f670 (one
    anywhere: 41 / 42 0x184, 43 0x186, 44 0x19c, 45 0x185); 5 shrines;
    FUN_0067f470 {0x18b, 0x19b, 0x191, 0x192, 0x18f, 0x18e, 0x193}.
  - 42 / 43 / 44: FUN_0067f5c0 (one of eight rows of five `{def, file, x,
    y}` at 0x6f2390, `rand & 7`), subs, the one, (43: {0x18c, 0x18d}; 44:
    {0x19d, 0x198, 0x199, 0x19a}), the waypoint (FUN_00674b70), 5 shrines,
    then 42 {0x18b, 0x19b, 0x190, 0x18e} and every file of {0x194..0x197};
    43 {0x19b, 0x18f, 0x18e, 0x193}, every file of 0x18b twice; 44 {0x18b,
    0x190, 0x18e, 0x194, 0x195}, every file of 0x19b twice.
  - 45 Valley of Snakes: the one.
  - 46 Canyon of the Magi: nine `{def, file, x, y}` at 0x6f2610, 0x18a at
    (4, 4), subs, 5 shrines, {0x191, 0x192, 0x196, 0x197, 0x193}, every
    file of {0x188, 0x189}.
  - FUN_0067f470(list, n, every_file): `rand(n)` on the level seed starts
    it; each def in turn goes anywhere (FUN_00674730, file −1), or once
    per file.
- **Plain rooms**: DT1 mask 1 (FUN_006750f0 by LevelType: 2 → 0x44103;
  16, 22, 27, 28 → 1; 21 → 4; 30, 31 → 0x11); the stamps as act 1; then
  every floor cell without bits 0x3f0ff80 gets 0x100 (FUN_0067d2d0 by
  LevelType: 16 0x100, 21 0x120000, 22 0x100000, 27 0xa00000, 28
  0x1600000). LvlSub rows 7–9 are act 2's (waypoint, shrines, dunes /
  rocks / bones / palms).

d2d: `Gen::lay_desert`, `is_desert`, `border_base`, `kDesertExits`,
`kDesertRows`, `kCanyonRows` (outdoor.hpp). `diff_drlg.py 1-10 <41..46>
tiles units`: 10/10 each; act 1's outdoors unchanged.

### Plain rooms (OutRoom.cpp, FUN_0067d2d0)

A room is 0xec bytes (FUN_0066b3e0): allocating one steps the level seed
(+0x1c4) and seeds the room from its low word (FUN_00650e40: `{low,
666}`), stepped once more. A plain outdoor room (+0x48 = 1) keeps three
(w+1)×(h+1) grids of DS1 tile words in its data at +0x20: +0x00
orientation, +0x14 wall, +0x28 floor. Tile words are the DS1's own
(prop1 bit 1 = wall present, bit 2 = floor present, sequence bits 8..15,
style 20..25, 0x8000000 shadow); `& 0x3f0ff00 == 0` means plain style 0
/ sequence 0.

1. floor[0..7][0..7] = 0x40002 (grass);
2. act 1 only (FUN_00680c80): **roads** — a (w+3)×(h+3) mask over the
   room grown by one (origin room.x−1, room.y−1) gets every path segment
   from the outdoor record (+0x68 lists, +0x260 of them; nodes `{x, y, …,
   next@+0x10}`) drawn as a 2-wide Bresenham line (FUN_0067c8e0: err += 
   minor, step when err > major; the brush spans x on y-major lines, y
   otherwise). Then every mask cell set, for x 1..w+1 and y h+1..1
   (FUN_00680b10), takes its neighbour bits — 0 (x−1,y+1), 1 (x−1,y), 2
   (x−1,y−1), 3 (x,y+1), 4 (x,y−1), 5 (x+1,y+1), 6 (x+1,y), 7 (x+1,y−1) —
   through the 256-byte table at 0x6f2700; nonzero → floor[x−1][y−1] =
   seq << 8 | 0x82;
3. **LvlSub stamps** (FUN_006707a0) with {room, grids, type, theme, mask}:
   SubWaypoint (Levels.txt, LvlTypes +0x40) with the room's flag bits
   16..17 as the mask, SubShrine (+0x44) with bits 12..15, then SubType
   / SubTheme with the mask FUN_006706a0 rolled when the room was made:
   for each LvlSub row of the type in order, `rand % 100 < Prob[theme]`
   sets its bit (and ORs its Dt1Mask into the room's +0x50).

**LvlSub** rows (0x15c bytes, loader FUN_0061f500): Type +0, File +4,
CheckAll +0x40, BordType +0x44, Dt1Mask +0x48, GridSize +0x4c, then the
loaded DS1 at +0x50 and its grids; Prob[5] +0x11c, Trials[5] +0x130,
Max[5] +0x144. For each chosen row (FUN_006704e0 loads the DS1):

- CheckAll 0 (FUN_00670170), Max[theme] times: pick a group
  `rand(groups)`; spots x 1..w−gw, y 1..h−gh; Trials[theme] = −1 → list
  every spot, shuffle (count swaps of two rolls), try in order; else
  Trials random spots (`rand(w−gw)+1`, `rand(h−gh)+1`); first that fits
  gets stamped.
- CheckAll 1 (FUN_0066ff50): DS1 substitution type 1 stamps every group
  at every inner spot (1 .. w − gw) that fits; type 2 looks at every spot
  (0 .. w − gw) for an exact match of the group (FUN_0066fe00: the same
  orientation in every cell, each floor with bit 2 and wall with bit 1 the
  group has present with the same 0x3f0ff00 bits) and, `rand % 100 >
  Prob[theme]`, stamps variant `rand(group.variants)`, read (gw+1)·(k+1) to
  the right (FUN_0066fad0's source x; the objects still come from the group
  itself). No LvlSub row in 1.14d sets CheckAll (stubs.md), so this never
  runs on stock data; d2d ports it for data that does.
- fits (FUN_0066fcf0): every group cell with a floor (or a wall) needs a
  plain grass floor under it and no wall.
- stamp (FUN_0066fad0): floors SET | 0x80, walls and orientations SET
  where present, shadow tiles and the DS1's objects inside the group
  (FUN_0066fa10) go to the room.

DS1 groups (substitution type 1/2, v12+): `{x, y, w, h}` + `variants`
from v13. Stone.ds1 (type 1): 24 small stones; BorderMiddle.ds1 (type
2): pattern at x 0, variants to its right.

### Roads (FUN_00681420)

Points in act tiles; a cell's centre is `level + 3 + 8·cell`. Arrays of
0x14-byte `{x, y, byte dir}` in the outdoor record, n at +0x260 (≤ 6):
A +0x80 (ends), B +0xf8, C +0x170, D +0x1e8 (hub); `snap` (FUN_00680cc0)
moves a point one cell inward by its dir — 0: x = 8⌊x/8⌋+11, 1: y
likewise, 2: x = 8⌊x/8⌋−5, 3: y likewise, 4: unchanged (level-relative).

1. **Ends** (FUN_00680d70): per neighbour on the +0x264 list — the town
   (id 1) at (T.x+59, T.y+19) / (T.x+29, T.y+35) / (T.x+4, T.y+22) /
   (T.x+29, T.y+3) for side 0..3, dir = side; level 26 at (x+27, y+13)
   dir 1. Then every cell by the preset whose top-left it holds (+0x04)
   and its file (+0x2c bits 16..19), at the cell centre: Wild Border 1..4
   (defs 4..7) file 3 (the openings) → dir 3, 0, 1, 2; defs 24, 25 → 1,
   0; the bridge (28) file 1 → 2 if in column w−2; cave / Den entrances
   (51, 52) → file ≠ 0. Others don't count. B[i] = snap(A[i]).
2. **Hub** (FUN_00681000): one end → the middle cell; else the mean of
   the ends' cells (`Σ(A−level) / 8n`). Then rings r 0..7, offsets
   (−r,0), (0,r), (0,−r), (r,0) (0x6f2810 / 0x6f2800): the first in-grid
   cell free of 0x1b81 (FUN_00674200). Every D[i] = that cell's centre,
   dir 4. River levels (flag 0x10) take the bridge from FUN_0067fc20
   (`outdoor_river_bridge`, frontier-ring.md) instead: D.x = centre + 8,
   dir 0 when left of A[i], else dir 2. C[i] = snap(D[i]).
3. per end (FUN_006817d0), cells s = B/8, g = C/8: adjacent (|dx|+|dy| ≤
   1) → the list [s, g]. Else **IDA\*** (FUN_00681630) on a 900-node
   pool: h = min + 2·max of |dx|, |dy|; bound 1.5h, +5 per pass while
   below 1.5h + 35; pool exhausted → no road. A node is `{f, h, g, x, y,
   tries, turn row, dir, parent, child}`; dirs 0 +x, 1 +y, 2 −x, 3 −y
   (0x6f2854 / 0x6f2850). Step cost 2. Moving on: the goal, or a cell in
   the grid's rect, not a preset (+0x2c & 0x200), not on the node's own
   ancestry. A child's dir: d = goal-dir(cell → goal) / 2 (FUN_00678cf0:
   25-entry table 0x6f1518 by 5·cdx + cdy + 12, where the minor axis is
   squashed to −1 / (v & 1) when the major is ≥ 2× it and both clamp to
   ±2: {5,4,4,4,3, 6,5,4,3,2, 6,6,6,2,2, 6,7,0,1,2, 7,0,0,0,1}); its turn
   row 0x6f2840 + 4·((parent.dir − d) & 3) = {0,1,2,3}, {0,1,1,1},
   {3,2,1,2}, {0,3,2,1}; dir = d + row[0], each retry dir += next byte.
   A node gets 3 tries, the root (tries −1, row 0) 4; out of tries →
   back up to the parent's next; the root out → fail this bound. The
   list runs goal → start.
4. found → +0x2c |= 0x80 along it (FUN_0067c890), then (FUN_00681240,
   level seed): k = rand & 3; the goal node := C, the start node := B,
   every node between := centre + ((rand & 1) + 2) · (0x6f2820[k],
   0x6f2830[k]) — x rolled first, k = (k+1) & 3 per node (offsets
   {1,0,−1,0}, {0,1,0,−1}); A appended after B; D prepended before C
   unless its dir is 4.

Plain rooms then paint these polylines (see Plain rooms, step 2).

### Room tiles (RoomTile.cpp)

When a room is brought up (FUN_0061b730):

1. its DT1s (FUN_0066f240) into the 32-slot list at room +0x68: for each
   set bit i of the room's mask (+0x50) LvlTypes File(i+1) of the
   level's type, then Act1/Outdoors/Blank.dt1, Act1/Barracks/InvisWal
   and Warp.dt1. Plain act-1 wilderness rooms: 0x44103 → Floor, Trees,
   Objects, Stones, puddle — plus each chosen LvlSub row's Dt1Mask
   (FUN_006706a0); preset rooms: the LvlPrest Dt1Mask;
2. the room seed is reset to `{room +4, 666}` (FUN_0066ee40; +4 is the
   low word from allocation), then the room's own init — plain rooms:
   grass, roads and LvlSub stamps (above), which roll that seed;
3. the tiles (FUN_0066ee70): plain rooms (FUN_0067d710) walk the wall
   grid (+0x14, orientations +0x00), then the floor grid (+0x28,
   orientation 0); preset rooms (FUN_00666ac0) walk each floor layer,
   then each wall layer, then the shadow — over the room's slice of
   the DS1, one row/column more when the room sits on the preset's
   right/bottom edge and LvlPrest KillEdge is set. Grids are
   (w+1)×(h+1), row by row.

Per tile word (FUN_0066e9b0; style = bits 20..25, sequence 8..15):
orientation 10/11 with style > 7 is skipped; style 30 sequence 0/1 on
a floor is hidden; a floor (bit 2) picks with orientation 0, a wall
(bit 1) with its orientation — orientation 3 also adds a second tile
picked with orientation 4 — and a shadow (0x8000000) with orientation
13. FillBlanks on a preset's first floor layer fills empty floors with
0x1e00000 (0x1e00100 on level 74).

**Pick** (FUN_0066d820(room, orientation, word)): up to 40 tiles with
that orientation / style / sequence, from the room's DT1s in list order
(FUN_00604ae0), each DT1's list for that key coming from its 128-bucket
hash (FUN_0060d040; bucket (2·style − orientation + sequence) & 0x7f,
node `{style, sequence, orientation, tiles, next}`) in **reverse file
order**, because loading (FUN_0060a440 → FUN_0060cfa0) inserts at the front; total = Σ rarity (tile
+0x20); r = `rand(total)` on the room seed (no roll when total is 0);
the first tile whose running rarity sum reaches r + 1 (a single
candidate is taken as is). None
at all → orientation 10, style 0, sequence 0; still none → fatal.

**Plain-room details** (checked against game.exe tile for tile):

- The room seed isn't reset between the room's init and its tiles: the
  picks continue from wherever grass, roads and LvlSub stamps left it.
- A stamp's shadow cells (0x8000000) are picked at stamp time
  (FUN_0066fad0 → FUN_0066e060, orientation 13) into the room's shadow
  list, so they roll the room seed between stamps.
- The plain room's mask is 0x44103 OR'd with each LvlSub row
  FUN_006706a0 chose (Dt1Mask; Swamp adds 0x400000).
- After init, FUN_0067c600 ORs 4 into every edge cell of the wall and
  floor grids (rows 0 and 8, columns 0 and 8, of the 9×9 grids).
- A word with bit 4 is an edge tile other rooms may share (FUN_0066e940):
  the near rooms (FUN_0066bc20: this level's rooms, list order, less than
  6 tiles apart on both axes, then bubble-sorted by FUN_0066bbc0 so a room
  wholly left of or above the one before it moves ahead) are searched,
  skipping itself, for a tile at that spot in one of their edge chains
  (FUN_0066e4c0: rooms already up, point inside the room's rect edges
  inclusive, floor chains for orientation 0, not orientation 4, shadow
  bit only against shadows, and the tile's flags bits 14..16 clear or
  one more than the word's bits 18..19 — FUN_0066db20 ORs each sharer's
  layer + 1 in, so a tile two layers share stops matching either; an
  orientation 3 merge ORs 0xc000). None → FUN_0066e620
  picks it (rolling this room's seed) and chains it. Found →
  FUN_0066e740 keeps the neighbour's tile unless its word had 0x80, or
  the orientations merge (tables 0x6ef620, 0x6ef574) to something else,
  or it's a style-30 / sequence-0 floor, when it re-picks and overwrites
  the neighbour's tile — on the neighbour's seed and DT1s (FUN_0066d820
  with ECX = the tile's room, 0x66e8f2; an added orientation 3 wall's
  pick at 0x66e87c is this room's). The neighbour's seed has already
  stepped once for its room1 (the walk's end), and every such re-pick
  moves it on.
- So edge tiles, and everything picked after them in the room, depend on
  which rooms are up first. The game brings rooms up as the player gets
  near; d2d builds in the level's room list order (newest first, i.e. the
  reverse of the cell order they were made in), then, as the player brings
  rooms up (`relevel`), lays each room onto the rooms up then
  (`drlg::RoomLayer`, `lay_up`). A room not up keeps that first lay.
- Act1/Outdoors/Trees.ds1 (v12) declares 14 substitution groups and ends
  12 bytes into the 14th; FUN_00665950 reads past its buffer. In the
  emulator that's zeros (a 0×0 group that stamps nothing); on real
  hardware it's whatever follows the allocation.

**Preset-room details:** the room keeps a (w+1)×(h+1) slice of every DS1
layer (presets' DS1s include the shared edge row and column), FUN_006667d0
ORs 0x84 into every edge cell (walls layer 0, floors, shadow) and the
layer's index << 18 into wall layers past the first and every floor layer
(FUN_0067c590 with op 0, OR), and the walk (FUN_00666ac0: floor layers, the first
with FillBlanks, then wall layers, then the shadow) is one short
where KillEdge is set and the room sits on the preset's right / bottom
edge. FillBlanks: an empty floor cell inside the room picks style
30 sequence 0 (0x1e00100 on level 74). The room seed is fresh
(`{room +4, 666}`): nothing between reset and walk rolls it. A hidden
warp tile (orientation 10/11, style = warp slot ≤ 7) makes the warp unit
(FUN_0066e1c0) and, when the slot's LvlWarp row has LitVersion, a 2×2
lit floor up-left of it (FUN_0066e360: style = the tile's sequence,
sequences 4..7, offsets 0x6ef554). A visible one (FUN_0066e260, not
on level 133) keeps its wall; at sequence 0 or 4 it places the warp unit
and stops there if that fails; then a LitVersion slot adds a twin wall
at the same spot, sequence | LvlWarp Tiles << 8 (the cliff cave's
lit mouth).

**Animated presets** (LvlPrest Animate, preset +0x14; Act 4's lava 836..862):
FUN_0066d290 counts, per layer, the extra entries animated keys need (a
key's first candidate with DT1 header +6 & 0x100) and flags the room
0x8000000; after the walk FUN_0066d700 runs FUN_0066d440 (DrlgAnim.cpp) on
the walls, then the floors, then the shadows, as listed so far: each
animated tile becomes its key's candidate with rarity 0, and the ones with
rarity 1..n−1 (the frames; n the key's candidates) follow it onto the same
list, flagged 8, at the same spot. The pick before it still rolled the
room seed. d2d: `level_room_tiles` (`Preset::animate`).
Each frame is a new entry past the end of the room's wall / floor / shadow
array (the entry at index count, count + 1: FUN_0066dc50, FUN_0066def0,
FUN_0066df40 with a null link, so the frame joins no share chain), made from
the same word as its key (FUN_0067c570), so it has the key's draw group. The
floor draw (FUN_004de730, then FUN_004de410 per entry: it skips flags & 0x408)
walks each near room's array in index order, group (flags >> 14 & 7) 1 then
2, so the shown frame draws in its own place, after the room's other tiles of
its group, not in frame 0's. d2d: `animated_tile` (gamedata.cpp) draws the
shown frame at its own pick (`lay_tiles` lists a room's tiles in array order).
The tick is one client frame: FUN_0044c790 → FUN_0061aef0 → FUN_0066d410,
the frame DAT_0070ef1c (0x28 ms). The floor pass (FUN_004de730) walks the
near rooms of the player's room (FUN_004646a0) one by one, each room's whole floor array
(FUN_00619660) in index order, group 1 then group 2. The group is the
entry's flags >> 14 & 7, each layer that lists the tile OR'ing in its DS1
layer (word bits 18..19) + 1 (FUN_0066db20), so a tile two layers share is 3
and this pass skips it. d2d: `world_view` walks `near_rooms` of the player's
spot the same way (`Level::room_tiles`, `Level::Pick::group`,
`tests/game/test_floor_groups.cpp`), then draws the cells no near room
listed cell by cell (a wide view reaches past them). Re-check:
`python3 tools/ghidra/fn.py 004de730`.

**FillBlanks** is the preset's own flag (LvlPrest FillBlanks, preset
+0x1c): 34 rows have 0, Act 4's lava among them; their empty floors stay
empty. d2d: `Preset::fill_blanks`.

**Preset units at bring-up** (FUN_00667890 → FUN_00667620): the roll is on
the room's whole seed (room +0x14: its allocation step's low and high),
outdoors too — the 1-in-2 MonPlace group50 roll reads the high word's
parity (found on the Mesa's 24x24 presets).

Room tiles as game.exe keeps them (room +0x54): walls +0x08 count /
+0x14 array, floors +0x0c / +0x1c, shadows +0x10 / +0x24; 0x30-byte
entries with room-relative x, y at +0x08, +0x0c, the tile header at
+0x18 and the orientation at +0x1c. A tile header points into its DT1's
loaded file (0x60-byte records from `buf + 0x110`, rarity at +0x20);
The block itself is made by FUN_0066eea0 (ECX = room), the first call of
each room's tile walk (FUN_0067d710, FUN_0067d2d0, FUN_00666ac0): if
room +0x54 is 0 it takes 0x2c bytes from the allocator FUN_0040b430 (assert
file `.\DRLG\RoomTile.cpp`, line 0x533) and zeroes them; a room that already
has one keeps it. Re-check: `python3 tools/ghidra/fn.py 0066eea0`.

The entry arrays are made by FUN_0066eee0 (ECX = room), called by FUN_0067d710
and FUN_00666ac0 after their counting passes. The block's +0x18, +0x20, +0x28
are capacities (entries to make), not the filled counts +0x08, +0x0c, +0x10:
for each, if non-zero it takes `capacity * 0x30` bytes from FUN_0040b430
(assert file `.\DRLG\RoomTile.cpp`) and zeroes them: +0x18 → walls array +0x14
(line 0x545), +0x20 → floors array +0x1c (0x54b), +0x28 → shadows array +0x24
(0x551). Only the shadows are guarded (`+0x24 == 0`); walls and floors are
allocated again if called twice (the old array is not freed). Once the tile
walk has filled the arrays FUN_0067d710 overwrites the capacities with the
filled counts (+0x18 = +0x08, +0x20 = +0x0c, +0x28 = +0x10). d2d keeps tiles
in a vector (`BuiltRoom::tiles`), so the allocation has no d2d counterpart and
nothing to disagree with. Re-check: `python3 tools/ghidra/fn.py 0066eee0`.

The capacities come from two counting passes on a plain room (FUN_0067d710:
FUN_0066edb0 once, FUN_0066ece0 twice), over the (w+1)x(h+1) cells
(`+0x3c`/`+0x40`, +1 each unless the skip argument is set).
FUN_0066ece0 counts per cell word: `& 1` → +0x18, `& 2` (or, with its
`shared` argument, the cell inside a neighbour rect, FUN_0066b980) → +0x20,
`& 0x8000000` → +0x28. These are the same bits d2d's `word` lambda tests
(`room_tiles.hpp`: `& 2` floor, `& 1` wall, `& 0x8000000` shadow), so d2d
agrees. FUN_0066edb0 adds to +0x18 for every cell whose orient (FUN_0067c570,
a pure grid read) is 3, 10 or 11. Its `+0x20 += 6` branch is unreachable:
it re-reads the same cell and the value is 10 or 11, so `>= 0`. Counts are
upper bounds (an orient-3 cell also adds the extra orient-4 tile in d2d's
`add(0, x, y, 4, ...)`, which is what the orient pass is for).
Re-check: `python3 tools/ghidra/fn.py 0066ece0 0066edb0 0067c570`.
Loaded DT1s are a list at 0x8adbb4 `{name[0x104], buf, lib, next}`,
cached by name. One it can't open is fatal: FUN_00600790 reads it
(FUN_00516e46 reports "Error opening file: %s"), and FUN_0060a390 exits
through FUN_00681e09(-1) unless the header's version is 7. So game.exe
never lays a room with a DT1 missing; d2d's camp keeps load_town's first
match then (`finish_level`), a fallback for incomplete MPQs only.
Re-check: `python3 tools/ghidra/fn.py 00600790 0060a390 00516e46`.

## Act 3's jungle (FUN_0067f450, levels 76–78)

Act 3's outdoor build: contact spans (FUN_00675770), then FUN_0067e910
(the jungle), FUN_0067f190 (Kurast), FUN_0067f3b0 (Travincal); no
borders. The neighbours are act 3's edge-sharing levels (FUN_006775c0:
each pair of 75..83 whose rects touch on one axis and overlap on the
other, FUN_0066b880 with −1, into each level's first free Vis slot,
others in id order).

FUN_0067e910 lays the level's 2x6 cells (act3_layout) at cell (col·4,
row·4) through FUN_006743c0 (EDX x; stack y, def, file, border 0):
first `rand(specials == 3 ? 6 : 2)` on the level seed (+0x1c4) picks a
row of 0x6f2328 (the six orders of 0, 1, 2); a clearing (Def > 574)
moves to its level's set (0x6f2240: 76 +0, 77 +10, 78 +20) with the
next file of that row; other Defs roll their file (−1). The Spider
Forest's bottom row is the Jungle Head (573, file 1 when the last cell
is empty), the Flayer Jungle's top row the Tail (574, file 1 when cell 1
is empty); both take the whole row.

The finish's plain rooms (the empty cells) by LevelType (FUN_006750f0 /
FUN_0067d2d0): DT1 mask 2 → 0x44103; 16, 22, 27, 28 → 1; 21 → 4; 30, 31
→ 0x11; ground ORed into unclaimed floor cells: 16 0x100, 21 0x120000,
22 0x100000, 27 0xa00000, 28 0x1600000, 31 0x600000 on level 117 only.

d2d: `Gen::lay_jungle`, `act3_outdoor_level`, `plain_dt1_mask`;
`diff_drlg.py 1-10 76|77|78 tiles` 10/10, rooms 10/10, units 5/5.

## Kurast and Travincal (FUN_0067f190 / FUN_0067f3b0, levels 79–83)

After the jungle's pass, FUN_0067f190 lays Kurast's walls by level (cw, ch
the level's cells; R = cw−1, B = ch−1; `roll` the act's +0x474 bit):

| level | function | base | top gap | bottom gap |
|---|---|---|---|---|
| 79 Lower Kurast | FUN_0067ead0 | 0x25d | roll ? 1 : cw−2 | R/2, two cells wide |
| 80 Bazaar | FUN_0067ec30 | 0x26b | roll ? cw−2 : 1 | roll ? 1 : cw−2 |
| 81 Upper Kurast | FUN_0067ed70 | 0x27c | R/2, two cells wide | roll ? cw−2 : 1 |

Each (FUN_006743c0, file −1): the top row x 1..R−1 base (+8 at the gap),
the bottom row base+1 (+8 at its gap); the Bazaar lays both rows in one
loop (top x, bottom x), the others row by row; a "two cells wide" gap
skips the cell after it. Then each y 1..B−1 base+2 at (R, y) and base+3 at
(0, y); corners base+5 (0,0), base+4 (R,0), base+7 (0,B), base+6 (R,B).

Then the inner presets (EBX = cw−4, EDI = ch−4; FUN_00674730 is
anywhere(def, file, 0, 0xf)):

- 79: anywhere 0x277 file 0; scatter (0x26a, 0x26a, 4), (0x268, 0x269,
  0), (0x267, 0x267, 0).
- 80: place 0x275 file 0 at (3, 3), file 1 at (cw−4, 3); anywhere 0x276
  file 0, 0x276 file 1, 0x277 file 0; scatter (0x27b, 0x27b, 4), (0x279,
  0x27a, 0), (0x278, 0x278, 0).
- 81: place 0x286 file 0 at (3, ch−4), file 1 at (cw−4, ch−4); anywhere
  0x287 file 0, 0x287 file 1, 0x277 file 0; scatter (0x28b, 0x28b, 4),
  (0x289, 0x28a, 0), (0x288, 0x288, 0).
- 82 Causeway: 0x28c file 0 at (0, 0).

Scatter (FUN_0067eed0, ECX rec, EDX low, stack high, most; OutJung.cpp):
every cell of the level (cw·ch, not the inner ones; grid +0x5c / +0x60)
listed (i % cw, i / cw) and shuffled as the inner shuffle; each in order
rolls def = low + rand(high − low + 1) (stepping even for a range of 1),
and where fits(def, 0, 0xf) places it (file −1); stop once `most` (> 0)
are placed.

FUN_0067f3b0, Travincal (83) only: 0x28d..0x28f at (0, 0), (2, 0),
(6, 0), 0x290..0x292 at (0, 4), (2, 4), (6, 4), file −1.

d2d: `Gen::lay_kurast`, `kurast_walls`, `scatter`; `diff_drlg.py 1-20
79..83 tiles` 20/20 each.

## Maze levels (DrlgType 1) — FUN_00673b30

The level's maze row (LvlMaze by level, FUN_0061f490: `{level,
rooms[3] by difficulty, SizeX, SizeY, Merge}`, the level's +0x14) sizes
every maze room. All rolls are on the level seed unless a room's seed is
named; a room's seed is set when it's allocated (FUN_0066b3e0, stepping
the level seed, as outdoors).

1. **First room** (FUN_00673b30): allocated, SizeX × SizeY, centred in
   the level ((level w − SizeX) / 2), added to the level's list
   (FUN_0066b970, at the front).
2. **Grow** (FUN_00671210, LevelTypes 3, 4, 7, 8, …): while the level has
   fewer rooms than `rooms[difficulty]` (×3 for the act's boss-tomb level,
   ×2 for its staff-tomb level, act 2 only): pick room `rand(n)` from the
   list (FUN_006711a0); roll **that room's** seed & 3 for a side (0 left,
   1 above, 2 right, 3 below); if it isn't special: allocate a room, put
   it against that side (FUN_00670880) and keep it only if it overlaps no
   room but that one (else freed, the level seed step stays spent). Kept:
   link both ways (FUN_0066b5e0: side, and (side − 2) & 3 back; links go
   to the front of a room's list, FUN_0066b560); then merge (FUN_00670c70):
   every non-special listed room sharing an edge with it (gap < 1 on both
   axes, not just a corner) and not yet linked rolls its own seed
   % 1000 < Merge and, if FUN_00642240 gives a side, gets linked and its
   preset redone; then the new room is added and both rooms' presets are
   redone.
3. **Preset by links** (FUN_006709b0): mask 1 left, 8 above, 2 right, 4
   below; act 1 caves (LevelType 3) take def 0x34 + mask (53 Cave W … 67
   Cave NSEW), file −1. The stack flag sets the preset's flags bit 1 (value
   2, the special mark) when 0 and clears it otherwise; a def of 0 writes
   nothing. EBX is the room, EAX comes back as the room, and a LevelType
   outside the 20 it handles (3 4 7 8 0xa 0xd 0xe 0xf 0x11 0x12 0x13 0x16
   0x17 0x18 0x19 0x1c 0x20..0x23) is fatal (FUN_00408090(0x160)). Others:
   def = mask + 0x6c, 0xa7, 0xcd, 0x101, 0x12d, 0x19d, 0x1e1, 0x1fd, 0x2f1,
   0x298, 0x2c0, 0x344, 0x422 for types 4 7 8 0xa 0xd 0x11 0x12 0x13 0x16
   0x18 0x19 0x1c 0x22; tables for 0xe 0xf 0x17 0x20 0x23. Run:
   `tools/emu/drlg_room_helpers.py` (11,088 cases: LevelTypes 0..0x25 and four larger values; its model
   reads the tables from game.exe, FUN_00670810 runs for real); no d2d
   comparison.
4. **Special rooms** (LevelType 3, FUN_00672550): k = rand & 3; records
   `{def to replace, def to set, file, side}` at 0x6ef8a8 + 0x10 k (the
   entrance: 60→86 below, 54→84 left, 56→85 above, 53→83 right), then
   0x6ef8e8 (Den of Evil: → 98 / 96 / 97 / 95) or 0x6ef928 (other caves),
   plus 0x6ef968 for level 9 and 0x6ef9a8 for level 10; k = (k + 1) & 3
   after each. FUN_006724e0: the first non-special listed room with that
   def becomes the special; none → FUN_00670eb0 puts a new room on that
   side of the first listed non-special room it fits beside (allocating,
   and freeing on a miss, per try), links it, redoes the anchor's preset,
   and makes the new room the special.
5. FUN_00642590 moves every room so the rooms' top-left is the level's.
6. **Theme rooms** (FUN_006735f0, not level 8): base by LevelType (3 →
   0x34, 4 → 0x6c, 7 → 0xa7, 8 → 0xcd, 10 → 0x101, …); at = rand % 15; a
   0..14 permutation gets 15 swaps (two rolls % 15 each). Up to
   max(2, rooms / 5 + 1) rooms over rooms × 2 tries: each try takes the
   first unmarked listed room with def == base + perm[at] (def += 15,
   file −1, marked), then at = (at + 1) % 15.
7. **Presets** (FUN_00673a60, list order): FUN_00666ed0 rolls
   rand(Files) for the file; a room with a fixed file keeps its own, a
   plain cave (0x34 < def < 0x44) takes the level's rotation for that def
   (FUN_006738c0: first use rand(Files), then +1 each time, list at level
   +0x1cc), a special keeps the roll. FUN_00667ed0 then makes the rooms:
   one when the preset is under 13×13, else one per 8×8 block (rows, then
   columns), each allocated in turn.
   Before that FUN_00667970 walks every wall layer of the whole DS1 once:
   a warp wall (orientation 10/11, style < 8, sequence 0 / 4 or hidden)
   ORs 0x10 << style into the 8×8 cell (x / 8, y / 8) it lies in (cell 0
   when FUN_00667ed0's last argument makes one room), and style 30..33
   tiles go on the level's start list (+0x1d8). Each room takes its own
   cell's flags, so d2d's walk of each room's own cells
   (`room_tiles.hpp`, `vis` / `starts`) gives the same rooms the same bits.
   With LvlPrest Pops, orientation-10/11 walls of styles 8..29 are
   roof-pop zone markers, collected
   into the preset's +0x40..+0x50 arrays (walls.md "Roofs pop";
   `pops.hpp`).

**Act 2's mazes** (FUN_00673b30 by LevelType; 2026-10-10):

| type | before the grow | grows | specials | themes / rotation |
|---|---|---|---|---|
| 13 sewers | ring (FUN_00670f60(2)) | yes | FUN_00672810 | both, base 0x12d |
| 14 harem, 15 cellars | ring | no | none | neither |
| 17 tombs | three arms off the first room (FUN_006718c0) | yes (×3 the boss tomb, ×2 the staff tomb) | FUN_00672be0 | both, base 0x19d |
| 18 lair | ring | yes | FUN_00672dc0 | rotation only, base 0x1e1 |
| 19 Arcane Sanctuary | FUN_006719f0 | — | FUN_00672e50 | neither |

**Act 3's mazes** (2026-10-13):

| type | levels | before the grow | grows | specials | defs by links / themes / rotation |
|---|---|---|---|---|---|
| 22 Durance | 100, 101 | ring 2 | yes | FUN_00672f60: 0x6f0238; 101 also 0x6f0278, 0x6f02b8; 100 0x6f02b8 | 0x2f1 + mask, themes, rotation |
| 23 spider caves | 84, 85 | ring 2 | no | none (no roll) | table 0x6ef758 + 8 (12-byte rows: masks 5, 6, 9, 10 → 659..662); 84's 662 → 664, 85's 661 → 663 |
| 24 Flayer Dungeon, Swampy Pits | 86..89 | ring 2 | yes | FUN_00672ea0: 0x6f0138, 0x6f0178 | 0x298 + mask, themes, rotation |
| 25 sewers | 92 | ring 5, then four ring rooms made special (0x2c5 → 0x2df, 0x2c6 → 0x2e0, 0x2c9 → 0x2e1, 0x2ca → 0x2e2: the first non-special of each; asserts 0x849..0x84c when missing) | yes | FUN_00672f00: 0x6f01b8, 0x6f01f8 | 0x2c0 + mask, themes, rotation |

The ring (FUN_00670f60(n)): n − 1 rooms up, n − 1 left, n − 1 down, n − 2
right, each the usual step from the last room placed (one that won't fit
is freed and the chain goes on from the last), then the last linked right
to the first and both presets redone. The specials functions roll `next
& 3` once and run FUN_006724e0 per table, the turn moving on after each.
The treasure rooms (90, 91), the second sewer level (93), the six temples
(94..99) and the Durance's third level (102) are DrlgType 2 presets.
The Kurast Sewers' first level has five warp slots: Vis0 / Vis1 the
Bazaar (80), Vis2 / Vis3 Upper Kurast (81), Vis4 the second level, and
its four ways up are visible warp walls (FUN_0066e260: a unit, no
0x800000) whose LvlWarp ids repeat (58, 59, 58, 59). A wall's slot is its
style, not its unit's id; read off the id, the ways to 81 took 80's slots,
WarpDist (2025) left their rooms out of the entrances and monsters spawned
by them. d2d: `BuiltRoom::wall_warps`.
d2d: maze.hpp (`kAct3Specials`, `kSpiderDefs`, `kSewer92Specials`, the
ring); `diff_drlg.py 84..102`: rooms 20/20, tiles, units, monsters 5/5.

- **The Arcane Sanctuary** (74, FUN_006719f0, 2026-10-11): a roll `& 3`
  (the rotation), then four arms off the first room (12×12 rooms), arm a
  by side u = a: two rooms on u, one on u + 3, four on u, one on u + 1
  (A), a dead end on u from A, one on u + 1 from A (B), two on u + 2 (C),
  a dead end on u + 3 from C, two more on u + 2; each the usual step
  (FUN_0066b3e0 / FUN_00670880 / FUN_0066b5e0 / FUN_00670c70 /
  FUN_0066b970, defs 0x1fd + mask). The 13 kept rooms of each arm take
  file (a + rotation) & 3, the first room 4; the two dead ends keep none, so the preset step rolls rand(1) = 0 (their defs have Files 1). No
  grow. The special (FUN_00672e50): a roll `& 3`, one row of 0x6f00f8
  (`{517, 528, −1, 3}`, `{511, 526, −1, 0}`, `{513, 527, −1, 1}`,
  `{510, 525, −1, 2}`). d2d: `generate_maze` type 19;
  `diff_drlg.py 1-20 74`: 20/20, tiles / units 10/10.
- **Defs by link mask** (FUN_006709b0): base + mask for 13 / 17 / 18 / 19;
  14 and 15 read 0x6ef758 / 0x6ef75c (12-byte rows by mask, 0 = no
  change: only masks 5, 6, 9, 10 have rooms). The cellars set a file: level
  52 def 0x169 → 2, level 54 def 0x169 / 0x167 → 3.
- **Tombs**: a roll `& 3` is the first arm's side, each arm the next
  side; the first room becomes the entrance facing the side left
  (0x6ef888[side]: 447 / 444 / 446 / 445), special. Claw Viper Temple 2
  (61) is that one room, def 0x1e0, no grow, no specials. FUN_00672be0
  starts its turn from the entrance def (0x1bc → 3, 0x1bd → 1, 0x1be → 0,
  0x1bf → 2; no roll) and runs the tables (16-byte `{from, to, file,
  side}` × 4 by turn): 55–58 0x6efe28, 57 0x6efe68, 59 / 61 0x6efea8,
  66–72 but the boss tomb 0x6efea8, 59 0x6efee8, 60 0x6eff28, 59 / 61
  0x6eff68, the boss tomb 0x6effa8, the staff tomb 0x6effe8.
- **Sewers** (FUN_00672810): two rolls, the first's `& 1` picking level
  47's last side (1 above / 3 below), the second's `& 3` the turn. 48:
  0x6efce8, 0x6efd68, 0x6efd28; 49: 0x6efce8, 0x6efda8; 65 (Ancient
  Tunnels): 0x6efce8, 0x6efde8. Level 47 builds its own: from the topmost
  room a room fits above (FUN_006723e0, FUN_00672340's probe only for a
  candidate that beats the best) two rooms up, then special 0x14d file 0
  to the left (FUN_00670de0: no merge); from the rightmost a room fits
  beside on the right (FUN_00672460) two rooms right, special 0x150 file 0
  on the rolled side, one plain room past it (no merge); then 0x6efd28.
- **Lair** (FUN_00672dc0): a roll `& 3`; level 64 takes 0x6f00e8 (one
  record), turn 3, 0x6f00d8, else 0x6f0068[turn]; then 0x6f0028[turn].
- **Doors** (FUN_0066d9e0, table rows 13–22): 51 (291 / 290), 52–54,
  the tombs 55–61 / 66–72 (objects 92 / 91), the lair 62–64. Objects 0x5b /
  0x5c are made unless rand(3) on the room's seed (the tiles' seed, +0x14)
  is 0; the tile's flagged either way, so a door shared with a neighbour is
  made by whichever room comes up first — game.exe's tomb doors depend on
  the order the player brings rooms up (d2d: list order).

d2d: `generate_maze` (maze.hpp: `kAct2Specials`, `kTombEntrance`,
`kHaremDefs`, `maze_themes` / `maze_rotates`), `MazeDef::boss_tomb` /
`staff_tomb`; `kDoorLevels` / `kDoorRows` (room_tiles.hpp).
`ORDER=list diff_drlg.py 1-5 <level> tiles units`, levels 47–73: all 5/5;
the grids 1-10 too.

A **preset level** (DrlgType 2, FUN_00668100) is one preset: the first
LvlPrest row with that LevelId (FUN_0061f0e0), its file rolled on the
level seed (FUN_00666ed0) unless the level's record (+0x14 [1]) already
holds one, then FUN_00667ed0 (a sizeless preset takes the level's size).
Only Courtyard 1 (27) is set ahead: the act layout (FUN_00677180) rolls
it on the act seed from the side the Black Marsh went — above 2 −
(rand & 1), below ~rand & 1. A level with a Depend sits at its OffsetX /
Y plus that level's (FUN_00642d10: 27 on 26, 33 on 32).

Tile quirk (FUN_0066e360, FUN_0066e260): the room keeps a record per
LvlWarp id (room +0x4c) with a tile list linked through tile +0x20 — the
same link the edge-sharing chains use. A hidden lit warp, after its 2×2
lit floor, puts every unlit warp floor in the room (DT1 style = the
warp's seq, sequence < 4) on it; a visible warp wall (FUN_0066e260) puts
itself on it. Either cuts the chain it was on, so a later room's
FUN_0066e4c0 misses the tiles past it and adds its own copies (L23).
The lit tiles (the 2×2 floor, a wall's twin) go on the record's second
list, +0x14, with flag 8: hidden until the cursor takes the warp
(cursor-units.md "The pick's order", FUN_0066ab90). d2d: `BuiltRoom::warp_tiles`.

**Room rect test** (FUN_0066b9d0, 65 bytes, fastcall `(rect, x, y)`, rect
= four ints {x, y, w, h}): true when `rx <= x <= rx + w` and `ry <= y <=
ry + h`, both ends inclusive, so a room of w x h tiles holds (w+1) x (h+1)
points. FUN_0066c3d0 (wall flood), FUN_0066c870 (wall cells), FUN_0066cf60
(border join) and FUN_0066e4c0 (edge sharing) call it; d2d inlines it as
`x >= room.x && ... && x <= room.x + room.width` (room_tiles.hpp). Run
against a model in `tools/emu/drlg_small.py` (see "Small DRLG helpers").

**Doors** (FUN_0066d9e0; d2d's `relevel` makes the units again in the
rooms' order, so a shared edge's door is the first room's): an orientation 8 / 9 wall makes a door unit —
hidden (FUN_0066e9b0, no tile), newly added (FUN_0066dc50 ->
FUN_0066db20), or shared with a neighbour after the merge (FUN_0066e740,
also when the neighbour's tile has flags & 1). FUN_0066d960 finds the
row: 0x6eefc8 `{level, first, last}` (inclusive), then 0x6ef188 28-byte
rows `{style, seq, orientation 9, id, type, dx, dy}` matching the word's
style / seq. The unit sits at (x − room x)×5 + dx, (y − room y)×5 + dy,
dropped when outside the current room; type 1 is a monster (mode 1),
objects 0x5b / 0x5c roll 1 in 3 on the room seed (FUN_0045c390). A made
door sets the tile's flags |= 0x20 so the room sharing it doesn't repeat
it. Act 1: Barracks / Jail rows 0–3, Tristram 4–6, Monastery / Outer
Cloister 5–9, Catacombs 10–11 (+12 on 37), all objects.

d2d: `components/drlg/maze.hpp` (`generate_maze`, `generate_preset`). The Den of Evil
(LvlMaze Rooms 1) is the first room, the entrance and the Den's own room:
three 24×24 caves, 27 rooms. 1.14d's LvlMaze.txt has one Rooms column
(the game reads the .bin); d2d uses it for every difficulty.

## Preset units (Preset.cpp)

A room's unit list (room +0x5c, `{mode, id, x, next, path, type, y,
flags}`, FUN_0066bf30, new units at the front; x, y subtiles from the
room's corner) is what the server spawns from. Sources, in the order
they're added:

- A DS1's units as its loader lists them (FUN_00665950, file order, each
  put at the front): type 1 monsters (v5+) through MonPreset for the DS1's
  act (`monpreset.bin`: count, then `{act, kind, u16 id}`, compiled from MonPreset.txt as "MonPreset from the .txt" below; kind 1 MonStats
  row, 2 superunique → MonStats rows + i, 0 MonPlace → + superuniques + i),
  mode 1; type 2 objects (v6+) through the act's table at 0x748ad8
  (`components/drlg/obj_preset.hpp`), ids ≥ 150 less 150; flags from v6.
  Row counts are the .bin's: 734 MonStats, 66 SuperUniques (the .txt
  files' Expansion rows don't count).
- A preset copies them into its record the first time one of its rooms
  comes up (FUN_00667890 → FUN_00667620, each copy put at the front
  again, so the record runs in file order; a maze did this at
  generation, FUN_00667970). Some ids only stay on a roll of the room
  seed (outdoors) or the level seed (maze): monsters 0xcc, 0xcd, 0x173,
  0x174 (1 in 3), MonPlace 0x21 (3 in 4), 0x22 (1 in 2), 0x23 (1 in 4),
  objects 0xc4, 0x105 (1 in 2), 0x245 (3 in 4).
- Then, the first time: the Blood Moor's border openings (defs 4..7 file
  3) get Flavie (MonStats 266, mode 1) at the preset's centre
  (FUN_006664a0), at the front.
- The room's preset init takes the record's units inside its rect
  (FUN_00666710, record order, each put at the front of the room's list).
- LvlSub stamps (FUN_0066fa10): the stamp DS1's units strictly inside the
  group, moved to where the group went.
- Warp tiles (FUN_0066e1c0): a type-5 unit, id the slot's LvlWarp Id,
  at the tile (×5) plus LvlWarp OffsetX / Y, unless the tile is on the
  room's far edge.

d2d: `components/drlg/units.hpp` (`ds1_units`), `room_tiles.hpp`
(`BuiltRoom::units`); the app makes them objects, NPCs and monsters
(`load_npcs`, `load_monsters`).

**The DS1 cache (FUN_00665f40).** The preset's DS1 is loaded once per
file name. Under the critical section DAT_0096d610 it walks the list at
DAT_0096d60c (nodes 0x110 bytes: name[0x104], refcount +0x104, DS1 ptr
+0x108, next +0x10c; byte-exact, case-sensitive compare). A hit does
InterlockedIncrement on the count and returns the cached 0x5c-byte DS1;
a miss allocates the node and the zeroed 0x5c record (`.\DRLG\Preset.cpp`
lines 0x4e0, 0x4e1), copies the name, sets the count to 1, puts the node at
the list's head and loads the file with FUN_00665950. Callers: FUN_00667890
(a preset's first room, def path at +0x44), FUN_00667970 (maze),
FUN_0061ebb0, FUN_0061f500, FUN_006704e0. d2d reads the DS1 on every call
and keeps no cache; the unit lists are copied out of it (FUN_00667620), so
the result is the same. Cited from decompilation only, no oracle run.

**The DS1 file layout (FUN_00665950, `.\DRLG\Preset.cpp`).** Read from the
decompile and the asm at 00665a40..00665b00. The loader does not copy:
the file is read in place and the
DS1 record keeps pointers into it. Field order and version gates, `v` the
file's version:

1. `v`, width-1, height-1 (cells = (w+1)·(h+1)); v >= 8 the act (game.exe
   clamps it to at most 4; d2d adds 1 and does not clamp); v >= 10 the
   substitution type; v >= 3 a count then that many NUL-terminated names;
   v 9..13 skip 8 bytes.
2. v < 4: no counts; five streams: wall tile words, floor, orientation, a
   fourth (substitution slot), shadow. v >= 4: wall count, and floor count
   only from v >= 16 (else 1).
3. v >= 4 streams: for each wall, the tile-word stream then its
   orientation stream; then each floor; then the shadow; then, when the
   substitution type is 1 or 2, one more stream, starting at v10. The
   eight synthetic maps in `tools/emu/ds1_substitution_layer.py` check
   the stream pointer, following object record and group count in stock
   1.14d, including both substitution types in v10 and v11. Wall = first of a pair
   because only the second stream goes through the v < 7 conversion
   (table 006eef20, in place), which is an orientation mapping; not
   confirmed independently from the consumers.
4. v >= 2 objects: count, then `{type, id, x, y}` and a flags dword only
   from v >= 6. Type 1 (monster) needs v >= 5; type 2 needs v >= 6 (ids <
   150 through the act's table at 0x748ad8, else minus 150); type 4 takes a
   name from 0x748ad4. Units are built by FUN_0066bf30, each put at the
   front of the list.
5. v >= 12 and substitution type 1 or 2: v >= 18 one dword skipped, group
   count, then `{x, y, w, h}` and `variants` only from v >= 13. No bound
   check on the buffer (see bugs.md 1).
6. v >= 14 paths: count; each `{n, x, y}` then n points `{x, y}` plus an
   action dword from v >= 15. A path goes to the first unit in the list
   whose x and y match, found from the list's front (the last of equal
   units in file order); n = 0 is skipped. `tools/emu/ds1_patrol_path.py`
   ran this on five synthetic v15 files in stock 1.14d, supplying the file
   and allocations in memory and omitting the MonPreset table. The D2D
   test compares each object's points and actions, including reversed
   duplicates, a negative ID, an empty path and a path with no unit.

Against components/ds1/ds1.hpp: the layer order (walls with their
orientation, floors, shadow, substitution), the group block, the paths and the
18/13/15/16/14/12 gates agree. Where they
differ: (a) objects: game.exe reads flags from v >= 6 and objects from
v >= 2, d2d reads 5 dwords from v >= 3 (differs for v 3..5; d2d refuses v <
4 anyway); (b) d2d throws on more than 4 walls / 2 floors, game.exe has no
such bound; (c) for v < 7 game.exe maps each orientation stream in place
(`FUN_0066d7f0`, table 006eef20, 00665ac3; the table is not read here), and
ds1.hpp keeps the dword unconverted, so v4..6 files differ (none shipped, see
the census).
`FUN_0066bf30` (read, asm 0066bf30..0066bf93) is a fastcall with ECX the
room record to link into (the DS1 loader passes 0, 0x665d84) and EDX a
second argument it only passes to the allocator, then `RET 0x14` with the
stack `type, id, mode, x, y`. It allocates 0x20 bytes (`DrlgRoom.cpp` line
0x3b6) and stores mode +0, id +4, x +8, next +0xc (0), path +0x10 (0),
type +0x14, y +0x18, flags +0x1c (0); only when ECX is non-null does it put the unit
at the front of ECX's list at +0x5c. The DS1 loader links it itself: next =
its own +0x54, +0x54 = the unit (so file order, each at the front), and ORs
the object's flags into +0x1c (0x665d89..0x665d98). That agrees with the
`Unit` layout in components/drlg/units.hpp and the note above. The loader calls it
only for an id >= 0 and, for a type 1 unit, v > 4 (0x665d66..0x665d73).

`FUN_00659b40(act, &count)` (`RET 8`) returns the first monpreset record of
that act and writes the act's record count; act > 4 or no table gives 0
and count 0. The table loader `FUN_00659a10` reads
`monpreset` (`FUN_006122f0`, 4-byte records; `FUN_00659af0` frees it) and groups them by the record's
first byte as a 1-based act (act byte 1 is index 0), so the records are
read as `{act, kind, u16 id}`; the DS1 loader then indexes `id` into the
act's own group (kind 0 = MonPlace: id + MonStats rows (+0xa80 of the data
tables) + SuperUniques count (`FUN_00655710`, `0x96c70c`, capped at 0x200);
1 = MonStats: id; 2 = SuperUniques: id + MonStats rows; any other kind: -1,
unit dropped) when id < the act's count, else the id stays raw. That is
`ds1_units` and `outdoor_data.hpp` in d2d. The act-3 / act-5 monster-to-object
remaps after it (0x665c..) were not re-read here (d2d's constants 0x129 / 0x16e / 0x202 / 0x219..0x21b stand as before).

**MonPreset from the .txt.** `FUN_00659a10` reads MonPreset.txt's `Place`
through the linker `0x659990` (fastcall: ECX the cell's text, EDX the
record; `RET 0x10`). It clears the record's kind (`+1`) and id (`+2`)
first, then looks the name up (`FUN_006bd3c0`, cut to 31 characters and
lower-cased: excel.md "The name link") in the SuperUniques link
`0x96c708` (found: kind 2), else the MonStats link `0x96c6ac` (kind 1),
else the MonPlace link `0x96c6d0` (kind 0); the id is the row the link
gives. An empty or unknown name stays kind 0, id 0. d2d builds the
records this way from the `.txt` (`load_unit_ids`, outdoor_data.cpp)
and has no reader for `monpreset.bin`: the 1.14d tables rebuild its 229
records byte for byte (`test_monpreset_txt`), so a txt-only mod's
MonPreset reaches the DS1 units as game.exe's `-txt` does.

Census: of the 2,198 DS1 files reachable from the local MPQ stack (the 2,077
the emu cache holds from LvlPrest / LvlSub loads, 121 more from the stack's
(listfile) names that are not in it), all are v 12..18, with substitution type
0, 1 or 2 (v12 1 of type 1; v13 3; v16 5 and 1 of type 2; v17 4 and 9; v18 43
and 62). None is v < 12, so the v10 / v11 gate and the v3..5 object gate
differences above are not met by shipped data. That counts only the files
the stack's listfile and the emu cache name; a file in neither is not
counted.

**Units off every room.** FUN_00666710 is the only hand-out (its one
caller is the preset room init FUN_006667d0). A unit of the record that
lies inside no room of the preset stays in the record and nothing ever
makes it. d2d drops them the same way (`level_room_tiles`' leftovers), so
every `Level::units` entry has a room.

## Spawn tiles and the start spot

`FUN_0066b2b0(act, level, type, &x, &y)` (via `FUN_00619e50`; type 0xb
from `FUN_0054db50`, the entrance check that objgroups' near test runs
for every try):

- A level with a spawn list (level def +0x90): type 0xd the waypoint
  (`FUN_0066ad80`), else `FUN_0066ac40`: it counts the list's entries
  (level +0x1d8, 12 bytes from +0x2c: x, y, type) of that type or its
  group (`DAT_006eed88` / `0x6eed8c`), draws on the level seed (+0x1c4,
  advanced on every call, one entry too) for the k-th, none: the first.
  An emu sweep (map seed 0x1234, `FUN_0066b2b0(0xb)` on every level, the
  list read after) finds 18 such levels: the five towns, and 38, 46, 54,
  73, 74, 102, 121, 125, 126, 127, 132, 134, 135, each with exactly one
  entry, of type 11. Only towns have more (Lut Gholein two of type 11).
- Else: the waypoint room (`FUN_0066ad80`), a room with a warp slot whose
  Warp isn't -1 (`FUN_0066b1f0`, the override list +0x90 of the act's
  levels or the level's own +0x68), the room at the level's middle less 2
  (`FUN_00642630`), last a random room (`FUN_0066ae70`, stubs.md: never
  reached in the sweep); the room's centre unless a tile was found.
- The warp table `FUN_0066aec0` reads (the act's +0x90 row for the
  level, else Levels.txt Warp0..7) equals Levels.txt in every level (emu,
  map seeds 0x1234, 0x9e3779b9, 77, 0xdeadbeef, 5); only the placed
  preset's walls flag a room `0x10 << slot` (Blood Moor 0x230: slots 0,
  1, 5), so an unplaced Den slot flags no room.

## What the client draws (2026-10-27, live)

The client keeps its own copy of the level, and its picks are what the
screen shows. Read live from game.exe under Wine (`whisper.py … town`
against d2d's `debug tiles`), Lut Gholein after a waypoint arrival:

- The client had 20 rooms up: every room within two rooms of the
  player's (a 5x5 block, clipped at the level's edge), not just the
  server's near list (9).
- Its picks match d2d cell for cell (1280/1280, two seeds) when the
  rooms come up in two batches, each in the order they were made (oldest
  first, so row by row here): the near list, then the ring past it. The
  server's order (the arrived room first, FUN_0056cf40, then the near
  list) gives 950/1280. Only `ground.dt1` floor variants differ; walls
  and shadows agree either way.
- d2d: `Level::drawn` (the client's, drawn and on the automap) next to
  `Level::picks` (the server's, collision and units); `player_moved`
  records the batches in `client_order`.
- Not traced: the client function that brings its rooms up, its exact
  reach in rooms of other sizes, and whether the ring crosses into the
  next level.

## A room's life on the server (2026-10-03)

A room1's +0x10 points back to its room2. FUN_0061aae0 is the getter
(`MOV EAX,[ECX+0x10]`). FUN_0066ab00 returns the room1 at room2 +0x30;
FUN_0066bac0 then follows room1 +0x10 to the room2, room2 +0x58 to the
level, and returns level +0x1d0 (its id). The other getter caller,
FUN_00458f40, saves the result in EDI but never reads it: that call is dead.

`FUN_0061aaf0` is the level-id form of the town predicate: its assembly loads
its one stack argument into ECX and calls `FUN_006426a0` (`LAB_0061aaf3..LAB_0061aafc`).
Thus it has the same five town ids listed below, not another room test. Its
callers include the client UI (`FUN_004b8730`), object warps (`FUN_00584f60`)
and the two-player town interaction (`FUN_00566e60`).

`FUN_0061ab60` returns `room1 +0x34 & 4`. Its only caller, `FUN_0064c040`,
adds the unit to a dungeon list only when this bit and unit `+0xc4` bit
`0x2000` are both clear; the meaning of room1 flag 4 is not otherwise traced.

A 28-case original-code check under `tools/emu` exercised these two functions
and the eight client accessors in net-join.md "Client record accessors". The
town predicate was hooked to check the wrapper's level-id forwarding; no d2d
parity claim is made.

### Room and path accessors

- `FUN_00619620(room1, unit)` forwards room2 `[room1+0x10]` and the unit to
  `FUN_0066af80`. That searches room2 `+0x4c` (next `+4`) for a record whose
  first dword is unit type `[unit+4] & 0xff` (null unit: `0xff`). A matching
  entry with zero at `+8` returns null; otherwise the record at entry `+0x10`
  is returned. `FUN_00463ee0` and `FUN_0045b1e0` read its rectangle origin
  `+4/+8`, extents `+0xc/+0x10`, and drawing offset `+0x14/+0x18`.
  `tools/emu/room_unit_type_record.py` verifies the search on synthetic rooms
  — a match on a later node, rejection by the zero flag, an empty list, the
  null key pointer and a key word whose high bytes differ — with five planted
  defects, each caught by at least one fixed case.
- `FUN_006196e0(room1, &count)` returns the third tile array, at
  `[[room1+8]+0x10]`, and writes its count from `[[room1+8]+0x14]`. Its caller
  `FUN_004dd7c0` iterates the result in `0x30`-byte strides.
- `FUN_00619da0(dungeon, x, y)` searches the room1 list at dungeon `+0x10`
  (next `+0x7c`). The rectangle is x `+0x4c`, y `+0x50`, width `+0x54`, height
  `+0x58`, lower-inclusive and upper-exclusive. Null dungeon, an empty list,
  and no containing room all return null.
- `FUN_00619ea0(room1)` calls `FUN_0064c0c0` to sort the primary unit list at
  room1 `+0x74` by `FUN_006206b0`'s y value (links `+0xe8`), then returns its
  head.
- `FUN_00619f20(room1)` is a null no-op; otherwise it asserts room1 `+0x28`
  is positive and decrements it. `FUN_00619ee0` increments this counter and
  `FUN_00619f00` reads it. Unit insertion/removal in `FUN_0064c2c0` and
  `FUN_0064c370` maintains it for players and inactive monsters.
- `FUN_00619f60(room1)` returns `room1+0x74`, the primary unit-list head's
  address. `FUN_00619f90(room1, flag)` returns `room1+0x1c`, the secondary
  list-head address; nonzero `flag` also writes 1 to `**(room1+0x2c)`. The
  secondary list uses links `+0xe0` and unit `+0xc4` bit `0x2000`.
- `FUN_00619fd0(room1)` calls `FUN_0066bfa0` on room2 `[room1+0x10]` to obtain
  the preset-unit list at room2 `+0x5c` (next `+0xc`). With room2 `+0x28` bit
  `0x40000` clear, an already-set bit `0x4000000` returns null; otherwise that
  bit is set before the list is returned.
- `FUN_0061a010(room1)` and `FUN_0061a040(room1, value)` get and set the
  collision-record pointer at room1 `+0x20`. `FUN_0064cb30` reads that record's
  grid pointer at `+0x20` and returns masked cell data, or `0x27` when the room,
  record, or grid is absent.

A 37-case original-code check exercised these ten functions with synthetic
room/dungeon records, including rectangle boundaries, null inputs, both flag
states, and getter/setter values. The two room2 callees and the sort were
hooked to check wrapper forwarding; no d2d parity claim is made.

### Room lifecycle and LvlPrest accessors

- `FUN_0061a1d0(room1, warp id)` returns 0 for a null room1. Otherwise it
  forwards room2 `[room1+0x10]` in `ECX` and the warp id in `EDX` to
  `FUN_0066bac0`, which resolves that room's warp link and returns the linked
  level's id. Client callers pass a warp unit's class as the second argument.
- `FUN_0061a4d0(room1)` returns room1 `+0x34 & 2`;
  `FUN_0061a510(room1, enabled)` sets that bit when `enabled` is nonzero and
  clears it otherwise, preserving every other flag. `FUN_0052d0f0` and
  `FUN_0052d160` use the bit to avoid restoring a room's inactive units twice.
  Both functions assert on a null room1.
- `FUN_0061ac10(room1)` follows room1 `+0x10` to room2, room2 `+0x58` to the
  level, and returns level `+0x1e0` through `FUN_00642380`. The caller
  `FUN_0054db50` reads this record's light count at `+0x48` and coordinate
  arrays at `+0` and `+0x24`. A null room1 asserts.
- `FUN_0061acd0(room1, x, y, flag)` forwards room2 `[room1+0x10]` in `ECX`,
  `x` in `EDX`, then `y` and `flag` on the stack to `FUN_006671e0`. The client
  calls it when changing rooms and when refreshing object positions. A null
  room1 asserts.
- `FUN_0061dba0`, `FUN_0061dc20`, and `FUN_0061dbe0` respectively read the
  Rain, Mud and NoPer bytes at offsets `+5`, `+6`, and `+7` of a Levels.txt
  row (all 137 rows of `levels.bin` equal the columns; their old names here
  called it LvlPrest's Animate, KillEdge and FillBlanks). The rows are `0x220` bytes at
  `[0x744304]->+0xc58`, with count at `+0xc5c`. Ids outside the signed range
  `1..count-1` produce `id & 0xffffff00`. A valid id returns
  `((id * 0x220) & 0xffffff00) | row_byte`: the original `MOV AL` leaves the
  upper 24 bits of the scaled id intact. The callers consume only `AL`.
  `tools/emu/lvlprest_animate.py` runs the stock getter on synthetic rows with
  one extra row past the count, so an off-by-one bound or a dropped signed
  check claims a byte where the real code returns `AL = 0`; its five planted
  defects are each caught by one fixed case. Its NoPer sibling
  `FUN_0061dbe0` is oracled by tools/emu/lvlprest_fill_blanks.py
  (lvlprest-fill-blanks.md, added 2026-12-17): same range rules, the byte at
  +7, and the same five defect shapes.

A combined 63-case original-code check under `tools/emu` exercised these eight
functions and the two environment accessors in lighting.md "Environment
accessors". It covered null links, flag preservation, wrapper argument order,
signed LvlPrest bounds and full-register return values. External callees were
hooked to check forwarding; no d2d parity claim is made.

The room2 status (+0x44) is the shallowest depth at which a player's
near-list walk holds it: 0 the player's room, 1 its near list, 2 and 3
the lists of those lists, 4 none. Each depth has a u16 counter (+0xc + 2 ×
depth). A room2 sits in one of five status lists (DRLG act +0xa0 + 0xec ×
status, links +0x1c / +0xe8; FUN_0061b210 moves it).

- **Entering a room** (FUN_0061a110(new room1, old room1) → FUN_0061b6f0
  (ECX old room2, EDX new room2)): FUN_0061b490 walks the new room
  (BL = 0) and FUN_0061b390 its near list three deep. The walk is depth
  first: a room's deeper visits run before its own callback. A callback
  (table 0x744384, by depth) runs only when the room's status is ≥ that
  depth and no counter at that depth or shallower is set yet. Then the
  counter goes up.
  - depth 3, FUN_0061b320: the DT1 list (FUN_0066f240) and, for a preset
    room, its preset units (FUN_00667890 → FUN_00667620; the roll steps
    the room's own +0x14 seed in place, but FUN_0066ee40 resets it before
    the tiles). Status 3.
  - depth 2, FUN_0061bb10: status 2.
  - depth 1, FUN_0061b2d0: tiles and room1 (FUN_0061b190), if it has
    neither.
  - depth 0, FUN_0061b2c0: status 0.
  Each near list includes the room itself, so a depth-1 room gets all four
  callbacks in the order 3, 2, 1.
- **Leaving** (the old room2): FUN_0061b5b0 lowers each counter it raised
  and runs 0x744394's callbacks. These set the status to the shallowest
  set counter (FUN_0061b4f0). At status 4, FUN_0061b560 frees the tiles
  (FUN_0066f1a0) only when DRLG act +0x8c & 1 (FUN_00642a00); read from
  its bytes, a room already at status 4 returns untouched and the tiles
  are freed when FUN_0061b4f0 brings an under-4 room up to 4
  (**Verified**: `tools/emu/room_release_tiles_when_status4.py --mutation-check`). That bit is
  1 on the client (FUN_006194a0's client branch passes 1) and 0 on the
  server. The client's frame (FUN_0044c790 → FUN_0061b920) also brings
  up one status-2 room every 5 frames (`+0x45c` counts down from 5 on the
  client, 7 on the server), the first without a room1 (`+0x30`) from a
  cursor (`+0x460`) on the circular status-2 list, which FUN_0061b210 fills
  at its tail: the rooms first reached at depth 2, depth first, whichever
  level they're of. Each room1 made (FUN_0061b190) adds 1 to act `+0x98`,
  and FUN_0061b2d0's (depth 1) also puts `+0x45c` back to 5. FUN_0061b920
  with `+0x98` at 2 or more only clears it; else it counts `+0x45c` down
  and at 0 walks the list from the cursor (the head when the cursor's room
  `+0x44` isn't status 2), making the first room without a room1, the walk
  ending once `+0x98` is 1 (so with one made already, only the cursor's
  room is tried); the cursor stays on the room after the last one looked
  at and `+0x98` goes to 0 (`0x61b9c0..0x61b9fa`). After an arrival's
  room1s the first status-2 room comes up on the 6th client frame, then
  one each 5 (d2d: `player_moved` fills each act's `Spawning::client_rings`,
  `step_client_ring` syncs and steps each active act each frame, `test_client_ring`; an empty list still
  clears `+0x98`, as the walk meets only the list's own node at act
  `+0x278`; `tools/emu/client_ring.py --mutation-check` runs FUN_0061b920
  on made-up lists against a copy of `step_client_ring`). The server never does: its room1s
  come only from depth 1 (and a warp's landing room, FUN_0052d0f0).
- **Freeing** (FUN_0052d240, every 12th server frame from FUN_0052d870):
  for each act's room1 (list +0x10, next +0x7c), FUN_0061a790 resets the
  room1's idle count (+0xc) while a player is in it (+0x78), else counts
  one more. Past 10 sweeps (≥ 132 frames, about 5 s), and if FUN_0061ba30
  agrees, the room1 goes. FUN_0061ba30 wants no flag 0x400000 and status
  > 1. In a town (FUN_006426a0: levels 1, 0x28, 0x4b, 0x67, 0x6d) or the
  Arreat Summit (0x78), every room of the level must be at ≥ 2.
  FUN_0061a3f0(act, room1) asserts (0x3dd null act, 0x3de act +0x50 set,
  0x3df null room1) and asks FUN_0061ba30(room1 +0x10). That one answers 0
  at once while room2 +0x28 has 0x400000, then (FUN_0066c0b0 and
  FUN_00642a00 only assert: a null room2, level +0x58 or act +0x1b4, or the
  act's client bit +0x8c, are fatal 0x42b..0x42d, 0x2e7) while +0x44 < 2,
  then, for a town or the Summit, 0 while any room on the level's list
  (level +0x10, next +0x24) has +0x44 < 2, else 1.
  - The pin: FUN_0061aed0(room1, on) is a null-checked thunk to
    FUN_0061bac0(room1 +0x10, on): on 0 sets 0x400000, nonzero clears it
    (one bit, not a count). Its callers are portals, quest objects and missiles.
    FUN_0056d130 pins both ends of a portal it opens: the room holding the
    spot (FUN_00463740) and the twin's (FUN_0056cf40) room; FUN_00535430
    clears both (room, 1) as a town portal pair closes (it removes the two
    units, FUN_00555600, first). FUN_00581410 pins the red portal twins the
    same way. FUN_0056d130 pins whatever object it makes, so the red portals
    (object 60) hold their rooms too, and only a town portal pair is ever
    cleared, but for one: FUN_005a9930 (the CairnStones missile) clears its
    own room's pin right after making the Tristram portal (`(room, 1)`),
    while the stones' timer's route (FUN_00592d50) does not. In d2d an
    unpinned room goes, and its floor items are kept as records with a fresh
    time, where the original's go on ageing. d2d (`World::pinned_rooms` for
    `sweep_rooms`, `world/tick.cpp`) pins every open portal end but slot 6
    (object 100, not `FUN_0056d130`'s) and slot 2 after the missile's route
    (`CainQuest::stones_done`), and the cages' portals (`FUN_005888d0` pins
    the room of each it makes); it derives the pins from the ends open now,
    so it keeps no bit for a town pair's close to clear off a shared room.
    The other callers, in address order (on 0 pins, 1 clears;
    `tests/game/test_room_free_gate.cpp` checks the ones d2d derives):

    | Caller | Room, and when it clears | d2d |
    |---|---|---|
    | `FUN_00584870` | a portal pair gone through and removed: cleared | the pins follow the open ends |
    | `FUN_00588040` | a5q2, a cage door (monster 0x1b2) killed: the door's, no clear seen | not derived: the cage's portal (next spot) pins from when it opens |
    | `FUN_0058abc0` | a5q3, frozen Anya's first thaw: hers, no clear seen | pinned |
    | `FUN_0058bf40` | a5q5, the statues armed by the speech: each statue's, no clear seen | not ported: nothing keeps "armed" past the arena's reset (`FUN_0058c000`) |
    | `FUN_0058d400` | a5q5, the stairs (547): set as they open, cleared as they're used | not ported: d2d doesn't note their use |
    | `FUN_0058df20` | a5q6, Baal dies: the light's (missile 625); cleared by its hit func 57 `FUN_005ad970` or do 36 `FUN_005b0a40` as Tyrael comes | pinned |
    | `FUN_00593480` | a1q4, the gibbet opened: its own, no clear seen | pinned |
    | `FUN_00593710` / `FUN_005a9930` | a Cairn Stone: the stones' missile's (288), cleared as it makes the portal | not derived (300 frames) |
    | `FUN_005954f0` / `FUN_005abeb0` | a1q5, each chest's treasure spawner (missile 332, 400 frames) | pinned |
    | `FUN_0059d870` | a2q6, the way opens: both of the staff's cleared (not for a staff placed in an earlier game) | follows the timer |
    | `FUN_0059dd80` | a2q6, the staff placed: the orifice's and the one at (x - 13, y + 3) subtiles | pinned |
    | `FUN_005b6ad0` | a4q2, a seal boss made: its spawn room's, no clear seen | not ported: the spot isn't kept (`world/quests/act4.cpp`) |
    | `FUN_005dfee0` / `FUN_005abee0` | a catapult's shot (missile 368, hit func 35): its marker's (class 0x182) till it lands | not ported: an AI's, one flight |
    | `LAB_005eeaa0` | the AncientStatue think | unreachable (stubs.md) |
  - `tools/emu/room_free_gate.py --mutation-check` runs FUN_0061ba30,
    FUN_0061bac0 and the thunk on made-up levels.
  Then:
  - each unit of the room1 (+0x74, next +0xe8) goes to FUN_005433f0
    (SUnitInactive.cpp). Monsters are stored (FUN_005431f0). Objects are
    stored on the level's or the unit's terms: town portals 0x3b / 0x3c
    always, and objects.txt +0x173 / +0x174. Items and warp tiles are
    stored too. Every unit but an item is then removed (FUN_00555600).
  - FUN_0061a910 unlinks the room1 from the near rooms' lists and calls
    FUN_0066b4c0. That clears room2 +0x30 and keeps the room1's
    populated bit in room2 +0x60. If the room has tiles (0x100000),
    FUN_0066f1a0 frees them along with the plain room's grids or the
    preset's DS1 slice.
- **Coming back** (a player's walk reaches it at depth 1 again):
  FUN_0061b190 rebuilds the tiles from the reset seed (FUN_0066ee40),
  against whichever near rooms are up now. FUN_006422a0 steps the room2
  seed again, so the new room1 has a new seed. Its flags start from
  room2 +0x60, so FUN_0052d160 sees it populated: no presets, no object
  groups, no monsters. FUN_00542b40 remakes the stored units instead:
  monsters through FUN_005424f0 (a superunique by FUN_005a4440,
  superuniques.md), everything else through FUN_005557d0 with its stored
  mode. A monster stands: the mode it's made in is 1 (NU, 0x542584), or 0xc
  (DD, 0x54258c) for one parked in mode 0 or 0xc (record +0x18 bit 4, set at
  0x54244a), so none comes back mid-swing (d2d: `Fight::put_away`). An object whose objects.txt row has +0x167 & 0x20 catches up on
  the frames it was away, one FUN_005417d0 event per step it missed.
  Not traced: whether the remakes step the game seed.
- Proven by the emulator: the preset units come out the same whether the
  rooms come up one by one (FUN_0061b730) or through the real walk
  (FUN_0061b6f0, every room stepped into in a shuffled order; levels 2–7,
  17, 18, 20 seeds each).

d2d: a room comes up the first time a player's near list reaches it
(`player_moved`). Its room1 seed is the first one, and it is populated
once (`LevelState::rooms_up`). `sweep_idle_rooms` now runs the `FUN_0052d240`
schedule: every twelfth frame it resets rooms in any player's depth-1 near
set, ages the others, and after age 10 removes their room index from the
server and client lay orders. The population bit stays set, so returning
re-lays shared edges without rolling presets, object groups or monsters a
second time. `sweep_idle_rooms` also applies `FUN_0061ba30` (`room_may_go`): a
room holding an end of an open portal (`World::pinned_rooms`, "The pin") is
kept (it keeps ageing and goes the sweep after the portal closes), and a town or
the Summit goes only while none of its rooms is in a player's depth-1 near
set (d2d's status below 2; a room not in that set is past status 1).
ponytail: d2d does not yet draw a new room1 seed on the return, leaves some
of `FUN_0061aed0`'s pins out ("The pin" table), and stops a freed room's
monsters in the level instead of storing and remaking them
(inactive-monsters.md). game.exe frees a
room about 5 s after the last player moves 2+ rooms away, and rebuilds it on
return, with a new room1 seed, its edge tiles re-laid against the rooms
up then, and its units restored from storage. d2d lays a room as it comes
up (`lay_up`), but a room going down lays the level's rooms still up again
in their order, and a room not up keeps the level's first lay where
game.exe has no tiles, collision or units for it. Matching that needs the
unit storage (SUnitInactive.cpp), a freed room dropping its tiles, a room
not up blocking, and arrival bringing its room up before it picks a spot
(FUN_0056cf40).

### Freeing an act's levels (Drlg.cpp)

`FUN_00642190(act)` (called by `FUN_0061afd0`, the Dungeon.cpp act free, when
act +0x48 is set) frees the act's DRLG state. It walks the level list at act
`+0x47c` (next `+0x1ac`), calls `FUN_00642010(act +0x478, 0)` on each, and
frees one block per node (`Drlg.cpp` line 0xdd). It then walks the list at act
`+0x90` (next `+0x44`), freeing one block per node (line 0xec), clears both
heads, and frees one more block (line 0xf2).

`FUN_00642010(_, keep)` clears one DRLG level (`ESI` in the decompile; the
register was not checked in the assembly). With `keep` 0 it frees the
block at `+0x22c` (line 0x84); with `keep` nonzero it allocates it
(`+8` dwords, line 0x7c) and fills it, for each room2 on the list at `+0x10`
(next `+0x24`), with that room's `+0x60 & 1`. It frees each room2
(`FUN_0066c100`), then the block at `+0x1b0` (`FUN_006683d0`) and the
per-type state by type `+0`: 1 `FUN_00673fe0`, 2 `FUN_006674d0`, 3
`FUN_006754c0`. It zeroes `+0x2c` for 0x180 bytes (up to but not including `+0x1ac`), `+0x1d8`
and `+0x1e0` for 0x4c bytes (up to but not including `+0x22c`, so the saved
block pointer there is untouched), frees `+0x1bc`
when `keep` is 0 (line 0xb7), and frees the chain at `+0x1cc` (next `+0xc`,
line 0xc5). The `keep` call is the rebuild that `FUN_00643200` makes
(`FUN_00642390` below puts the saved bit back).

d2d: not ported. Its levels are C++ objects freed by scope, and no room is
ever freed (see the ponytail above). Cited from the decompile, not run in
`tools/emu`.

`FUN_00642390(_, level)` is the other half of that `keep` pass, called at the
end of `FUN_006424a0` (the level builder). When the level has a room2 list
(`+0x10`), a room count (`+8`) and the saved block (`+0x22c`), it walks the
rooms (next `+0x24`) beside the block's dwords and sets room2 `+0x60` bit 0
wherever the saved dword is nonzero. So bit 0 survives a free and rebuild.
d2d: not ported (no room is rebuilt). Cited, not run in `tools/emu`.

`FUN_00642230(act)` is `act ? [act+0x94] : 0`, the Act 2 boss tomb level
(roll in "Act 2's layout"). Its only caller is `FUN_0061aeb0`, a null-checking
copy of it. d2d: agrees, `act_seed(...)` + `roll_act2_tombs(...).boss`
(`components/game/world/quests/act2.cpp:47`). Cited, not run in `tools/emu`.

## Checking against game.exe — what's proven, what isn't

**How it's proven.** `tools/emu` runs game.exe 1.14d itself under unicorn:
its CRT start-up, its own table loader (FUN_00619300, every .bin plus the
LvlPrest / LvlSub DS1s from the MPQs) and its own act builder
(FUN_006194a0, server side). `drlg.py` reads the result out of game.exe's
memory; `build/tools/drlg-dump` prints d2d's in the same form;
`diff_drlg.py <first>-<last> <level> [tiles]` diffs them line for line.
"Proven" below means identical output on every seed listed, not a
reading of the decompile. `tests/test_outdoor.cpp` pins a few of those
values (seed 3) so a regression shows without the emulator.

### Proven identical to game.exe (2026-09-26)

| What | Level | Seeds checked |
|---|---|---|
| The level's rectangle in the act (act 1 layout, chain 1) | Blood Moor (2) | 1–5000, 0x7fff0000–0x7fff0fff, 0xffffe000–0xffffffff |
| Outdoor flags after generation | Blood Moor | same |
| The three cell grids (+0x04 presets, +0x18 values, +0x2c flags): borders, border LvlSubs, river / bridge, Den entrance, roads, shrine markers, fills, transitions | Blood Moor | same |
| Every room: position, size, kind, seed (so every preset's file roll too) | Blood Moor | same |
| Every room's tiles: walls, floors, shadows, each as DT1 file + tile index (grass, roads, LvlSub stamps and their shadows, preset rooms, FillBlanks, edge sharing, the Den entrance's lit floor) | Blood Moor | 1–1500, 0xfffffc18–0xffffffff |
| Maze: rooms grown, special rooms, presets by links, file rotation, the 8x8 split, every room's seed | Den of Evil (8) | 1–2000 |
| Every room's tiles | Den of Evil | 1–1000 |
| Every room's units (room +0x5c, list order): preset monsters, superuniques (Corpsefire), objects (shrines, torches, chests), LvlSub stamp objects, Flavie at the border opening, warp units | Blood Moor | 1–1500, 0xfffffe00–0xffffffff |
| Every room's units | Den of Evil | 1–1500 |
| Every room's room1 seed (room1 +0x6c: the tiles' seed stepped once, what population rolls) | Blood Moor, Den of Evil | 1–300 |
| Grids, rooms, flags (cliffs, cliff caves, bridges, waypoints, fills) | Cold Plains (3), Stony Field (4), Dark Wood (5), Black Marsh (6), Tamoe Highland (7) | 1–100 |
| Grids, rooms | Burial Grounds (17), Moo Moo Farm (39) | 1–10 |
| Every room's tiles and units (lit warp walls, Scan / Pops presets) | levels 2–7, 17, 39 | 1–20 |
| Grids, rooms (theme rooms, specials of 9 / 10, preset levels) | caves 9–16 | 1–50 |
| Every room's tiles and units (sizeless presets' KillEdge, the warp-list quirk) | caves 9–16 | 1–20 |
| Grids, rooms (Depend positions, Courtyard 1's file) | 20, 25, 26, 27, 32, 33, 37, 38 | 1–10 (27: 1–30) |
| Every room's tiles and units (KillEdge column, shared warp walls, doors) | 20, 25, 26, 27, 32, 33, 37, 38 | 1–20 |
| Grids, rooms, tiles, units (the ring / star makers, their specials, 12×12 rooms, re-picks on the owner's seed, the bring-up roll) | crypts 18, 19, 21–24; Jail 29–31; Catacombs 34–36 | 1–10 |
| The Barracks' placement by level 27 (FUN_00673120, docs/research/re/drlg-barracks.md): the anchor probes, Court Connect, Next / Forge in rolled order, the rect from the rooms' box; level 27's file from the layout, else its own roll on its level seed (the layout's value 0 leaves it) | Barracks 28 | 1–20 |

Conditions those results hold under, so they aren't overstated:

- **Normal difficulty only, for the comparisons above.** Every listed
  run passes difficulty 0. The Blood Moor's sizes don't change with
  difficulty; d2d and `drlg-dump` pick a maze's Rooms / Rooms(N) /
  Rooms(H) by difficulty, but these tables don't cover Nightmare / Hell.
  monsters.md "Nightmare and Hell" has the all-difficulty population runs.
- **Tiles depend on room bring-up order** (edge sharing, see Room tiles).
  Proven for game.exe's room-list order with only that level's rooms up,
  and the collision grids for shuffled and reversed orders
  (`diff_drlg.py ... collision`). The town's or Cold Plains' rooms may be
  up first in the game; that isn't checked.
- **Emulator shortcuts.** String-table lookups return "" (names only),
  C++ static constructors (`__cinit`) aren't run, and memory past a file's
  end reads as zero. The last matters once: Act1/Outdoors/Trees.ds1
  declares 14 groups and ends inside the 14th, which game.exe reads past
  its buffer; on real hardware that memory holds whatever follows, so the
  14th group may not be the empty one both sides use here.
- Only what the dumps print is compared: rectangles, flags, grids, rooms,
  tiles. Anything else a level carries (below) isn't.

### Not proven yet (ported from the decompile, or not ported)

| What | State |
|---|---|
| The town's own layout beyond its DS1 choice | not diffed |
| Act 2's layout (rectangles, Lut Gholein's file, the tombs) | diffed, 2000/2000 seeds |
| Act 1's layout (both chains' rectangles, `diff_drlg.py 1-3000 2 layout`) | diffed, 3000/3000 seeds (the farm margin never decided one there) |
| Lut Gholein (level 40): rooms, tiles, units | diffed: 20/20 seeds, units 10/10 (`diff_drlg.py 1-20 40 tiles`) |
| Act 2's mazes and presets (47–73): rooms, tiles, units, doors | diffed (list order), 5/5 each |
| Act 2's desert (41–46): grids, tiles, units | diffed, 10/10 each |
| Act 3's layout (rectangles 75–83, the jungle's cells) | diffed, 2000/2000 seeds |
| Act 3's jungle (76–78): grids, rooms, tiles, units | diffed, 10/10 (units 5/5) |
| Kurast and Travincal (79–83): grids, rooms, tiles, units | diffed, 20/20 (units 5/5) |
| Act 3+ outdoors and mazes; the Barracks' cross-level link to 27 (FUN_0066b790) | not ported |
| Preset units that roll to stay (FUN_00667620) | ported outdoors (`stays`, units.hpp); diffed on Cold Plains' Cottages 2, whose row has Pops: presets with Scan or Pops roll at generation on the level seed (FUN_00667970), the rest on the seed of the room that copies them (room +0x14, the whole {low, high} — a maze room's was stepped once, so its high word isn't 666; diffed on the Jail and Catacombs). In the preset record's order, one step each — monsters 0xcc, 0xcd, 0x173, 0x174 kept when `low % 3 == 0`; MonPlace 0x21 when `low & 3`, 0x22 when odd, 0x23 when `!(low & 3)`, 0x24 always; objects 0xc4 / 0x105 when even, 0x245 when `low & 3`. It runs after the room's DT1 list and before its tiles (FUN_0061b730), whose seed FUN_0066ee40 resets, so tiles don't shift. Act 1: the Crypt, Jail, Catacombs, Fence Fill 1, Cottages 2 |
| Units in other acts: the act 2 / act 4 MonPreset remaps, type-4 units (NPCs by name) | not ported |
| LvlSub CheckAll stamps | ported from the disassembly (`stamp_room`); unreachable on stock data, no LvlSub row sets CheckAll (stubs.md), so not diffed |
| Act 2's doors (FUN_0066d9e0, the tombs' and lair's objects 0x5b / 0x5c with their rand(3)) | generated, diffed with the mazes' units (rooms up in $ORDER both sides since 2026-10-13: a door on a shared edge goes to the room that comes up to it, and its rand(3) to that room's seed; drlg-dump's units had laid the rooms in list order, so the Halls of the Dead's doors missed on some seeds) |
| Doors in acts 3–5, tile word bit 4 on non-plain paths beyond what these levels hit | not ported |
| Logical areas (FUN_0066ccb0 / FUN_0066d110; room_tiles.hpp `logic_areas`) | diffed bit-exact on every Logicals room of act 1, seeds 1-3; ids as game.exe gives them, merged across rooms (FUN_0066d040; monsters.md "Area ids"), `area_ids.py` at every tile |
| Room collision, automap | collision: every level vs jaenster/libd2's live-engine checksums (`libd2_crc.py`, 2026-10-25), 100/131 levels match on all 200 seeds at all 3 difficulties. Of the 31 left, every sampled class (26, 28, 31, 52, 66, 92, 125) matches game.exe under the emulator: theirs differs by one tile or a few cells (0x05 vs 0x07, 0 vs 0x01 / 0x25 / 0x05), likely a capture taken later than ours (neighbour levels up?), unresolved. 111 / 112 were ours: a LvlSub stamp's shadow (FUN_0066e060 -> FUN_0066df40) lost its word, so FUN_0066db20's 0x20000 -> 0x40 (walk block) never landed; fixed, exact on all 600. Automap not diffed |
| Monster population on these rooms (components/rules/monsters/monsters.hpp) | uses the proven room seeds; its own rolls not diffed |
| The app's use of it: d2d draws and walks the proven picks in the Blood Moor and the Den of Evil (`Level::picks`), and its warps take the player between them; where a warp puts the player is traced (below, "Taking a warp"); what counts as clicking one (2 cells, not LvlWarp's Select box) is a guess | wired up; warp arrival diffed (`tools/emu/sk_tele_spot.py warp`) |
| What the server does with units: superunique mods and stat bonuses, minion placement, MonPlace units; objects' behaviour (shrines, chests); monster populating in general (d2d populates every room at load, in cell order, one game seed across both levels) | partly built, not diffed |

d2d: `components/drlg/outdoor.hpp` (`generate_outdoor`), data loading in
`outdoor_data.hpp`, `tests/test_outdoor.cpp`; `build_outdoor`
(components/game/gamedata/gamedata.cpp) and `World::cross_level`.

### Taking a warp (FUN_005550b0)

The server's warp: FUN_006195a0(the tile unit's room, its class) finds
the room on the other side through the room's tile links (FUN_0066ab00,
room +0x4c, made by FUN_0066be10 with the other side's LvlWarp record)
and in its unit list (+0x74, next +0xe8) the tile unit (type 5) of the
linked class, with that record. The free spot is searched twice. First
FUN_005550b0 calls FUN_0064e7b0(room, &xy, size 2, 0x1c09, flag 1)
(0x555144 to 0x555157): with the flag set, no spot returns the unit's own
subtile; this is the spot the player lands on. Then FUN_00554ea0 searches
from that spot (0x5551bc, flag 0), finds it free, and places the player;
when it finds none (flag 0 returns 0) the warp is not taken (0x5551c3).
FUN_0064dea0 does both: the start subtile when it is in a room and free,
else rings 1 to 49 (it goes on while ring + 1 < 50), in a ring the free
subtile of least |dx| + |dy|, a tie to the first in scan order (columns
x - r and x + r row by row, left first, corners included; then rows
y - r and y + r column by column, top first; a later one only when
strictly nearer). The player is then
told to walk (FUN_005809d0(0, 2, ..)) to that spot + the record's
ExitWalkX / ExitWalkY (subtiles, +0x14 / +0x18). The tile unit stands at
its tile's cell × 5 + LvlWarp OffsetX / OffsetY (FUN_0066e1c0). The
record comes by id and direction (FUN_0061f310: 'b', or 'l' / 'r' for
wall orientations 10 / 11, FUN_0066e160); act 1's are all 'b'. d2d:
`Level::Warp::unit_x/unit_y`, `World::use_warp`, `World::warp_arrival`
(`Level::warp_spot`; none, the warp is not taken). Differential:
`tools/emu/sk_tele_spot.py warp` (README), `tests/game/test_warp_arrival.cpp`.

The pets come last: FUN_00554ea0 puts the player on the spot it found in the
room and only then calls FUN_005754b0 with that spot. d2d builds a level's
rooms and their objects as the player arrives and then moves the player off
them, so `World::arrive` moves the pets and the party after that
(`tests/game/test_pet_arrival_spot.cpp`).

When: C->S 0x13 on the tile unit (`FUN_00548b00` case 5):
`FUN_00641530(player, tile unit)` (`rules::unit_distance`; the player's
size 2, a warp unit's 0: `FUN_00620510` has no case 5) under 5 takes it at
once; under 0x33 the player walks toward the unit (`FUN_00548a50`); else
nothing. LvlWarp's SelectX / SelectY / SelectDX / SelectDY are the
client's click box only; the server's test is that distance.

The client's click box (the hit test `FUN_00466870`, case 5 →
`FUN_00463ee0`): the tile unit's LvlWarp row (`FUN_00619620` →
`FUN_0066af80`: the room's list +0x4c, the row whose Id is the unit's
class) and its subtile (x, y) in world pixels (`FUN_00643260`:
((x − y) × 16, (x + y) × 8)); the cursor takes it when its world pixel
(the mouse plus the view's origin, `FUN_004670a0`) is within
[px + SelectX, px + SelectX + SelectDX] × [py + SelectY, py + SelectY +
SelectDY], edges included (row +4, +8, +0xc, +0x10).

`FUN_004670a0` (`cursor_perspective_adjust`) adjusts two coordinate words — the
one EBX points at and the one the stack pointer argument points at — with the
perspective scaling on or off, and adds two view deltas from `DAT_007a5208`,
`DAT_007a520c` and `DAT_007a5214`; checked directly by
`cd tools/emu && .venv/bin/python cursor_perspective_adjust.py --exe /path/to/game.exe
--mutation-check`.

## Dungeon.cpp leaves, run in the emulator

The 74 functions of `DUNGEON\Dungeon.cpp` that were untouched or only cited
are run in `tools/emu` against hand-written models (`dungeon_accessors.py`,
`dungeon_rooms.py`, `dungeon_lifecycle.py`, shared rig `_dungeon_rig.py`).
Each compares the return value, the ordered callee log, the whole record
arena, allocator blocks, the fatal-error line and the bytes `ret n` pops. A
"room1" below is the 0x80-byte record `FUN_00619890` allocates; a "dungeon"
is the act record it hangs off. "Fatal NNN" is the `Dungeon.cpp` assert
(line NNN hex) that halts through `0x40_8a60`. Callees not traced are written
`0x66_xxxx` and are hooked, not claimed. stdcall unless a register is named.

Fields: room1 +0 near array, +4 capacity, +8 tile-info record, +0xc idle
counter, +0x10 room2, +0x18 node list, +0x1c secondary unit-list head, +0x20
collision record, +0x24 near count, +0x28 unit counter, +0x2c dungeon, +0x34
flags, +0x48 / +0x78 sorted pointer set (array / count), +0x4c..+0x6b tile
rectangle (x, y, w, h) then a second rectangle at +0x5c.., +0x74 primary
unit-list head, +0x7c next room1. Dungeon: +4 block, +0x10 room1 list, +0x14
ring index, +0x38 ring, +0x48 act state, +0x4c callback, +0x50, +0x54, +0x58
flags/values, +0x5c arena pool.

Getters and setters:

- `FUN_00619550` (ECX): returns `[ecx+0x5c]`; no null check.
- `FUN_0061aae0` (ECX): returns `[ecx+0x10]`; `FUN_00619720(p)` returns `p+0x18`.
- `FUN_00619660(room1, &out)`: with room1 and its +8 set, out = `[+8]+0xc`, returns `[+8]+8`; otherwise out = 0, returns 0. `FUN_006196a0` (fatal 0xb1) and `FUN_006196e0` (fatal 0xbe): out = `[+8]+4` / `+0x14`, return `[+8]+0` / `+0x10`.
- `FUN_00619ee0` increments room1 +0x28 (null no-op); `FUN_00619f00` reads it (null gives 0); `FUN_00619f20` decrements (null no-op; fatal 0x27c unless the signed counter is above 0).
- `FUN_00619f60` (ECX, fatal 0x286) returns `room1+0x74`; `FUN_00619f90` (ECX, EDX flag, fatal 0x2ad) returns `room1+0x1c` and stores 1 through `[room1+0x2c]` when the flag is nonzero; `FUN_0061a040` (ECX, EDX, fatal 0x2ce) stores EDX at +0x20.
- `FUN_0061a330` (fatal 0x3a6) returns +0x18; `FUN_0061aa90` (fatal 0x550) returns +0x48; `FUN_0061aa60` (ECX, fatal 0x547) returns `[ecx+4]`; `FUN_0061ae80` (fatal 0x634) returns +8; `FUN_0061aac0` returns +0xc (null gives 0); `FUN_0061ab60` returns +0x34 & 4.
- `FUN_0061a4d0` (fatal 0x42f) returns +0x34 & 2; `FUN_0061a510(room1, on)` (fatal 0x438) sets or clears that bit.
- `FUN_0061af60(dungeon, fn)` (fatal 0x67f) stores the callback at +0x4c; verified against a model (2026-12-28), run: `tools/emu/dungeon_set_callback.py --mutation-check`. `FUN_0061afa0(dungeon, v)` stores v at `+0x38 + 4*[+0x14]` and advances the byte index at +0x14 modulo 4 (null no-op).

Wrappers (callee, then its arguments):

- room2 is `[room1+0x10]`; act is `[dungeon+0x48]`. `FUN_00619560` (fatal 0x62) `0x66_ab70`(ECX room2, EDX arg); `FUN_00619620` (fatal 0x8a) `0x66_af80`(room2, arg); `FUN_00619fd0` (fatal 0x2bb) `0x66_bfa0`(room2); `FUN_0061ac10` (fatal 0x5b9) `0x64_2380`(room2); `FUN_0061ac50` (fatal 0x5c4) `0x66_ab90`(room2, arg); `FUN_0061ac90` (fatal 0x5cf) `0x66_abe0`(room2, arg); `FUN_0061a210` (fatal 0x363) `0x66_bb60`(room2); `FUN_0061acd0(r, x, y, f)` (fatal 0x5da) `0x66_71e0`(ECX room2, EDX x; stack y, f).
- Null returns 0 without calling: `FUN_0061a1d0(r, id)` `0x66_bac0`; `FUN_0061a1f0` `0x66_bb20`; `FUN_0061a250` `0x66_bba0`; `FUN_0061aed0(r, y)` `0x61_bac0`; `FUN_0061aef0` `0x66_d410`.
- No null check: `FUN_0061ad10(r, y, z)` `0x66_6a80`(room2, y; stack z); `FUN_0061aa20(d)` `0x64_3200`(act); `FUN_0061abf0(d, y)` `0x64_2be0`(act, y); `FUN_0061aaf0(id)` `0x64_26a0`(id).
- Act-based: `FUN_00619e50(d, a1..a4)` (fatal 0x221, ret 0x14) `0x66_b2b0`(ECX act, EDX a1; stack a2, a3, a4); `FUN_0061a070` / `FUN_0061a0c0(d, a1, a2, a3, r)` (fatal 0x2d7 / 0x2e9, ret 0x14) `0x61_b640` / `0x61_b690`(ECX act, EDX a1; stack a2, a3, room2-of-r or 0); `FUN_0061a140(d, a1, a2)` (fatal 0x313) `0x61_b7b0`(act, a1; stack a2); `FUN_0061a360(d)` (fatal 0x3c5) `0x61_b840`(act); `FUN_0061a3a0(d, r)` (fatal 0x3ce / 0x3d1) `0x61_b870`(act, room2); `FUN_0061a3f0(d, r)` (fatal 0x3dd; 0x3de when `[d+0x50]` is nonzero; 0x3df) `0x61_ba30`(room2).
- Two room1s, either null as 0: `FUN_0061a110` `0x61_b6f0` and `FUN_0061a9f0` `0x64_3020`, both (ECX room2 of arg0, EDX room2 of arg1).
- `FUN_0061ab30(r)`: null calls `0x64_2740`(0); else `0x64_2740`(`0x66_bab0`(room2)).
- `FUN_0061af10(d, r, s)`: ECX is room2 of r when r is on d's room1 list (+0x10, next +0x7c), else 0; EDX room2 of s or 0; calls `0x66_d750`.
- `FUN_00619ea0` (fatal 0x249) calls `0x64_c0c0`(room1) then returns +0x74.
- `FUN_0061a440(r)`: `0x61_bae0`(room2) low byte 3 or more gives 1, else 0 (no null check).

Geometry (signed compares; rectangle x +0x5c, y +0x60, w +0x64, h +0x68):

- `FUN_00619970(a, b)` (fatal 0x13e / 0x141): 1 when a's x range and y range both touch b's (edges count), else 0.
- `FUN_006199f0(r, x, y)` (fatal 0x168, ret 0xc): 1 when x is in [rx, rx+w) and y in [ry, ry+h).
- `FUN_00619a50(r)` (fatal 0x17b): 0 for a negative w or h, 1 for w = 0, 3 for h = 0, else 4. The function is `ret 8` although it reads one argument, so a caller pops two dwords.
- `FUN_00619b10(d, x, y)`: first room1 on d's list (+0x10, next +0x7c) holding the point, else 0; no null check.
- `FUN_00619b60(r, x, y)` (fatal 0x1af; null near entry fatal 0x1b3): first near room (`[r]`, count +0x24) holding the point.
- `FUN_00619bd0(r, fn, arg)` (fatal 0x1c0; fatal 0x1c2 when `IsBadCodePtr(fn)`): calls `fn(near, arg)` (stdcall) for each near room until one returns 0; returns the last result (0 with no near rooms).
- `FUN_00619d00(r, out)` (fatal 0x1e3): out = {x, y, x+w, y+h} from +0x4c.. written first, then fatal 0x1eb when y > y+h, fatal 0x1ec when x > x+w.

Creation (`FUN_00619800` ESI room1 + stack pool, ret 4; `FUN_00619890` ECX dungeon, EDX room2, stack rect*, a1, a2, a3, ret 0x10):

- `FUN_00619800`: n = `0x66_bcf0`(room2); allocates 4n bytes (`Dungeon.cpp` line 0x100) into `[room]`; `[room+0x24]` = `0x66_bd00`(room2, array); fatal 0x108 on a null entry; for each entry other than the room itself, that entry's +0x24 = `0x66_bd00`(its room2, its `[+0]`).
- `FUN_00619890` (fatal 0x119): allocates 0x80 (line 0xf5) and clears it; +0x34 = a3; `0x65_0e40`(ECX room+0x6c, EDX a2); +0x10 = room2; copies 8 dwords from rect* to +0x4c; +8 = a1; +0x7c = old list head; the dungeon's +0x10 = room, +0x54 = 1; +0x2c = dungeon; `0x66_bfc0`(room2, room); `FUN_00619800`; `0x64_c900`(pool, room); calls the dungeon's +0x4c callback (ECX room) when set; returns the room1.

Node list, unit lists, teardown:

- `FUN_0061a270(r, x, y)`: pushes a 12-byte node {x, y, old head} (line 0x384) on +0x18 and sets `[dungeon+0x58]` = 1; null no-op. `FUN_0061a2c0` (fatal 0x390) frees each node (line 0x39c) and clears +0x18.
- `FUN_0061a460` (fatal 0x3ef): 0 unless `0x66_bcf0`(room2) equals +0x24; then 1 when each near room has flag bit 0 set.
- The sorted pointer set (+0x48 / +0x78): `FUN_0061a550` (EDX room1) returns 1, fatal 0x453 on a null entry. `FUN_0061a5a0` (EAX room1) runs that scan, then sorts the entries ascending, unsigned; its own "scan returned 0" branch (line 0x45b) is not reached in any emulated case, because the scan returned 1 or halted. `FUN_0061a700(r, v)` (fatal 0x487 null room1, 0x488 null v, 0x490 not in the set): moves the last entry into v's slot, drops the count and re-sorts. `FUN_0061a790` (fatal 0x4ae): +0xc = 0 when the set is non-empty, else +0xc + 1; returns +0xc. `FUN_0061a7e0` (ECX a, EDX b): 1 when some entry of b is missing from a (an empty a with a non-empty b included), else 0.
- `FUN_0061a840` (ECX pool, EDX room1): for each unit on +0x74, sets `[u+0xc8]` |= 0x20 and `[u+0xc4]` |= 0x800000 and calls `0x64_c450`(u) (the call must unlink it, or the loop does not end); then `0x64_ca10`(pool, room), `FUN_0061a2c0`, frees +0x48 (line 0x4e2, pool of the room's dungeon), `[room]` (line 0x4e4) and the room (line 0x4e5).
- `FUN_0061a910(d, r)` (fatal 0x4f7 null r; 0x502 not on the list): unlinks r from d's list, removes r from each other near room's own near array (last entry swapped in, count - 1), calls `0x66_b4c0`(room2, `[d+0x50]`, stack r's flags), then `FUN_0061a840`(d's pool, r).
- `FUN_0061afd0(d)` (fatal 0x3a): `0x64_2190`(act) and clears +0x48 when set; `FUN_0061a840` on each room1; `0x61_bec0`(pool, `[d+4]`) and clears +4 when set; frees d (line 0x52).
- `FUN_0061ad70(pool, mask, &ptr, &count)` (ret 0x10; fatal 0x60a when the `0x61_ddf0` table has over 32 entries): copies the table entries whose mask bit is set into a new block (line 0x614); ptr = 0, count = 0 when none. `FUN_0061ae30(v)` returns `1 << i` for the first table entry equal to v, else 0.

Not in the lists above:

- `FUN_006194a0(ring byte, act, a3, ...)`: allocates the 0x60-byte dungeon (line 0x19), sets +0xc act, +0x50, +0x14 the ring byte, +0x5c the pool; +0x48 = `FUN_00642da0`'s DRLG act (with the seed at +8 unless +0x50 is set); +4 = `FUN_0061be40` (the environment record); then `FUN_00642a30`. Called by `FUN_0044e100` (client act) and `FUN_0053ac70` (server act).
- `FUN_0061a180(d)` (fatal 0x31e) returns +0x10, the head of the room1 list. `FUN_0052d160` and `FUN_0052d240` walk each act's list from it.
- `FUN_0061a660(r, v)` (fatal 0x473 null room1, 0x474 null v, 0x475 bad scan, 0x477 count past capacity): adds v to the sorted set, growing it by 4 entries (line 0x47b) when full, then sorts. `FUN_0053a8e0` adds the client whose view the room enters; `FUN_0053a9b0` takes it out with `FUN_0061a700`.
- `FUN_0061ab70(act)` (fatal 0x59a above 4) returns the dword at `0x6e7d1c + 4*act`: 1, 0x28, 0x4b, 0x67, 0x6d, the act towns.
- `FUN_0061aaf0(id)` is `FUN_006426a0(id)`: 1 for those five levels. `FUN_0061ab30(r)` always returns 0: `FUN_00642740` is `return 0`, whatever `FUN_0066bab0` gives it.

### Which of these d2d does

d2d has no room1 or dungeon record, so these functions show up in d2d as the step their callers take. The ones a d2d comment cites (`python3 tools/gaps.py` lists their status):

- room arrival and release (`gamedata.cpp`, `tick.cpp`, `world/view.cpp`): `FUN_0061a110` (the new room's near list comes up), `FUN_0061a180`, `FUN_0061a910`, `FUN_0061a4d0` / `FUN_0061a510` (kept units come back once per room1), `FUN_00619fd0` (a room2's preset list handed out once), `FUN_0061a660` / `FUN_0061a700` (which clients see a room);
- object groups (`objgroups.cpp`): `FUN_0061a210`, `FUN_0061a1f0`, `FUN_0061abf0` in `FUN_00552560`'s gate; `FUN_0061ac10` and `FUN_00619e50` in `FUN_0054db50`'s ways in;
- `FUN_00619f60` (a room's unit list head, `deaths.cpp`), `FUN_0061ad30` (`area_at`), `FUN_0061a1d0` (a warp's name), `FUN_006196a0` (the automap's wall list), `FUN_0061aa60` (the Day), `FUN_0061ab70` / `FUN_0061aaf0` (`level_ids.hpp`), `FUN_0061a010` / `FUN_0061a040` (the level's walk grid in place of each room1's record).

`FUN_0061a3f0` / `FUN_0061ba30` (the gate on freeing a room1) are `room_may_go`; `FUN_0061aed0` (the room2 pin, flag 0x400000) is modelled for open portal ends and some quests' rooms (`World::pinned_rooms`, `sweep_idle_rooms`' `pins`); "The pin" lists the rest.

Left as oracle-only, and why:

- Allocation and the pool, done d2d's own way: `FUN_006194a0`, `FUN_00619550`, `FUN_00619800` (each room1's near array of room1s; d2d works its near list out from the rooms, `near_list`), `FUN_0061a2c0` (frees the node list), `FUN_0061a550` / `FUN_0061a5a0` (the set's null scan and its sort).
- Nothing reads it: `FUN_00619ee0` / `FUN_00619f20` keep room1 +0x28, which only the orphan `FUN_00619f00` reads.
- The server's list of units changed this frame (`FUN_0064c040`): `FUN_00619f90` (+0x1c) and `FUN_0061ab60` (flag 4 skips it). d2d's World builds each View from scratch.
- Levels' reference counts and freeing: `FUN_0061a9f0` (`FUN_00643020` -> `FUN_00642f70`: a level and its 8 neighbours count a room in, the idle count reset to 10) and `FUN_0061aa20` (`FUN_00643200`: a level with no room in and rooms built counts +0x1d4 down, then `FUN_00642010` frees it). d2d keeps every level it built. Not traced: whether a level built again keeps what was populated.
- Client draw order: `FUN_00619bd0` (`FUN_004ddb70` calls `FUN_004dd7c0` for each near room), `FUN_006196e0` (the room's +0x10 tile list, put in the grid as walls are), `FUN_00619ea0` (sorts the room's unit list by `FUN_006206b0`'s y first). d2d sorts a slot's units by screen y (`world_view.cpp`), not by that list. Whether the two orders ever differ is not traced.
- Callers that are cited or oracle-only themselves: `FUN_00619720` (`FUN_004de630`), `FUN_0061a140` (`FUN_00553720`), `FUN_0061a330` (`FUN_0053a770`), `FUN_0061aac0` (`FUN_00451620`), `FUN_0061af10` (`FUN_00460e70`), `FUN_0061af60` (`FUN_00475b40`).
- `FUN_0061aae0`: `FUN_00458f40` drops its result; `FUN_0066bac0` uses it to find the linked room's level.
- `FUN_0061ab30`: always 0, so `FUN_00460bf0` always tries `FUN_00474160(0xd, ...)` for a new client unit's light.
- `FUN_0061ae30`: a mask bit for a `FUN_0061ddf0` table entry (`FUN_00537b50`, `FUN_00621f90`); the table is not traced.
- `FUN_0061ae80`: room1 +8 for `FUN_005394a0` (a corpse's spot) and `FUN_0053abe0`; d2d finds the spot from the level (`gamedata.hpp` "Where a saved corpse lies").
- `FUN_0061a070` / `FUN_0061a0c0`: game-calls.tsv lists no caller, and stubs.md doesn't list them. Not traced.

## Small DRLG helpers, run in the emulator

`tools/emu/drlg_small.py` runs stock 1.14d code for these helpers against
hand-written models on random records (the `_dungeon_rig.py` harness:
return value, callee log, whole arena, allocator blocks, fatal-error line,
bytes `ret n` pops; `--mutation-check` breaks the model eight ways). Hooked
and logged, not claimed: FUN_00642ae0, FUN_0061e470, FUN_0066f1a0,
FUN_00666ac0, FUN_0067d710 and the allocator. Offsets: DRLG act +0x47c level
list, +0x94 staff tomb level, +0x8c flags; level +0x10 room list, +0x1ac next,
+0x1d0 id, +0x1b4 act, +0x22c per-room state flags, +0x8 their count; room
+0x24 next, +0x28 flags, +0x30, +0x34 {x, y, w, h}, +0x48 preset type, +0x54
tile grid, +0x58 level, +0x5c preset units, +0x60 other flags.

- Accessors: FUN_00642380 returns room->level + 0x1e0 (the warp coordinates);
  FUN_00642230 the staff tomb level, 0 for a null act; FUN_00642750 the
  LevelDefs line's +0x34 (FUN_0061e470 is the line lookup); FUN_00642a00
  act flags & 1, fatal 0x42e for a null act; FUN_0066baa0 room flags &
  0x30000 (the waypoint bits); FUN_0066bab0 the room's level id; FUN_0066bfc0
  stores edx at +0x30; FUN_00666ec0 stores the picked file at map +4;
  FUN_0067c570 returns `flags[rows[y] + x]` from a grid {flags, rows}.
- FUN_00642390 (level in EDX): with a nonzero count and a flag array, ORs 1
  into `+0x60` of each room whose array entry is nonzero. The array is walked
  in step with the room chain, not bounded by the count.
- FUN_00642bb0(act, id): first level on the act's list with that id, else
  FUN_00642ae0(act, id) allocates one. FUN_00642630(level, x, y): first room
  holding the point through FUN_0066b980, which is half-open [x, x+w) x [y,
  y+h) and signed, unlike FUN_0066b9d0 above; fatal 0x2fd for a null level,
  0x2fe for a level without rooms, 0 when no room holds it.
- FUN_0066b4c0(room, edx, flags): +0x30 = 0, +0x60 = flags & 1; with room
  flag 0x100000 set it calls FUN_0066f1a0(room, edx == 0).
- FUN_0066bfa0: returns +0x5c, but once flag 0x40000 is clear a room hands
  its preset units out one time: the first call sets 0x4000000, later calls
  return null.
- FUN_0066ee70: preset type 1 calls FUN_0067d710, type 2 FUN_00666ac0;
  always sets room flag 0x100000. FUN_0066eea0: a room without a tile grid
  gets a zeroed 0x2c-byte block from the DRLG's pool (RoomTile.cpp line
  0x533). FUN_00666120(src, dst): `*dst = *src; *src = 0`, returns `*dst`.

## DrlgGrid.cpp helpers, run in the emulator

`tools/emu/drlg_grid.py` (same harness; `--mutation-check` 4 ways). A grid
is {cells +0, row offsets +4, width +8, height +0xc, flag +0x10}; a cell
is `cells[rows[y] + x]` (dwords). The op table at 0x749bac (indexed by an op
argument) is hooked and logged, not claimed.

- FUN_0067c430 `[ecx] |= edx`; FUN_0067c480 1 when ecx and `[ecx]` are
  nonzero; FUN_0067c4a0(grid, x, y) signed `0 <= x < w`, `0 <= y < h`;
  FUN_0067c550(grid, x, y) and FUN_0067c4d0 (grid in EAX, y in EDX, x on the
  stack) the cell address; FUN_0067c4f0(grid, x, y, v, op) and FUN_0067c520
  (grid, point {x, y}, v, op) call `table[op](&cell, v)`.
- FUN_0067c6d0(grid, v, op): op on the first w - 1 cells of the last row,
  then on the last cell of every row. FUN_0067c890(grid, list, v): `table[0]`
  on the cell of every list node {x, y, ..., next +0x10} inside the grid.
- Builders: FUN_0067cb80(pool, grid, w, h) allocates (w + 1) * h dwords
  (DrlgGrid.cpp line 0x197): row offsets, then zeroed cells; +0x10 = 0.
  FUN_0067cbf0 (grid, w in EDX, h, cells, rows) zeroes the caller's cells and
  fills rows `i * w`, +0x10 = 0. FUN_0067cc60 (pool, grid, cells, w, h)
  allocates only the h row offsets (line 0x1d0), +0x10 = 1. FUN_0067ccc0
  (pool, grid, base, rect, stride) and FUN_0067cd30 (grid, base EDX, rect,
  stride, rows) make a grid over `rect` {x, y, w, h} of a stride-wide array
  (cells at `base + 4 * (y * stride + x)`; the first allocates its rows, line
  0x1ec); +0x10 = 1.
- FUN_0067cd90 frees any non-null row table (line 0x218), without checking +0x10, and in every case
  clears the cells and rows pointers; FUN_0067cdc0 clears them; FUN_0067cdd0
  allocates a zeroed 0x14-byte record with byte +8 = dl; FUN_0067ce00 (EAX
  record, flag) sets +0xc bit 0, and bit 1 too for a nonzero flag.

## DrlgRoom.cpp helpers, run in the emulator

`tools/emu/drlg_room.py` (same harness; `--mutation-check` 4 ways). Hooked and
logged, not claimed: FUN_0066b720, FUN_0066ab00, FUN_0061aae0, FUN_0061e470,
FUN_00667010 and the allocator (stack arguments that point at the caller's
locals are popped but not compared).

- FUN_0066b4f0(pool, room) frees the chain on room +0x4c (next +4, line 0x58)
  and clears +0x4c; FUN_0066b530(pool, head) frees a chain linked at +0x14
  (line 0xbd). FUN_0066b610(pool, cell, key): drops the first node {key +0,
  type +0xc, next +0x14} of type 1 with that key from the list the cell
  points at, and frees it (line 0x115); the cell must be non-null (the head
  is read at once). FUN_0066b670(pool, a, b) removes key b from list a, then
  key a from list b.
- FUN_0066b790(room**, level, dir, preset): allocates 0x18 (line 0x15f) {level,
  dir, preset, 0, level + 0x1c, 0} and calls FUN_0066b720 with ebx = the node.
- FUN_0066b900(list owner, room, skip, gap): 0 when another listed room (not
  `room`, not `skip`) lies within `gap` on both axes (edge distance, signed),
  else 1. FUN_0066ba20(rect, x, y): rect in 5-unit tiles, half-open.
- FUN_0066bac0: FUN_0066ab00 -> FUN_0061aae0 -> level id; fatal 0x25c, 0x25e,
  0x25f at each null. FUN_0066bb20: fatal 0x26b on null, 0 with room flag
  0x800000, else the level id. FUN_0066bb60: fatal 0x276 on null; 1 when any
  of 0x30000 is set. FUN_0066bba0: preset type 2 jumps to FUN_00667010, other
  types return 0x6eee0c. FUN_0066bcf0 returns +0x2c. FUN_0066bd00(room2, out):
  copies each neighbour's nonzero +0x30, zero-fills the rest, returns the
  count copied. FUN_0066bfd0 copies four bytes of the level record (+0x88..
  +0x8b) to four byte pointers. FUN_0066c040(act, id): the entry with that
  id on the act's +0x90 list (its +4), else the level record + 0x48; a zero id in
  the list is fatal 0x410. FUN_0066c0b0: the room's act; fatal 0x42b, 0x42c,
  0x42d at each null. Verified against a model (2026-12-28), run:
  `tools/emu/drlg_room_act.py --mutation-check`.

## Drlg.cpp act and level helpers, run in the emulator

`tools/emu/drlg_act.py` (same harness; `--mutation-check` 3 ways; FUN_00643020
runs in a second rig that hooks FUN_00642f70). Hooked and logged, not claimed:
FUN_0061e470 (LevelDefs line), FUN_0061eaa0, FUN_00642010 (level teardown,
level in ESI), FUN_00642ae0 (level allocation), FUN_0066c040 and the
allocator.

- FUN_00642740 returns 0. FUN_006427a0(act, x, y): id of the first level
  whose rect (+0x1c {x, y, w, h}) holds the point, half-open through
  FUN_0066b980; 0 when none. FUN_00642820 / FUN_00642840(id): the LevelDefs
  line's +0x94 / +0x98. FUN_006429e0(id): byte +0x780 of FUN_0061eaa0's record
  (the upper bytes of eax are the record pointer's).
- FUN_00642860(act, id): the warp-info entry {id +0, Vis[8] +4, Warp[8] +0x24,
  next +0x44} on the act's +0x90 list, else a new one (Drlg.cpp line 0x3e0)
  filled from LevelDefs +0x48 and +0x68, pushed on the list head.
- FUN_00642190(act): FUN_00642010(level in ESI; pool, 0) then free (line 0xdd)
  for each level, +0x47c = 0; frees the warp-info list (line 0xec) and the act
  (line 0xf2).
- FUN_00642f70(level, n): active count +0xc += n, +0x1d4 = 10, a result of 0
  or less becomes 0; the same for each nonzero Vis level (FUN_0066c040's
  array of 8) found on the act's list, else allocated through FUN_00642ae0.
  FUN_00643020(roomA, roomB): when their levels differ, FUN_00642f70(level of
  A, -1) then (level of B, +1); either room may be null.

## Level teardown and room search, run in the emulator

`tools/emu/drlg_level.py` (same harness; `--mutation-check` 3 ways). Hooked
and logged, not claimed: FUN_0066c100, FUN_006683d0, FUN_00673fe0,
FUN_006674d0, FUN_006754c0, FUN_006427a0, FUN_00642ae0, FUN_006424a0,
FUN_00642630 and the allocator; the CRT memset and FUN_0066b980 run for real.

- FUN_00642010 (level in ESI; stack pool, flag; `ret 8`): with flag set and
  no saved room flags (+0x22c), allocates 4 * count bytes (+8; Drlg.cpp line
  0x7c; count 0 just clears +8) and zeroes them; with flag clear frees the
  buffer (line 0x84). Then, for each room on +0x10 (next +0x24): stores
  `flags(+0x60) & 1` into the buffer when there is one and calls FUN_0066c100
  (room); clears +0x10 and +8. Frees the automap-like block at +0x1b0 through
  FUN_006683d0(pool, ptr); the drlg type at +0 picks FUN_00673fe0 (1),
  FUN_006674d0 (2) or FUN_006754c0 (3), each called (level, flag). Zeroes +0x2c
  (0x180 bytes), +0x1d8 and +0x1e0 (0x4c bytes); with flag clear frees +0x1bc
  (line 0xb7); frees the +0x1cc chain (next +0xc, line 0xc5).
- FUN_00642c30(x in ECX, y in EDX, act, room, level; `ret 0xc`): the room if
  it holds the point (FUN_0066b980), else the first of its near rooms
  (+0x2c count, +8 array) that does; else the level (the argument, or else the act
  level whose id FUN_006427a0 gives, found on the act's level list and
  allocated through FUN_00642ae0 only when none matches),
  initialised with FUN_006424a0 when it has no rooms, then FUN_00642630.

## Preset.cpp and RoomTile.cpp small helpers, run in the emulator

`tools/emu/drlg_preset.py` (same harness; `--mutation-check` 3 ways). Several
take the room in EAX, ESI or EDI. Hooked and logged, not claimed: FUN_00666520,
FUN_0061f0b0, FUN_00643310, FUN_0067c570, the allocator and realloc.

- FUN_00666610(room): with a preset block (+0x20), FUN_00666520 with EAX
  room, ECX level, EDX act, EDI the act's pool. FUN_00666630 allocates the
  0xf8-byte block from that pool (Preset.cpp line 0x70f) and zeroes it.
  FUN_00666a80(room, out1, out2): preset type (+0x48) 2 gives the block's
  +0xf0 / +0xf4, other types give 0 / 0. FUN_00666fd0 / FUN_00666fe0: +0x28 /
  +0x2c of FUN_0061f0b0's record. FUN_00667010(room): `map[8] + 60 * index +
  0x44` from the block's map (+8: index +4, table +8). FUN_00667030(room,
  out1, out2): the map's first two words to whichever outputs are non-null.
  FUN_006675d0(pool, map) frees the sub-block's +4 and the sub-block (lines
  0x597, 0x598), then the map (0x56b).
- FUN_0066e140(kind) returns 0x72 for kind 0xb, else 0x6c. FUN_0066e5e0
  (ESI room, ECX pool, value) pushes a 12-byte node {value, 0, old head} on
  the list the room's +0x54 points to (RoomTile.cpp line 0x37b). FUN_0066dc10
  (ESI out, EDX room, x, y): out +8 = x - room.x, +0xc = y - room.y, then
  FUN_00643310(&x, &y + 1) adjusts both and out +0 = x', +4 = y' + 0x28.
  FUN_0066efb0(ECX pool, EDX tile array, n): for n > 0, reallocates +0x24 to
  `(count + n) * 0x30` (line 0x561), links the first `+0x10 - 1` entries'
  +0x20 to the next entry, ends the chain, and adds n to +0x28. FUN_0066f050
  (EAX room, EDI pool) frees the tile grid's arrays at +0x14, +0x1c, +0x24
  that are set (lines 0x592..0x594), leaving the pointers. FUN_0066f350 /
  FUN_0066f380 (EAX room, EDX a, stack b): 0 unless the room record (+0x50)
  has +0x18 / +0x14 set, else FUN_0067c570 on the grid at +0xf4 / +0xa4 with
  the arguments swapped (grid, b, a).

## Outdoors.cpp, level-link and distance helpers, run in the emulator

`tools/emu/drlg_outdoor.py` (same harness; `--mutation-check` 3 ways; the data
tables are read from the emulated image). Hooked and logged, not claimed:
FUN_0066c040, FUN_0067c4f0, FUN_0067c570, FUN_00678b80, FUN_00678c10, the five
FUN_00678ad0 targets and the allocator.

- FUN_00673fe0(level, flag): with flag 0, +0x14 = 0, otherwise nothing.
  FUN_00673ff0(level, other): `1 << (i + 4)` for the first index i of the
  level's Vis array (FUN_0066c040) holding the other level's id, else 0.
- FUN_00674160 / FUN_006741a0(level, x, y): FUN_0067c4f0 on the +0x14 record's
  grids at +4 (value 0) and +0x2c (value 0 / 0x100), op 3. FUN_006741e0 returns
  bit 10 of the +0x2c grid's flags, inverted; FUN_00674200 is 1 when none of
  0x1b81 is set there. FUN_00675320 allocates 0x268 bytes (Outdoors.cpp line
  0x34c) into +0x14 and zeroes them.
- FUN_006755c0(a, b, s): `v = T0[a + 3b]` (0x6f0fd0); s >= 4 reads T2[s + 2v -
  4] (0x6f06f0), else T1[s + 4v] (0x6f0630); v can be -1.
- FUN_00678ad0(obj, kind byte): kinds 0..4 jump to FUN_00677750, 00677790,
  006789b0, 00678a20, 00678a70 with the object in EAX; other kinds return.
  FUN_00678b10(x1, y1, x2, y2) and FUN_00678b40 (the same on points packed as
  x | y << 16) return `min + 2 * max` of the axis distances. FUN_00678cb0,
  FUN_00678cd0, FUN_00678d10 and FUN_00678d30 look an index up through
  FUN_00678b80 / FUN_00678c10 and read the byte table 0x6f1648 (stride 3) or
  the 12-byte records at 0x6f1518.

## Record, table and packed-point helpers, run in the emulator

`tools/emu/drlg_misc.py` (same harness; `--mutation-check` 3 ways;
FUN_0067a5f0 is checked on 400 random boxes outside `rig.run` because its
object is larger than the arena). Hooked and logged, not claimed: FUN_0067c570,
FUN_0066d3b0, FUN_00678b80, FUN_00678c10 and the allocator.

- FUN_00666130(pool, block) frees block +4 and the block (Preset.cpp lines
  0x597, 0x598). FUN_0066c620(room, out, x, y): with a record at room +0x64
  whose bit 0 is clear, out +0x10 = FUN_0067c570(record + 0x1c, x - room.x, y -
  room.y), else 0. FUN_0066c660(pool, room) allocates the 0x34-byte record
  (DrlgLogic line 0xdf), zeroes it, stores it at +0x64 and returns it;
  FUN_0066cf30 returns its +0x30 (fatal 0x2cd without it). FUN_0066d410 calls
  FUN_0066d3b0 (EAX near room) for each near room.
- The Animate preset's tick (FUN_0066d3b0) is once a client frame: FUN_0044c790
  calls FUN_0061aef0 (a non-null near room) -> FUN_0066d410, and FUN_0044c790 is
  FUN_0044efa0's per-frame step. The frame's length, DAT_0070ef1c, reads 0x28 ms
  and has no writer (4 reads, all in FUN_0044efa0), so d2d's 40 ms is read, not
  assumed. FUN_0044efa0 calls FUN_0044c790 once a pass (one site per game-type
  branch) and moves its frame clock DAT_007a0490 after a stall; that stall
  handling isn't traced against d2d.
- FUN_00670970(obj in EAX, value in EDX, a, flag): record (+0x20) = {value, a};
  a nonzero flag clears bit 1 of record +0xc, zero sets it. FUN_0067d6d0
  allocates the 0x70-byte maze record (line 0xc5) into room +0x20. FUN_0067d7a0
  returns record +0x54 & 0x80; FUN_0067dce0 returns 5 for level 0x75 and 4
  otherwise.
- FUN_00678d70 / FUN_00678df0 (out in ECX, a, b) and FUN_00678db0 (out on the
  stack) look an index up through FUN_00678c10 / FUN_00678b80 and copy the
  three dwords at 0x6f1518 + 12 i, or the three bytes at 0x6f1648 + 3 i, as
  dwords. FUN_0067a5d0(EAX, s) returns `((EAX - s) & 7) * 32 + 0x6f17d8`.
  FUN_0067a5f0(obj, packed point) tests the unsigned 16-bit halves against the
  box at obj +0x6278 (x0, y0, x1, y1), both ends inclusive. FUN_0067b9c0(a,
  b) is the squared distance of two packed points; FUN_0067bbc0 indexes the
  dwords at 0x6f1e28 by `3 * (hi b - hi a) - lo a + lo b`.

## Drlg.cpp tile cache, neighbour free and LvlSub loader, run in the emulator

`tools/emu/drlg_mid.py` (same harness; `--mutation-check` 8 ways, 900 cases).
Hooked and logged, not claimed: FUN_00604ae0, FUN_0066dde0, FUN_0066c040,
FUN_00642ae0, FUN_0066b4f0, FUN_00619730, FUN_0067aaa0, FUN_00679720,
FUN_00648ad0, FUN_006488c0, FUN_00648900, FUN_00665f40, FUN_0067ccc0,
FUN_0067c590, FUN_0066fcf0, FUN_0066fad0, FUN_0066fe00 and the allocator.

- FUN_00642a30(act, out) zeroes 0x30 bytes at `out`, then looks the act's
  first tile up through FUN_00604ae0 (act +0xc, 0x28 slots): act 0 asks for
  (type 0, sub 0), act 1 (0, 1), act 2 (0x1d, 0xc); any other act returns after
  the memset. With no hit it halts at Drlg.cpp line 0x44c (a null act 0x437, a
  null `out` 0x438), else FUN_0066dde0(0, out, 0, 0, 0, first tile) fills it.
- FUN_00643060(level) returns 0 while any of the level's own rooms has status
  below 4 or flag 0x100000. Otherwise, for each of the 8 vis ids of the level
  (FUN_0066c040), it finds that level in the act's list (act +0x47c, next at
  +0x1ac, id at +0x1d0; FUN_00642ae0 builds it when absent), collects the bits
  0x10 << k of the slots in its own vis array that name this level, returns 0
  if a room with such a bit is not ready, and else frees those rooms' tiles
  (FUN_0066b4f0) and near arrays (Drlg.cpp line 0x16f), zeroing +8 / +0x2c. The
  free uses the first level's pool; it returns 1.
- FUN_0067a000(args) is the knockback end point. args +0 is the source (packed
  x | y << 16), +4 the default target, +0x30 the dynamic path (distance byte
  +0x90, target unit +0x58, committed point +0x9c, point count +0x28). With a
  target unit, the end point is the source plus the vector from the unit to the source, scaled
  so its larger axis is `dist / 2 + 1` (C truncating division; a zero larger
  axis leaves the source); static units (types 2, 4, 5) give their position at
  +0x2c -> +0xc / +0x10, others FUN_006488c0 / FUN_00648900 or 0 with no path.
  It then raycasts (FUN_00679720), tells FUN_00648ad0 the result, and returns 0
  without setting +0x28 if the point equals the source (+0x9c already holds
  the pre-raycast point), else stores it at +0x9c
  and sets +0x28 to 1. Redivivus's decompile names the fields of the argument
  record shifted (nOffsetY / nPosX); the oracle pins the offsets above.
- FUN_006704e0(pool, sub) loads a LvlSub's DS1 once (FUN_00665f40 into
  +0x50), halts at line 0x2b6 when it has no substitution groups (file +0x4c),
  and builds per wall layer k two grids: sub +0xa4 + 0x14 k from file +0x2c + 4
  k and sub +0x54 + 0x14 k from file +0x1c + 4 k, over a (0, 0, w + 1, h + 1)
  context; layers 1.. then get flag mask k << 18 cleared (FUN_0067c590) on the
  first array's grids; a floor layer (file +0x18) goes to +0xf4, a shadow layer
  (file +0x44) to +0x108.
- FUN_0066ff50(wall grids, sub) sweeps each substitution group (0x18-byte
  records in file +0x50). Act 1 takes rows and columns from 1 to the room-fit
  limits, applying FUN_0066fad0 (extra 0) where FUN_0066fcf0 accepts; act 2
  from 0, where FUN_0066fe00 matches it draws seed steps (low * 0x6ac690c5 +
  high): applied when `Prob[subtype] < r % 100`, the variant is a second step
  masked (`n - 1 & low`, n a power of two) or `low % n`, and the stamp extra is
  `(width + 1) * (variant + 1)`.
- FUN_0067ad00(args) doubles the byte at +0x14, boxes the current room
  (FUN_00619730), widens the box to the next room when it differs, then pads
  both axes by 10 on each side when the box did not change on that axis (always
  on x with no next room), and returns FUN_0067aaa0(box, args).

## Preset.cpp file cache and POP tile updaters, run in the emulator

`tools/emu/drlg_preset_mid.py` (same harness; `--mutation-check` 5 ways,
1200 cases) and `tools/emu/drlg_pops.py` (3 ways, 300 cases). Import stubs give
GetTickCount 0 (the deadline is 500) and make InterlockedIncrement / Decrement
take effect. Hooked and logged, not claimed: FUN_00665950, FUN_0066b980,
FUN_00604b90, FUN_0061f0e0, FUN_0045c3e0, FUN_00642d10, FUN_0040b3c0,
FUN_00667060 (in drlg_pops only) and the allocator.

- FUN_00665f40(out, pool, name) looks `name` up in the DS1 cache (head at
  0x96d60c, 0x110-byte nodes: name at +0, count +0x104, file +0x108, next
  +0x10c) with a case-sensitive byte compare. A hit adds a reference and returns
  the cached file; a miss allocates the node and the 0x5c file record with
  pool 0 (Preset.cpp lines 0x4e0 / 0x4e1, not `pool`), zeroes the record, copies
  the name, links the node at the head with count 1 and runs FUN_00665950.
- FUN_00666e00(count) (map in ESI) turns each POP's corner pair into position
  (+ the map origin at +0x10 / +0x14) and size (span + 1), and each POP index
  `v` into `(v + (v < 0 ? 3 : 0)) >> 2` less 1.
- FUN_00667060(room, rect, deadline, lib index, flag): halts at line 0xa3b
  without room +0x54. Over the room's wall tile array (+0x14 / +0x18), a tile
  with 0x200 inside the rectangle grown by 1 (FUN_0066b980) is switched on
  (flag 1: +0x24 |= 4, fade time +0x2c = deadline) or off (+0x24 &= ~4,
  flags +0x14 &= ~8); the flags are the dword at tile +0x14 and the offsets here
  are from the start of each 0x30-byte tile. A tile without 0x100 whose
  library index (FUN_00604b90) equals the argument and that lies inside gets
  +0x24 |= 2 and a fade: flag 1 sets +0x29 / +0x2a to 0 / 0xff with +0x2c =
  `deadline - al * 500 / 255` (al = byte +0x28 and the deadline itself for 0),
  flag 0 sets 0xff / 0 with `deadline + (al - 255) * 500 / 255` (deadline for
  0xff).
- FUN_006671e0(room, x, y, other) finds the POP of the room's map (type 2)
  whose bounds (x5, plus the level's PopPad at +0x3c of the LvlPrest record on
  the size) contain the point, then for every near preset room with a live
  room refreshes the other POPs with FUN_00667060 (flag 1; a non-matching POP
  with a zero stored deadline is skipped) and the matching one (flag 0: with
  the shared deadline when its stored deadline is zero, with its stored
  deadline when `other` is set, and skipped when its stored deadline is nonzero
  and `other` is clear), and if any refresh ran rewrites the stored deadlines: 0 for the others, 500 for the match.
- FUN_00667430(level) allocates 8 bytes at line 0xaf9 and halts at 0xafb when
  the level has no LvlPrest row; it stores the record at +0x14 with the file pick
  (FUN_0045c3e0 on the level seed, or -1 with no files) and tail-calls
  FUN_00642d10. FUN_00668240(file) frees the DS1 data (client free, line
  0x4f8), the group array (0x4f9), each preset unit with its map AI position
  and record (0x597 / 0x598 / 0x56b) and the record (0x505).
- FUN_00668300(pp) drops one reference on the cached file; at 0 or below it
  unlinks the node (head or predecessor), frees the file as above, frees the
  node (line 0x538) and nulls `*pp`. Not tested: a `*pp` that is in no node
  would make the stock code decrement a count at address 0x104 (the original
  does not check before the InterlockedDecrement), so the oracle only builds
  files that are cached.

## Preset.cpp object presets and RoomTile.cpp counters, run in the emulator

`tools/emu/drlg_presets.py` (same harness; `--mutation-check` 3 ways, 600
cases) and `tools/emu/drlg_tiles.py` (6 ways, 1200 cases). FUN_00643560 is
replaced by a fixed linear map the model shares; the grid object
FUN_006663c0 builds lives on the emulated stack, so only its being the same in
every call is checked. Hooked and logged, not claimed in these two files:
FUN_00643560, FUN_0066bf30, FUN_0067c570, FUN_0067c550, FUN_0067cd30,
FUN_0067cdc0, FUN_006661a0, FUN_0066b980, FUN_00604ae0, FUN_00604bc0,
FUN_0066f050 and the allocator.

- FUN_00666220(x, grid) (map in ESI, pool in EDI) adds five preset units per
  row (objects 0x28, 0x29, 0x29, 0x29, 0x2a at world x - 5, 0, +5, +10, +15,
  flag 1, linked at map +0x38) and skips three more rows after a grid cell of
  type 4 with sub-type 0, 4, 8, 0x10, 0x1d or 0x27. FUN_006663c0(map, pool in
  EAX) fills a floor-layer grid, and for Def 0x1b places once globally (x = -1),
  else for every type 2 / sub-type 0x18 cell places at that column and skips 4.
- Who runs them: FUN_00667890, the first time a room of a preset comes up,
  for LvlPrest Def 1, 3, 26..28 and 300 when the room has flag 0x40000.
  FUN_0066b3e0 sets that from level +4 bit 0x10, which FUN_00642ae0 sets
  from act +0x8c bit 0: the client's DRLG only. The record is the
  preset's (room +0x20 → +8): +0xc its DS1, whose +0x10 is the file's
  height − 1, +0x3c its first floor layer. The units are objects 0x28..0x2a
  (Objects.txt River1..3, drawn: Trans 7, 8 frames, FrameDelta0 128) and 0x41
  ("invisible river sound1"), flags 1; the client's room bring-up
  (FUN_00466820) makes each unit with flags bit 0 as a client-only unit.
  `tools/emu/drlg_river.py` runs FUN_006663c0 for real (only FUN_0066bf30
  hooked) on the 18 DS1s of those Defs; d2d: `drlg::river_rows`,
  tests/test_drlg_river.cpp. 0x41's sounds are its client object loop (Sounds.txt
  2599 `object_river`, any mode, the table at 0x7295f8): d2d keeps them as
  `river_sounds`, not drawn, looped in sight as the level's objects
  (`ClientSession::object_sounds`); `debug rivers` lists them,
  tests/smoke_d2d.py checks the camp's.
- FUN_00666990(room, pool) allocates 0x30 bytes once (line 0x7ac) for at most
  six navigation points, taken from wall grid cells of type 10 with sub-type
  0x17 to 0x1b, stored as world x + 2, y + 2, and records the count at +0xf4.
- FUN_0066ece0 counts per cell wall (bit 1), floor (bit 2, or inside the room
  when asked) and roof (0x8000000) tiles; FUN_0066edb0 counts orientation 3 as
  a wall, 10 and 11 as a wall or, when the floor flags are negative, six floors;
  FUN_0066d290 looks each 0x8000003 cell's tile up (FUN_00604ae0) and adds
  `matches - 1` to floors / walls / roofs when the library flags have 0x100,
  setting room flag 0x8000000. FUN_0066eee0 allocates the floor, wall and
  (only when absent) roof arrays of count * 0x30 at lines 0x545 / 0x54b /
  0x551; FUN_0066f0b0 frees them (FUN_0066f050), the map links (0x5ad), the
  animated tile lists (0x5b9 / 0x5ba) and the grid (0x5bd).
- FUN_0066fe00(x, y, wall grids, sub) (group in ESI) says a LvlSub group fits
  when every cell has the same tile type (grid flags) and, where the sub floor
  has bit 2 / the sub wall has bit 1, the room's matching bit is set and the
  flags agree on the bits of 0x3f0ff00 (the floor and wall checks run only
  when the file has a floor layer (+0x18) and a wall layer (+0x14)).

## DRLG path helpers and OutPlace edge borders, run in the emulator

`tools/emu/drlg_path.py` (same harness; `--mutation-check` 7 ways, 1600
cases). The direction table at 0x6f18d8 and the sine table at 0x707800 are read
from the emulator. Hooked and logged, not claimed: FUN_0064d910, FUN_0067a420,
FUN_0067a630, FUN_006487f0, FUN_0064fd70, FUN_0064fe40, FUN_00679720.

- FUN_00675de0 / FUN_00675eb0(out in EAX, level rect in ECX, variant in EDX,
  direction) place `out` beside the level rectangle: the first starts a south
  edge at the left, west at the top, north at the right and east at the
  bottom; the second is its mirror (south at the right, west at the bottom,
  north at the left, east at the top). Variant 1 shifts by 0x10 along the edge,
  2 and 3 by 8 on the west / east edges (Redivivus marks FUN_00675de0
  unreferenced; neither is called from a function traced here).
- FUN_0067a4a0(args) walks a path's points (+0x9c, count +0x28): hops of at
  most one tile in each axis use FUN_0064d910 (room, x, y, width, pattern: any
  hit fails), longer hops FUN_0067a420 (a false answer fails); 1 when all pass.
- FUN_0067a690(node, ctx) counts a visit; below 4 it advances the seed pointer
  by 4 and calls FUN_0067a630; at 5 it climbs to the parent (0 past the root),
  advances its seed pointer, and re-rolls its direction `+ *seed & 7`, or with
  ctx +0x36fd0 set `table[step & 0x1f] + *seed + dir & 7` on the context's seed.
- FUN_00678e30(path) (ECX): with source and target (dwords at +0 / +4) on the
  same tile it zeroes +8..+0x18 and returns 1. Otherwise FUN_0064fd70 gives the
  unit vector (+8 / +0xc) and the facing, stored as the byte +0x1c (minus 0x20 and
  0x3f when flag 0x200 of +0x20 is set); the velocity (+0x10 / +0x14) is `vector
  * speed (+0x18) >> 8` (32-bit product); it returns 0 only when both axes'
  velocities exceed the remaining distance << 16.
- FUN_00679190(missile) halts at line 0x1ea without a unit, 0x1eb without its
  path (+0x58); it adds `table[(idx + 0x80) & 0x1ff] * r` to the word at +0x10
  and `table[idx] * r` to +0x12, r = byte +0x68, idx = `(dir * 8 - r * 256) &
  0x1ff` with dir from FUN_006487f0. The x87 control word is set to 0xc00 around
  the conversions: they truncate toward zero. The Redivivus decompile says
  ROUND; the oracle's `round` mutation (nearest) is caught.
- FUN_00679a60(target ptr in EDI, path in ESI) asserts the owner is a player or
  monster (line 0x144), the path type (+0x3c) is not 4 (0x145) and the target
  has nonzero x (0x146) and y (0x147). With velocity (+0x7c) zero, before or
  after one FUN_0064fe40 step, the target becomes the path's current tile and it
  returns 0; otherwise it returns FUN_00679720 on the current tile and the target.
- FUN_0067a9f0(args, node in EAX) walks the node chain to the root keeping a
  point only where the step to the parent changes (the root is skipped), collecting
  up to 0x4e points, and returns 0 for fewer than 2 or more than 0x4d (77), so a
  chain that yields 0x4e points returns 0; otherwise it copies
  them start first to the path points and returns the count.

## The five large generators against d2d's port

`tools/emu/drlg_generators.py` (`--mutation-check` 3 ways). FUN_00665950
(DS1 parse, 1507 B), FUN_00667970 (preset area, 1323 B), FUN_00675850 (outdoor
border placement, 1295 B), FUN_006719f0 (the Arcane Sanctuary's maze, 2379 B) and
FUN_00677880 (act 3 outdoor placement, 4132 B) call too many hooked callees
for a model of their callee log, so the oracle runs each for real, counts
its entries with a code hook, and diffs game.exe's level and tile dump with
d2d's `drlg-dump` (the project's port, `diff_drlg.compare`): levels 2 and 8
(parse, preset area), 40 and 79 (preset area), 104 and 106 (outdoor border placement),
74 (Arcane Sanctuary), 76, 79 and 83 (act 3), seeds 1-8 each: identical.
Which level reaches which generator was measured with the same hook (seed 1,
levels 1-132): FUN_00677880 runs on levels 75-102, FUN_00675850 on 104-106 and once or
twice on levels 2, 8, 9, 18, 40, 55, 103 and 107, FUN_006719f0 only on 74, FUN_00665950 only
while the tables load (the cache then serves every level).

Not reached: this is equivalence of the end result on those rows, not of each
generator step by step. The function bodies' intermediate state, their callee
order and the paths no row takes (other acts' branches of FUN_00677880, the
preset branches FUN_00667970 takes only for levels not listed, difficulty above
Normal) are not compared, and the run used the `drlg-dump` of an existing
build (2026-10-29) rather than one from this tree.

## The ported generator's smaller functions, every level

`tools/emu/drlg_entered.py` runs the same check wider: every level 1-136,
seeds 1-3, d2d's `drlg-dump` against game.exe for the level and tile dump,
the rooms' units brought up in shuffled order, and the rooms' seeds
(`diff_drlg.compare`), with a code hook on the entry of each ported DRLG
function in its `ENTERED` table. Every one must be entered by a level's
generation (the table load's entries aren't counted), and every run must
match; `--mutation-check` corrupts d2d's side three ways on level 2.
The table holds the functions cited from `components/drlg/` that the run
enters; FUN_00665860, FUN_006658e0 and FUN_0066ceb0, ported but never entered, stay out. The same limit as above:
equal end results for those seeds, not each body step by step, at Normal.

## Record, teardown and list helpers, round two, run in the emulator

`tools/emu/drlg_more.py` (same harness; `--mutation-check` 6 ways). FUN_0067cd90
(free the block at slot +4, zero the slot), the CRT memcpy and memset run for
real. Hooked and logged, not claimed: FUN_00666520, FUN_0061f310 and the
allocator.

- FUN_006660b0(pool, {count, rows}) clones a Preset row table: an 8-byte header
  (Preset.cpp line 0x574), then 12 * count bytes (0x579), the rows copied; it
  returns the header {count, copy}. FUN_006665b0(room) frees a room's preset
  record (+0x20): FUN_00666520(room), then record +0xf0 if set (lines 0x6f7)
  and the record (0x6fa), and clears +0x20. FUN_0066c6e0(room) is the DrlgRoom
  counterpart for the logic record (+0x64): with bit 1 of its first dword it
  clears the buffers at +8 and +0x1c, frees the +0x30 chain through each
  block's +0x2c (line 0x101), frees the record (0x106) and clears +0x64.
- FUN_0067d1e0(pool, slot) frees a circular list kept by its head: every node
  after the head through +0x10 (line 0x114), the head last (0x117 when the walk
  comes back to it; a head whose +0x10 points to itself is therefore freed at
  0x114 and again at 0x117; 0x11f when the list ends at 0 or is empty), then clears
  the slot. FUN_0067d610(room) frees the maze record (+0x20): four buffers
  (+0, 0x14, 0x28, 0x3c), the ring at +0x50, the record (Maze.cpp line 0xad),
  and clears +0x20. FUN_0067d680(room) does the first two steps and keeps the
  record and +0x20.
- FUN_0066e160(obj in ESI, arg): fatal 0x273 without the object, 0x274 without
  its record (+0x10); when the record's type byte (+0x2c) is neither 0x62 nor
  0x6c (arg 0xb: 0x72), +0x10 = FUN_0061f310(record +0). The call also passes
  EDX, whose low byte is the wanted type: the caller's upper 24 bits ride
  along. FUN_00670810(level) is fatal 0x1c / 0x1e without the level or its
  table (+0x14) and returns whether table[act byte +0x450 + 1] is 1.
- FUN_00670c10(obj in EAX, key in ESI, a, b, flag) walks the list at +0x10 for
  the first node whose record (+0x20) has bit 1 of +0xc clear and key == ESI,
  then does what FUN_00670970 does (record = {a, b}; flag nonzero clears bit 1,
  zero sets it) and returns the node; 0 when none matches. FUN_0067b1c0(obj)
  hands out the next of 200 zeroed 0x38-byte slots from +0x404 (count at
  +0x2fc4), 0 when used up.

## Geometry, direction and list-link helpers, run in the emulator

`tools/emu/drlg_geom.py` (same harness; `--mutation-check` 8 ways). FUN_0067a630
needs a game object of 0x37000 bytes and is checked on 320 random cases on the
emulator's own memory. FUN_00643560 (scale a pair by 5) and FUN_00678f00 (halve
a vector until both parts fit 0x10000) run for real. Hooked and logged, not
claimed: FUN_0066bf30 (handed arena nodes), FUN_0066dde0, FUN_0067c4f0,
FUN_00679a60, FUN_0064fd70 (writes the case's vector) and FUN_00679530.

- FUN_0067a550(a, b) on packed points is `min + 2 * max` of the axis distances
  (the same as FUN_00678b40). FUN_0066d7f0(i) reads the dword table at
  0x6eef20. FUN_0067d280(point, out x, out y) stores the signs (-1, 0, 1) of the
  difference to the point at +0x10. FUN_0067d7e0(out, side, step, ESI source)
  sets +8, +0xc to 0x40, 0xa0 (side 0) or 0xa0, 0x40 (side 1) and +0, +4 to
  the source point plus the step table at 0x6f1f7c (index side + 2 * step, 8
  bytes apart).
- FUN_0067a630(obj in EAX, record in ESI): when obj +0x36fd0 is set, the 64-bit
  LCG at [obj +0x36fd4] steps (the low seed word times 0x6ac690c5, plus the high word, as a 64-bit result split into the new low and high words) and the direction
  at record +0x10 becomes `(T[low 5 bits] + *[record +0xc] + dir) & 7` with T
  at 0x6f18d8; without it just `(*[record +0xc] + dir) & 7`.
- FUN_00666170(arg; EAX, ECX, EDX) allocates a node through FUN_0066bf30, sets
  bit 0 of its +0x1c and pushes it on the room's list (+0x38). FUN_006661a0
  (x in EAX, y in ECX, pool in EDI, room in ESI) does that for each 0x28 across
  a row: x and the end (x + room width) are scaled by 5 (FUN_00643560), y too,
  one node per step. FUN_0066c7f0(room, arg) calls FUN_0067c4f0 for each
  entry (0x30 bytes, +0x14 flags) with bit 2 set and none of 0x1c000.
  FUN_0066def0(obj, head slot, 4 args) takes the next 0x30-byte row of the
  list at +0x54, links it before [slot] (or ends the chain), counts it and
  calls FUN_0066dde0 on it.
- FUN_00679f70(obj) asks FUN_00679a60 for the new position of obj +4 (record
  +0x30), compares both 16-bit parts with obj +0 and returns 0 when equal;
  else it stores the position at record +0x9c, sets +0x28 and returns 1.
  FUN_0067a390(scale, out, a, b) lets FUN_0064fd70 fill a vector, scales each
  part `x * scale >> 8` (32-bit imul, arithmetic shift), stores it and returns
  the larger absolute part; it halts 0x331 from 0x200000, after the store.
  FUN_0067a420(obj, a, b) returns 0 without a scale (+0x7c); otherwise the
  scaled vector must not be zero (fatal 0x342), is clamped by FUN_00678f00
  and handed to FUN_00679530.

## Ten more DRLG functions, run in the emulator

`tools/emu/drlg_finish.py` (`--mutation-check` 44 ways, 2,010 cases): each
function runs from stock game.exe 1.14d on random records against a
hand-written model; its callees are hooked and compared in order, with the
registers and stack arguments they get. The first reading of each came from the
Redivivus Ghidra database (program `win`, which reports no revision) as a
candidate; the emulator is what settled it, including which registers carry
the arguments and that FUN_0067c570 takes y on the stack.

- FUN_0066d750(src in ECX, dst in EDX) copies one animation frame between
  rooms. With a destination, the frame is node +8 of the first animation list
  (tiles +4 of room +0x54) among the source's near rooms (array +8, count
  +0x2c), or 0 when there is none or no source; it goes to every node (chain
  through +0x10) of every near room of the destination. No destination, no
  write. The source is never written.
- FUN_00675f80(level rect EAX, output rect ECX, variant EDX, corner on the stack)
  has no caller, jump or pointer in game.exe (byte scan) and is in stubs.md.
  Corners 0..7 set the output's x, y beside the level rect {x, y, w, h}: 0 and 1
  below it (y + h), 4 and 5 above (y - output h), 2 and 3 left (x - output w), 6
  and 7 right (x + w). Variant 1 shifts the other axis: x by `-8 - w / 2` (0, 4),
  `w / 2 + 8` (1, 5), y by `-h / 2 - 8` (2, 6), `h / 2 + 8` (3, 7), halves of
  the output size truncating toward zero. Other corners write nothing.
- FUN_00676fc0(list ECX, n EDX) is Act 2's placement check: the rect at list +
  8 + 16 n against each earlier rect i < n (16 bytes apart) except
  i = the entry's previous id (table 0x6f0a28, 16 bytes a row, first dword),
  through FUN_0066b860(rect n, rect i, 0); the first 0 gives 0, else 1. A
  negative n runs no test and gives 1.
- FUN_0066f990(LvlSub row in EBX, outdoor state on the stack): with no groups
  (file +0x4c) it does nothing at all. Otherwise a previous border (state +0x14)
  of -1 becomes 0x3e. A BordType (row +0x44) of 0 draws
  FUN_0045c3e0(level +0x1c4, count) for the start group; groups (0x18 bytes
  from file +0x50) are tried from (draw + i) % count in turn by
  FUN_0066f690(state, row, group), stopping at the first that places, when
  BordType is 0. Any other BordType never draws, starts at group 0 and tries
  every group. A negative count draws once and tries none.
- FUN_006707a0(grids ECX): a lookup id (+0x30) of -1 is nothing; else
  FUN_0061fa90(id) gives the first LvlSub row and, for each set bit of the mask
  (+0x38, all 32 bits, rows 0x15c apart), FUN_006704e0(DRLG +0x464 of the
  level (+0x58) of the room, row) loads its file, then FUN_00670170(grids, row)
  when the row's CheckAll (+0x40) is 0 or FUN_0066ff50(grids, row) when it is
  set.
- FUN_00670d70(source EAX, direction EBX, pick flag on the stack) allocates a
  maze room (FUN_0066b3e0(source's level, 2)), sets its size (+0x3c, +0x40)
  from the new room's own level's LvlMaze row (+0x14 of the level, SizeX +0x10,
  SizeY +0x14), and asks FUN_00670880(direction, room) to replace the source.
  Refused: FUN_0066c100 frees the room and the result is 0. Else FUN_0066b5e0
  links the two (direction on the stack), FUN_00670c70(room) picks the presets
  when the flag is non-zero, and FUN_0066b970 adds the room to the source's level.
  FUN_00670e70 (also unreferenced; stubs.md) calls it with its flag unchanged and
  then picks the preset (FUN_006709b0, arg 1) of the source when the flag is set
  and of the new room.
- FUN_00673b10(level ECX) stores FUN_0061f490(level id +0x1d0) at level +0x14 and
  tail-calls FUN_00642d10(level +0x1b4, level) for the size and alignment.
- FUN_0067db00(wild data ECX, x EDI, y ESI, level EBX, preset on the stack) asks
  FUN_0067c570(wild +0x2c, x, y) for the grid flags (y is its stack argument:
  the push of ESI at the entry) and, with bit 0x400, FUN_006743c0(level, x, y,
  preset, direction, 0) with direction +1 for level id exactly 0x6e and -1
  otherwise; it returns 1, else 0.
- FUN_00679b30(path-type argument ECX) smooths a path. Source and destination
  are the packed points at +0 and +4 (x in the low half, y in the high), the step
  limit is +0x18, the dynamic path +0x30 (count +0x28, direction offset +0x98,
  points +0x9c). Each step: stop when the position is the destination;
  FUN_00678d70 gives the direction triplet, each entry plus the offset and 7;
  FUN_006793e0(path argument, position, triplet) picks a free direction. None
  found, or the reverse of the last direction, ends the walk, storing the
  position unless nothing has moved. Otherwise the position moves by the 0x6f1798
  table (x and y words wrap at 16 bits separately) and a different direction from
  the last stores the position it left. A walk that ends having stored nothing
  on its last step stores its final position; the count is written and returned.

**Stepped collision walk (FUN_00678f70).**
the path context is in ECX and the movement record in EDX. A zero at movement
+0x18 returns 0; otherwise FUN_00678e30 updates it and the function again
returns 0 if that field or both velocity components (+0x10, +0x14) are zero.
The packed start and destination at +0 and +4 contain unsigned 16-bit x and y.
Each is converted to 16.16 with 0x8000 added. FUN_00678f00 scales local copies
of the velocity components, and the larger absolute component is the threshold.
The walk returns 1 when both absolute differences from the destination are
strictly below that threshold. Before returning it asserts that neither current
coordinate is 0x80008000 (lines 0x1df and 0x1e0). Otherwise it advances by the
scaled velocity; only when the integer x or y changes does it call
FUN_0064d9b0 with context +8, the new unsigned x and y, context +0x24 and
+0x2c. A nonzero collision result returns 0. This function has no recorded
caller in game-calls.tsv; its behavior here is read from its code and assembly.
`tools/emu/drlg_walk_oracle.py` compares 1,296 synthetic calls and ordered
collision arguments against a model. It scripts the movement update and
collision helper, runs velocity scaling for real, and does not check the
helper's collision behavior, the abort paths or coordinate wraparound.

**Bounded path expansion (FUN_0067a740).** EDI
holds the search state, while the cost bound and path argument are stack
arguments (the callee pops eight bytes). The current node starts at state +0.
The function returns that node if its packed coordinates (+8) equal the target
at path +4, or if either coordinate is outside the inclusive state bounds at
+0x6278..+0x627e. It returns null after more than 10,000 iterations. A candidate
is the current node's point plus the direction-table entry at 0x6f1958, with
each coordinate truncated to 16 bits. Its grid cell uses the stride and offsets
at state +0x6284..+0x628c and the array at +0x6290. For a zero cell,
FUN_0064d910 tests collision with path +8, +0x28 and +0x2c; a nonzero result
marks the cell 1 and advances via FUN_0067a690. Otherwise the tentative cost is
the current node's signed 16-bit cost plus 2 for an axial step or 3 for a
diagonal. An existing nonzero grid value strictly below that cost rejects the
candidate; otherwise the cell is updated before the bound check. The heuristic
is min(abs(dx), abs(dy)) + 2 * max(abs(dx), abs(dy)); the signed 16-bit sum
of heuristic and cost must not exceed the bound. A child is allocated from the
state's 900-entry, 0x1c-byte node pool if needed; exhaustion returns null.
Its parent, costs, point and direction table are filled. When state +0x36fd0
is nonzero, direction selection also advances the seed at +0x36fd4. The child
is returned early if its signed heuristic is less than the unsigned byte at
path +0x14; otherwise expansion continues. FUN_0067aaa0 calls this routine and
retries with a larger bound. The collision helper and direction tables are not
independently verified by this static reading.

`tools/emu/drlg_expand_oracle.py` runs 80 one-step cases across eight
directions and one three-step straight walk. Cases include destination and
bounds exits, a blocked cell, visited costs below / equal to / above the
candidate, the cost bound, a full node pool and a randomized direction draw.
Collision, direction selection and backtracking are hooked; the oracle checks
arguments, resulting grid costs, allocated child fields and the random seed.
It does not check a general search or d2d parity.

**The whole search (FUN_0067ad00).** `tools/emu/drlg_bounded_path.py` runs it
with everything it calls, on random walls in one room or two, and compares the
points with a model; only the collision test and the rooms' boxes are hooked.
The box is the rooms' together, with 10 subtiles more a side on an axis where
that is no wider than the start's room. The first bound is the start's own
heuristic, and each failed search raises it by 5 while it stays under path
+0x1c. FUN_0067a690 tries up to five ways from a node (eight from the start),
turned by the row of 0x6f17d8 for how far the target is off the way it came
(FUN_00678d10), then falls back to the node before. FUN_0067a9f0 keeps a point
where the way changes; **one point alone, a clear straight line, counts as no
path**, and so do more than 77. When it leaves the box the path ends outside.

**What walks with it.** The path type is unit path +0x38. Type 16 is set only
by FUN_00663e00 and FUN_00663ed0, which nothing calls. Type 0 (with 0 steps)
is set as a monster's mode goes to GH (0x5a7e30..0x5a7e43); a new monster has
type 2, and every walk sets its own. What keeps the unit's type is Charge's
start (FUN_005cf6b0: Duriel, the vipers), which asks FUN_00649970 for 0x14
steps itself. So this is the path of a charge started right after a get-hit,
and with nothing between the two it finds none.

## Oracle-only helpers d2d does the same

These DRLG helpers each had an oracle against a model but no d2d
citation. Each was read in Ghidra against the d2d code that does the same step
and is now cited there. game.exe's grid reads and ops don't check the range
themselves (their callers test `FUN_0067c4a0` first); `Cells::get` and
`Cells::op` check it too. Not cited: pool, allocator, free and
record-accessor code (d2d keeps its rooms, levels and grids in vectors),
the distance helpers `FUN_00678b10`, `FUN_00678b40` and `FUN_0067a550`
(no callers; d2d's road search writes the same min + 2 max inline).
The rest weren't compared here.

| game.exe | What d2d does the same | d2d |
|---|---|---|
| `FUN_00642230` | the Act 2 boss tomb (act +0x94), through `FUN_0061aeb0` | `Act2::join` (`roll_act2_tombs(...).boss`), `components/game/world/quests/act2.cpp` |
| `FUN_00642630` | a level's first room holding the point, half-open (`FUN_0066b980`) | `room_holding`, `components/game/gamedata/gamedata.cpp` |
| `FUN_00642750` | LevelDefs +0x34, the level type the automap's lookup keys on (`FUN_00457cf0`) | `automap_cel`, `apps/d2d/panels/automap.cpp` |
| `FUN_00642860` | a level's Vis / Warp node from LevelDefs +0x48 / +0x68 | `level_vis`, `components/drlg/outdoor_data.cpp` |
| `FUN_00642a00` | the act's client flag (+0x8c bit 0): `FUN_0061b920`'s ring steps every 5th frame with it, else 7th; d2d has only the client's ring (5), not the flag-clear branch | `step_client_ring`, `components/game/gamedata/gamedata.cpp` |
| `FUN_00642bb0` | the act's level with that id, made (`FUN_00642ae0`) when there is none | `GameData::level` |
| `FUN_00666ec0` | a preset room's picked file, the cell's `(flags >> 16) & 0xf` | the plain-room pass in `generate_outdoor`, `components/drlg/outdoor.cpp` |
| `FUN_00666fd0` | a LvlPrest row's SizeX (+0x28) | `Gen::cells_of` |
| `FUN_00666fe0` | a LvlPrest row's SizeY (+0x2c) | `Gen::cells_of` |
| `FUN_00667430` | a preset level's file: `FUN_0045c3e0` on its seed (+0x1c4) over LvlPrest Files; -1 for 0 Files, where d2d's roll gives 0 | `preset_file`, `components/drlg/maze.cpp` |
| `FUN_0066b790` | a room's neighbour node {level, side, preset}, put in side order by `FUN_0066b720` | `Gen::neighbours`, `components/drlg/outdoor.cpp` |
| `FUN_0066b900` | a room clear of every listed room but its neighbour, gap 0 | `generate_maze`'s `place`, `components/drlg/maze.cpp` |
| `FUN_0066b9d0` | a point in a room, right and bottom edges inclusive | `logic_areas`' `mark` and `flood`, `merge_areas`' `join`, `components/drlg/room_tiles.hpp` |
| `FUN_0066bab0` | a room's level id, under `FUN_0061a1b0` | `start_level`'s `area_level`, `components/rules/monsters/monsters.cpp` |
| `FUN_0066bfd0` | LevelDefs Intensity / Red / Green / Blue (+0x88..+0x8b), under `FUN_00619d70` | `level_light`, `components/game/gamedata/gamedata.cpp` |
| `FUN_0066cf30` | a room's Logicals area list (+0x64 record's +0x30), under `FUN_0061ad50` | `areas_of`, `components/game/gamedata/gamedata.cpp` |
| `FUN_0066ee70` | a room's tiles: a plain room (type 1) by `FUN_0067d710`, a preset room (type 2) by `FUN_00666ac0` | `RoomLayer::bring_up`, `components/drlg/room_tiles.cpp` |
| `FUN_0066f990` | a LvlSub row's groups from a rolled start (0 when `BordType` isn't 0), stopping at the first stamp when it is | `Gen::border_subs`, `components/drlg/outdoor.cpp` |
| `FUN_006707a0` | each LvlSub row of the type whose `mask` bit is set | `stamp_room`, `components/drlg/outdoor.cpp` |
| `FUN_00670810` | LvlMaze Rooms for the difficulty is 1: type 33's def then skips 0x3ea (`FUN_006709b0`); only the Frozen River, Drifter Cavern and Icy Cellar | `generate_maze`'s `one_room` |
| `FUN_00673b10` | a maze level's LvlMaze row (`FUN_0061f490`) at level +0x14. `FUN_0061f490` takes the first row naming the level, `build_maze` the last; no level has two rows in LvlMaze.txt | `build_maze`, `components/game/gamedata/gamedata.cpp` |
| `FUN_00673ff0` | a contact's bit, `1 << (slot + 4)`, 0 past slot 7 | `Gen::contact_bit`, `Gen::waypoint` |
| `FUN_00674160` | a substituted floor cell clears both grids (op 3, value 0) | `Gen::sub_apply` |
| `FUN_006741a0` | a substituted empty cell: def grid 0, flags 0x100 (op 3) | `Gen::sub_apply` |
| `FUN_006741e0` | a cell is taken when its flags have 0x400 | `Gen::sub_match` |
| `FUN_00674200` | a cell is free when its flags have none of 0x1b81 | `Gen::free_cell` |
| `FUN_006755c0` | a barricade edge's def: the 0x6f06f0 pairs (881 / 957 + kind) | `Gen::barricade_borders` |
| `FUN_00676fc0` | Act 2's chain check: clear of every earlier record but its link | `place_chain`'s `fits` (its first loop), `components/drlg/drlg.cpp` |
| `FUN_00678ad0` | the act's layout by act number | the `layouts.actN_layout` calls, `components/game/gamedata/gamedata_load.cpp` |
| `FUN_00678b80` | the 5x5 direction index under `FUN_00678cf0` | `Gen::dirval` |
| `FUN_0067b1c0` | the search pather's next node of 200, none when the pool is spent | `search_path`'s `relax`, `components/rules/monsters/monsters.hpp` |
| `FUN_0067c430` | grid op 0, OR (the table at 0x749bac: or, and, xor, set, set-if-zero, and-not) | `Cells::op`, `components/drlg/outdoor.cpp` |
| `FUN_0067c480` | a grid with cells | `logic_areas`' `flood` (`orients.empty()`) |
| `FUN_0067c4a0` | a cell inside the grid | `Cells::in` |
| `FUN_0067c4f0` | a grid op through the table at 0x749bac | `Cells::op` |
| `FUN_0067c550` | a cell's address | `Cells::op` |
| `FUN_0067c570` | a cell's value | `Cells::get` |
| `FUN_0067c890` | op 0 along a list of cells inside the grid | `Gen::roads` (0x80 along each road) |
| `FUN_0067cb80` | a w x h grid of zeroed cells with its row offsets | `Cells::Cells` |
| `FUN_0067d280` | the signs of an outline step | `Gen::borders`, `Gen::barricade_borders` |
| `FUN_0067d7a0` | a plain room on a road (maze record +0x54 & 0x80), under `FUN_0066ba90` | the room check `open` (FUN_00552560), `components/game/objgroups.cpp` |
| `FUN_0067dce0` | the barricade column: 5 for the Frozen Tundra (117), else 4 | `Gen::barricade_borders` |

Plumbing d2d's containers replace (listed in replaced.tsv): it keeps its
levels, rooms, grids and DS1s in vectors for the game's life, so there is
nothing to allocate, free or rebuild. The level and act teardown
`FUN_00642010`, `FUN_00642190` and the rebuild's bit restore `FUN_00642390`;
the preset record's frees `FUN_00666520`, `FUN_006665b0`, `FUN_00666610`,
its allocation `FUN_00666630`, the preset level's `FUN_006674d0`, the map's
`FUN_006675d0`; the DS1 cache's frees `FUN_00668240`, `FUN_00668300`,
`FUN_006683d0`; room lists `FUN_0066b4f0`, `FUN_0066b530`, `FUN_0066b610`
and the logic record's `FUN_0066c6e0`; the tile arrays' counts, allocation
and frees `FUN_0066ece0`, `FUN_0066edb0`, `FUN_0066efb0`, `FUN_0066f050`,
`FUN_0066f0b0`; the maze and outdoor levels' `FUN_00673fe0`, `FUN_00675320`,
`FUN_006754c0`; grids and nodes `FUN_0067cd90`, `FUN_0067cdc0`,
`FUN_0067cdd0`, `FUN_0067d1e0`; the maze record's `FUN_0067d610`,
`FUN_0067d680`, `FUN_0067d6d0`.

Left oracle-only, and why:

- d2d keeps every level it built: the levels' reference counts and
  idle free `FUN_00642f70`, `FUN_00643020`, `FUN_00643060` (see "Which of
  these d2d does" above); LevelDefs SaveMonsters (+0x94, `FUN_00642820`),
  which `FUN_005431f0` / `FUN_005433f0` read before keeping a released
  room's monster, isn't read by d2d.
- LevelDefs LOSDraw (+0x98, `FUN_00642840`), the draw gate in
  `FUN_004dc710`: d2d doesn't read it.
- No room1 record in d2d: `FUN_0066b4c0` and `FUN_0066f1a0` (a room1 freed:
  room2 +0x30 cleared, its tiles dropped, act +0x468 counted), `FUN_0066bfc0`
  (room2 +0x30 = the new room1), `FUN_0066bcf0` / `FUN_0066bd00` (the near
  array copied into the room1), `FUN_0066c0b0`.
- Not compared with d2d's side: `FUN_006704e0` (a LvlSub's DS1 loaded once,
  then its substitution grids built; it halts on a file without groups,
  where d2d reads the layers directly), `FUN_00642a30` (the act's first tile),
  `FUN_00642c30`, `FUN_006427a0`, `FUN_006660b0` (a DS1 path table's copy),
  `FUN_00666990` (a preset room's six navigation points), `FUN_0066baa0`
  (the waypoint room, `FUN_0066ad80`), `FUN_0066c7f0`, `FUN_0066d290`,
  `FUN_0066d750`, `FUN_0066d7f0` (the table at 0x6eef20 the DS1 loader maps
  through), `FUN_00670630`, `FUN_00679190`, `FUN_00679a60` (the toward
  pather's straight line, which makes the target the current tile when the
  path's velocity +0x7c is 0), `FUN_0067cbf0`, `FUN_0067ccc0`, and the
  bounded search `FUN_0067ad00` -> `FUN_0067aaa0` -> `FUN_0067a740` /
  `FUN_0067a9f0` -> `FUN_0067a690` -> `FUN_0067a630`, `FUN_00678d10`.
- `FUN_00642740` always returns 0 (see `FUN_0061ab30` above);
  `FUN_006760f0` has no caller in game-calls.tsv.

## Knockback (path type 8) against d2d

The path table at 0x6eb6d8 (read by FUN_00649970) gives path type 8
FUN_0067a000. A monster's knockback (LAB_005a77d0) sets path type 8
(FUN_00648cf0), its length byte +0x90 to 5, or 10 for class 0x4e
(FUN_00648e40), builds the path, and sets mode 0xd (FUN_00553570) whether
the path moved or not. The end point is `dist / 2 + 1` subtiles along the
larger axis of the attacker-to-target vector, then cut by FUN_00679720 at
the last free subtile. d2d's `Fight::knock_back` pushed 1 tile (2 for 0x4e)
along the Euclidean direction and skipped the knockback when that spot was
blocked. It now uses `rules::knockback_point` and `rules::straight_line`.
`tools/emu/knockback_point.py` checks the end point against game.exe
(`tests/test_knockback_point.cpp`). The cut asks the level's collision
only; game.exe's FUN_0064d910 also counts the units standing there.
Path types 0 and 16 (FUN_0067ad00, with FUN_0067aaa0, FUN_0067a740,
FUN_0067a690, FUN_0067a9f0 and FUN_0067a4a0) have no d2d counterpart: d2d's
charge always takes the toward pather ("What walks with it" above), so one
right after a get-hit goes where game.exe's may stand.

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_0053afb0` | builds an act's map the first time a player needs it, from the game's seed and the act's town | keeps its levels, rooms, grids and DS1s in vectors for the game's life: nothing to allocate, free or rebuild |
| `FUN_0061b530`, `FUN_0061b640`, `FUN_0061b690` | a room's four load stages counted by who needs it (client near, in sight; table 0x744384 up, 0x744394 down); d2d lays a level's rooms once and keeps them. What the server's rooms do as they come up is ported apart (rooms_up) | keeps its levels, rooms, grids and DS1s in vectors for the game's life: nothing to allocate, free or rebuild |
| `FUN_0061b7b0` | one field of an act or room record read (null asserts): act +0x5c, +0x0c, +0x10, +0x08, room +0x18, tile grid sizes; d2d reads the Level / room struct member | keeps its levels, rooms, grids and DS1s in vectors for the game's life: nothing to allocate, free or rebuild |
| `FUN_00641930` | a room's tile rect against a square round a point; its callers (00641a74, 00641cb0) walk rooms for the client's view | draws through its own renderer (docs/design/rendering.md) |
| `FUN_0064bf60` | asserts only: the unit stands in the room it is filed in, and is (or isn't) in its list | keeps no per-room unit list: a unit's room is worked out from its spot (room_of) |
