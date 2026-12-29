# Walls and roofs as the player moves

## Walls in front fade (FUN_004dd060, FUN_004dd180)

Each frame the client sorts a room's tiles into lists (`FUN_004dd7c0`):
- group bits 14..16 of the tile's flags 0 (floors): plain;
- orientation 15 (roofs): the roof list (`FUN_004dd460`, `roof_list_add`), by
  group (inserted before the first strictly larger group among the nodes
  compared; a single-entry list is appended to without comparing, so order can
  be non-ascending) — verified against a model (2026-12-16), Run:
  `cd tools/emu && .venv/bin/python roof_list_add.py --exe /path/to/game.exe --mutation-check`;
- orientations 16..19 (lower walls): their own list (`FUN_004dd350`,
  `lower_wall_list_add`), by group — verified against a model (2026-12-27),
  Run: `cd tools/emu && .venv/bin/python lower_wall_list_add.py --exe
  /path/to/game.exe --mutation-check`;
- every other wall: `FUN_004dd180`, which fades it.

Every wall has a non-zero group: the DRLG sets (tile word >> 18 & 3) + 1
(`FUN_0066dc50`). `FUN_004dd060` has two modes, picked by `DAT_0072a968`.
In 1.14d it is a static 1 that nothing writes (read live under Wine:
1), so the room mode is the only one that runs:

- **Room mode (1.14d's):** a wall's tile +0x10 is its area record
  (`FUN_0066c9c0`: the record at the wall's cell in the room's grid,
  room +0x64 +0x1c; 0 in a room without one). A wall is in front when
  that record is set, its id (+0x28) isn't the player's (`DAT_007c8a0c`:
  `FUN_0061b130` → `FUN_0066ce30`, the record at the player's cell),
  and the player's cell is before the record's top-left in x or in y
  (`DAT_007c8a08 < rec[0]` or `DAT_007c8a10 < rec[1]`). Only a preset
  with LvlPrest Logicals has records (`FUN_00666ac0` → `FUN_0066d110`,
  the areas by walls; drlg.md); every other room is one area
  (`FUN_0066ccb0`) and its walls never fade. Seed 574303463: towns 1,
  40, 75, 109 have none; the Barracks (28) all 48 rooms, the Kurast
  Bazaar (80) 48 of 80, the Pandemonium Fortress (103) 12 of 12, a
  Blood Moor or Cold Plains house a room or two.
- **Cell mode (dead in 1.14d):** a wall 1..3 cells past the player's
  cell (`DAT_007c8a08` / `DAT_007c8a10`, the player's subtile / 5) in x
  for orientations 1 4 5 7 8 10 12, in y for 2 3 6 7 9 11 12.

A wall in front fades from alpha 0xff to 0x80 at 0x7f per 500 ms, one
that no longer is fades back. The turn to 0x80 sets tile +0x24 bits 0 and 1
(target +0x2a 0x80), the turn back clears bit 0 and sets bit 1 (target
0xff), so bit 0 (the lights' in-front spots, lighting.md) follows the
target, not the alpha: a wall fading back is lit as any other (d2d:
`wall_in_front`). The tile's alpha byte (+0x28) is drawn
through `FUN_004f6950` when it isn't 0xff. Tiles with flag 4 never fade
(`FUN_004dd180` skips `FUN_004dd060` when tile +0x14 & 4). The DRLG sets
flag 4 as it makes the tile (`FUN_0066dc50`): the DS1 word's bit 3
(0x8), its bit 26 (0x4000000, which sets 0x20c), or the DT1 tile's
material flags (+6, `FUN_00604bc0`) bit 0.

The draw (`FUN_004df1c0`) steps the alpha as (to − from) × (t − end + 500)
/ 500 + from, flags an alpha of 0 0x400 (not drawn), and hands an alpha of
0xff to driver +0x9c, any other to +0xa0 with it. That driver's block
callback (`FUN_004f84f0`, table 0x72da60 +0x18) lights each pixel and blends
it as T[screen][lit] through the PL2 alpha table the alpha picks: 0xc0 up
table 0 (three quarters of the tile), 0x80 up table 1 (half), 0x40 up table
2 (a quarter), nothing under 0x40. So a fading wall shows three quarters,
then half: two steps, not a smooth blend. The area tested is that of the
room whose wall list holds the tile (`FUN_004dd180`'s room argument to
`FUN_004dd060`).

d2d: `wall_alpha` in `render_world`, over `Level::room_areas`
(drlg `logic_areas`), the room from `Level::room_tiles`; the blend in
`tile_blit.cpp` (`test_tile_blit`). The cells tested are the players'
(`is_player_unit`, `test_player_units`): `FUN_004ddb70` sets
`DAT_007c8a08` / `DAT_007c8a10` from the client's own player
(`FUN_00463dd0`, its subtile / 5). A monster with MonStats2
OverlayHeight 2 has a player's `overlay_class`; counted as one, a
Blood Clan past a Tower Cellar room's top-left faded the room's back
walls, lit from the in-front spots on their dark side.

## Roofs

The roof draw (`FUN_004dea70`, after the walls and units) skips tiles
flagged 0x400 (alpha 0) or 8 (hidden in the DS1: tile word bit 31). Roofs
never fade for walls in front (`FUN_004dd7c0` lists orientation 15 apart,
`FUN_004dd460`),
but a preset's pop zones take them away while the player stands under
them (next section).

## Roofs pop (FUN_00667970, FUN_006671e0, FUN_00667060)

LvlPrest **Pops** (record +0x38) and **PopPad** (+0x3c). For a preset with
Pops, `FUN_00667970` (DRLG\Preset.cpp) scans every wall layer of its DS1,
rows then columns, short of the last row and column. A wall of orientation
10 or 11 with style 8..29 is a zone marker; the level never draws it (its
word has bit 31). The first marker of a style starts a zone: preset +0x44
the style, +0x48 the word's bits 8..15 (the DT1 roof style it hides), its
+0x50 entry (0x10 each) +0 / +4 the first corner. Each later marker of
that style sets the entry's +8 / +0xc, the second corner, so the last one
wins; a style seen once keeps (0, 0). `FUN_00666e00` makes each pair a
rect from the preset's origin (+0x10 / +0x14): the lesser x and y, the
width and height between them inclusive, and the id style / 4 − 1. The
arrays are sized by Pops, which nothing checks against the DS1 (styles <
8 are the warp slots, 30..33 the start and portal tiles: drlg.md).

`FUN_006671e0` runs as the controlled player (`DAT_007a6a70`) moves:
`FUN_004654c0` and `FUN_00460de0` call `FUN_0061acd0` (room1, x, y,
whether its room changed), which passes room1 +0x10 (the room) in ECX, x
in EDX, then y and that flag. In a preset room (+0x48 2), the player's
zone is the first of the preset's (room +0x20 → +8; +0x40 the count, +0x4c
the timers) whose rect in subtiles, {x × 5, y × 5, width × 5 + PopPad,
height × 5 + PopPad}, holds the player (`FUN_0066b980`: right and bottom
edges out); id 0 when none. Then, over the room's near list (+0x2c, +8),
each preset room with its tiles up (+0x30), each zone of its preset:
- a zone not the player's (another preset, or another id) whose timer is
  set: `FUN_00667060` (style, 1), show, in that room, with now + 500;
- a zone of the player's preset and id: `FUN_00667060` (style, 0), hide,
  if its timer is 0 (now + 500), or again when the room changed (its
  timer).
If any of those ran, every near preset room's zones then take their
timers: the player's now + 500, the rest 0. So two zones of one preset
and id hide their roofs together, and a zone shows its roofs again only
once the player has left every zone of its preset and id.

`FUN_00667060` (the room in EBX, the zone's rect in ECX, the time in EDI)
walks the room's wall array (room +0x54: +0x14, +0x18 of them; roofs and
lower walls with the walls, not the shadows) and takes the tiles inside
the zone's rect grown a tile each way ({x − 1, y − 1, width + 2, height +
2}), each at its cell in the room plus the room's (+0x34 / +0x38):
- a tile with flag 0x200 (the DS1 word's bit 26: `FUN_0066db20` sets
  0x20c, so it starts hidden): hide (1) sets +0x24 bit 2 and its timer
  +0x2c, and the walls' draws (`FUN_004df1c0`, the lower walls'
  `FUN_004dedf0`; not the roofs') flag it 8 once the clock passes it;
  show (0) clears bit 2 and flag 8. So it shows only while the player is
  in the zone, and goes 500 ms after the player leaves;
- any other tile without 0x100 (the word's bit 28, which sets 0x102) whose
  DT1 style (`FUN_00604b90`, DT1 +0x18) is the zone's roof style: +0x24
  bit 1 and an alpha from 0xff to 0 (hide) or 0 to 0xff (show), its end
  time EDI less what the alpha has gone already (× 500 / 0xff).

The draws step that alpha only on a 3D driver: on one below 4
(`DAT_00712ccc`, `FUN_00477730`), the software path d2d draws, the roofs'
(`FUN_004dea70`) and walls' (`FUN_004df1c0`) draws set the alpha to its
end at once, and alpha 0 flags the tile 0x400, not drawn. So the roof
pops out, and back, with no fade. The lower walls' draw never steps the
alpha, so a lower wall never pops by its roof style; one with flag 0x200
still shows and hides as above.

Lut Gholein (Act 2 - Town, Pops 3, PopPad 0), LutN.ds1 and LutW.ds1 alike,
wall layer 1:
- the palace, markers 10 / 13 / 13 at (10, 27) and (13, 31): id 2, hides
  roof style 13 (the dome, on wall layer 3);
- its stairs, 10 / 12 / 13 at (17, 33) and (15, 35): id 2 too, also
  hiding style 13, so the dome stays gone from the stairs to the throne;
- the tavern, 10 / 8 / 8 at (24, 3) and (30, 9): id 1, roof style 8.
The palace's inner walls (style 11 at (10..13, 28..31), wall layer 0) have
bit 26: they show only from inside. Checked live (2026-12-05, a read-only
probe of game.exe's tile lists): standing on the stairs, every
dome tile in view (32) was still in the roof list with flags 0x10401,
target alpha 0 and its timer set; walking out, they came back.

Other LvlPrest rows with Pops: Act 1 - Cottages 1..3, Tower 1, Jail Theme
SE; Act 3 - Town, the Slums, Burbs and Metro rows, Burbs Temple, Burbs
Waypoint, MetroTemple, Bridge, Travincal NW..SE; Act 4 - Fortress, Bridge
1, Diablo Entry; Act 5 - Town, Barricade Building, Temple Entrance. Most
have PopPad −4 (Act 4 - Fortress −5; Tower 1, Jail Theme SE, Act 3 - Town
and Act 4 - Bridge 1 0).

d2d: `drlg::pop_zones` (as `set_level_tiles` builds `Level::pop_presets`),
`game::RoofPops` (`moved` as the player's subtile or room changes,
`hidden` in the wall and roof draws), `Level::Pick::pops` for the two
bits; tests/test_roof_pops.cpp, tools/emu roof_pops.py. The wall-in-front
fade (above) still steps its alpha over 500 ms in d2d, where the software
path's draws would snap it too: not changed here.

On screen, walls (upper and lower) stand 16 px higher than a floor's
frame would put them: measured live against game.exe in Lut Gholein
(floors, raised roofs, units and walls each on game.exe's pixels), not
traced to the entry y (`FUN_0066dc50`).

Upper and lower walls share one origin. `FUN_0066dc50` gives every wall
tile one x, y (the cell's point at (x, y + 1), y + 0x28), and the lower
walls' draw (`FUN_004dedf0`) passes it to the same `FUN_004f6920` as the
upper walls' (`FUN_004df1c0`), which adds each block's signed y (dt1.md).
A lower wall's blocks start above that origin (Sanctuary.dt1's at y −64),
so its packed buffer goes up by its y_shift as an upper wall's does. In
all 4,454 upper walls of the DT1s LvlTypes.txt names, y_shift = |height| −
32, so d2d's one rule (`wall_screen_y`) keeps them where they were
measured; the lower walls moved 32 px up, closing the gap under the
Arcane Sanctuary's walkways (2026-11-19; tests/test_wall_origin.cpp).

d2d cuts a see-through circle in roofs round the player by default
(deviations.md improvement 4; `--toggle trans_roof=off` for game.exe's).

## Hidden tiles

A floor or wall word with bit 31 (the DS1's hidden bit; FillBlanks
fillers and style-30 sequence 0/1 floors get it too, FUN_0066e9b0) still
becomes a tile of the room, flagged 8 (FUN_0066dc50 walls, FUN_0066dde0
floors; shadows don't take it, FUN_0066df40). Collision stamps every tile
of the room whatever its flags (FUN_0064c790), so a hidden tile blocks;
the client's tile and wall draws skip `flags & 0x408` (FUN_004de410,
FUN_004dea70), so it isn't drawn. The camp's river edge is such walls.
d2d: `Level::Pick::hidden`, and the DS1 path stamps hidden cells.
