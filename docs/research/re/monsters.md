# Monsters — spawning (1.14d game.exe)

Our port: `components/game/objgroups.cpp` (room population), `components/rules/monsters/monsters.hpp`
(`monster_region`, `monster_stats`), loaded by `load_monsters` (components/game/gamedata/gamedata_load.cpp), tested by
`tests/monsters/`. How they notice the player and when they think:
monster-ai.md.

## Tables

- MonStats rows are 0x1a8 bytes (`[0x744304]+0xa78`, count `+0xa80`). Offsets
  used here: `+0x02` BaseId, `+0x0c..0x0f` flag bytes, `+0x20` spawn,
  `+0x26/+0x28` minion1/2, `+0x2c/+0x2d` PartyMin/Max, `+0x2e` Rarity,
  `+0x2f/+0x30` MinGrp/MaxGrp, `+0x31` sparsePopulate.
- MonStats and MonStats2 are **not** row-aligned (734 vs 609 rows in 1.14d):
  MonStats `MonStatsEx` names the MonStats2 row.
- 1.14d stats are percentages of MonLvl.txt: HP = MonLvl HP × minHP..maxHP / 100
  (zombie1 level 1: 7 × 101..181 % = 7..12). We read the LoD `L-*` columns.
- **Stat init** (`FUN_00573cb0`, Monster.cpp): level = MonStats Level
  (`+0xaa` + difficulty; Nightmare / Hell in an expansion game take the
  area's level, `FUN_0061dca0`, unless noRatio or flag `+0xc & 0x40`);
  resistances from `+0x144..`; then `FUN_006538a0`(row, L- columns,
  difficulty, level, mask, out): the MonLvl row (`[0x744304]+0xb70`, 0x78
  bytes: AC, TH, HP, DM, XP groups of 6 ints, classic then L-, by
  difficulty; level at most the last row) × the MonStats % / 100
  (`FUN_00483360`), or the MonStats value as written for a noRatio row
  (`+0xc & 4`, `DAT_006ce270`). Life = min + rand(max − min + 1) on the
  unit seed (+0x20), + the /players bonus % (`FUN_00573930` →
  `FUN_005738f0`: 0, 0, 50, 100 .. per player count; experience
  `FUN_00573910` the same), at most 0x7fffff, stats 6 / 7 in 256ths;
  defense stat 31, experience stat 13. Per mode (`FUN_005a4f50`) A1 / A2
  / S1 damage and to-hit, and El1..3 MinD / MaxD as DM % the same way
  (length as written). The overlay asks for mask `0x40 + slot`
  (0x5a51d7, 0x5a525c), so every slot gets El1's numbers (0x653bbc)
  with its own mode, type and chance, and a chance of 0 skips the slot
  (0x5a521d; `tools/emu/el_rows.py`, `test_monster_el_numbers`).
  Checked: `tools/emu/monstats.py` (every row × difficulty, 2202/2202).
- **MonProp** (the end of `FUN_00573cb0`): `FUN_00573470` finds the row
  by MonStats `+0x1a` (MonProp; the table at `[0x744304]+0xc30`, count
  `+0xc34`, 0x138 bytes a row, loaded as `monprop` by `FUN_00658720` into
  `0x96c860`). The row is +0 Id, then per difficulty (`+4 + 0x60 ×
  difficulty`, the column `FUN_00573cb0` uses for the level) six
  {prop, par, min, max} ints, then the chances, a byte each at `+0x124 +
  6 × difficulty + slot`. The slots run in order up to the first prop
  below 0. A slot with chance 0 always applies; any other steps the unit
  seed (+0x20, × 0x6ac690c5 + carry) and applies when the seed % 100 is
  below the chance. Applying is the item-property path,
  `FUN_0065fd70(0, 0, unit, 0, 0, 0, slot, 0, 0x40, 0)`. In the stock
  rows every chance is 0. Read from game.exe's own tables in the
  emulator: Mephisto (MonStats 242, 704) props 86 cast2 and 56 swing2,
  15 / 30; Blunderbore (186..189, 618, 619) 108 crush, 15 / 25; the
  Council (345..347) 244 extra-fire, 40 / 100; baalhighpriest (557) 60 /
  120; Blood Raven (267) 60 knock in Hell only; quillrat6..8 (605..607)
  54 thorns 15..20 / 30..40; baboon6 (295) 262 fade 1 / 2 / 2; druidhawk
  (419) 91 stupidity −1. No MonStats row names row 1 (irongolem, fade 16),
  and nothing else reads the table, so the Iron Golem's row never applies
  in 1.14d.
  - What they do (`rules::monster_props`, `game::anim_rate_pct`,
    `game::monprop_hit`): swing2 / cast2 are IAS 93 / FCR 105 on its A1 /
    A2 and SC rates (`FUN_00623f50` → `FUN_00621740`, 120 × v / (120 +
    v)). Thorns (78, damagedinmelee func 6, `FUN_005bf670`) puts its flat
    value on a melee striker (unit +0xc4 bit 2) as physical damage through
    `FUN_0057c6c0` → `FUN_0057c1e0`, so flat DR applies before % DR in 256ths
    (`tools/emu/death_blast_thorns.py`): the
    player's swings, the merc's (`Fight::merc_strike`), and pets (`Fight::pet_strike`,
    including active `kDamageResist` buffs/curses), only off a blow
    that landed (`Fight::land`: none on a block, a miss, or a converted
    monster, which takes no blow, `FUN_00554200`). Knockback (81,
    func 7, `FUN_005bf960`) is a seed draw's low 7 bits under a bound,
    result flag 8: 0x40 against a player or a plain monster, 0x20 for a
    MonStats2 `large` one, 0x80 (always) a `small` one (byte +5 & 8 / & 4,
    masks [0x6ce274] / [0x6ce270]; the column list at 0x6580a5 puts large
    at flags bit 11, small at 10). Crushing blow (136, func 16,
    `FUN_005bffc0`) is a seed draw % 100 under the value: the life the
    target has BEFORE the hit (stat 6 in 256ths: the handler runs at the
    strike event 5 or 6, which `FUN_0057c6c0` raises before
    `LAB_0057c852` takes the record's damage; `tools/emu/crush.py order`)
    / a divisor; the leech of the same blow is cut to the life it leaves
    (`0x57c7f8`, `crush.py pair`). The divisor: 10 for a player or a
    hireling (`FUN_0063ee90`: classes 0x10f, 0x152, 0x167, 0x230, 0x231);
    for another monster (a pet, or one made a foe by Confuse or Attract) 4,
    8 for a MonStats boss (+0xc & 0x40, `FUN_0063e9f0`) or a superunique (data
    +0x16 & 2, `FUN_005a0180`; a plain unique has 1 | 8 and a champion
    1 | 4 | 8, so they take 4), plus its monster_playercount share (stat
    0x64, at least 1, through `FUN_005738f0`: the table at 0x6e1590, 0, 0,
    50, 100 … %, then (n − 2) × 50); doubled for the missile event (6).
    The share it takes off is the raw damageresist (stat 0x24), 100 at
    most and none at 0 or less (`FUN_00483360`, × dr / 100), not a hit's
    50 % cap. Life is set to the rest (0 at most: result flag 2), state
    0x93 on when it took any. d2d: `Foe::knock_under` / `crush_divisor`
    (`game::monster_foe_props`), `game::crushing_blow`; a monster foe
    takes its crushes and knockback (`Fight::knock_back`) after the hits, so
    its crush still reads the life the hits left (a player's crush,
    `rules::player_blow`, reads the life before).
    Stupidity (`FUN_005bfaa0`) acts on monster targets only: the one
    holder, druidhawk (the Raven), puts Dim Vision on a monster its claws
    land on (skills.md, item event 9; `Fight::pet_strike`). Fade is
    drawn by the client; fire mastery reaches only missiles the monster
    owns, and the Council's and baalhighpriest's fire comes from their
    Hydra's heads, so neither of those two acts.

## Monster region — FUN_005479c0 / FUN_005475e0

One region per level (0x2e4 bytes, `MonsterRegion.cpp:0x87`): density
(`+0x2b8`, Levels MonDen for the difficulty), MonUMin/Max (`+700/+0x2bd`),
MonWndr (`+0x2be`), monster level (`+0x2dc`, MonLvl or MonLvlEx).
FUN_005475e0 draws `min(NumMon, 13, list size)` types without replacement
from mon1.. (normal) or nmon1.. (NM/hell), keeping each whose MonStats
flag bit 0 (`+0xc`, the isSpawn column) is set as `{row, rarity}`
(0x34-byte entries from `+0x14`, count `+0x12`, rarity sum `+0x11`). With
Levels rangedspawn (level def `+0x31`; Act 5 only) the first draw is
redrawn up to 20 times until it's a rangedtype (flag `+0xf` & 0x10).

Every level's region is made at game start, levels 1 up in Levels order,
on one seed: `{one step of the game seed, 666}` (FUN_00547d20 →
FUN_005479c0). With a fixed seed (-seed) the game seed is `{map seed, 666}`
(FUN_0052c280; otherwise QueryPerformanceCounter, and the map seed is
drawn from it), and nothing in game creation draws from it before.

After the draws, each type rolls up to 3 component sets on the same seed
(FUN_005bdb20, `+3` count, 16 bytes each from `+4`): a set is a pick per
layer among MonStats2's HDv..S8v (their list lengths are MonStats2
`+0x15`). The first rolls every layer with 2+ choices; the next ones copy
it and reroll layers a and b — `i = rand(n)` over the n varied layers,
a = L[i], L[i] = L[n-1], b = L[rand(n-1)] (a = b when n = 1) — up to 3
tries not to repeat a set. The cap is `1 << MonStats2 +0x25`: 1 set when no
layer varies, 2 when the only one has 2 choices, else 3 (true of all 609
rows).

Checked: `tools/emu/regions.py <seed> <difficulty>` runs FUN_005479c0; d2d
matches it on all 125 levels, 5 seeds, 3 difficulties (test_game keeps
seed 0x1234). A level-list name is the row at its place among MonStats'
distinct Ids (bugs.md #13).

## When a room populates

- **Game creation** (FUN_00530930) steps the game seed four times after
  seeding it (FUN_0052c280): the regions (FUN_00547d20), the object seed
  (FUN_00546c60), sunitproxy (FUN_00536070), quests (FUN_00545d80). Nothing
  else steps it inline; after that only room population (FUN_0054ec90)
  rolls it.
- **A room comes into play** when the player's room changes
  (FUN_0061a110 → FUN_0061b6f0 → FUN_0061b490 / FUN_0061b390): the new
  room's near list (room2 +8, count +0x2c) is walked three deep, depth
  first, each room's counters at +0xc (a u16 per depth) bumped and its
  status (+0x44) moved by the callbacks at 0x744384. Depth 1 (the near
  list itself) runs FUN_0061b2d0: no room1 yet (+0x30) → FUN_0061b190
  builds its tiles (FUN_0066ee40 / FUN_0066ee70) and its room1
  (FUN_006422a0 → FUN_00619890), put at the **head** of the act's room
  list (act +0x10, next +0x7c) and the act marked (+0x54). Depth 3 loads
  the DT1 list and preset units (FUN_0061b320); depth 2 only sets the
  status (FUN_0061bb10). The walk, freeing and return: drlg.md "A room's
  life on the server".
- **The near list** (FUN_0066c370): the level's rooms under 6 tiles apart
  on both axes, in the level's list order, itself included, bubble-sorted
  (FUN_0066bbc0); then, for a room flagged for a level next door (+0x28
  bits 0x10..0x800, one per Levels.txt Vis slot), that level's close,
  flagged rooms (FUN_0066be80), or with a warp between them the other
  side's first flagged room (FUN_0066be10); each appended and the list
  sorted again (FUN_0066bda0). So the camp's edge rooms bring up the
  Blood Moor's, and the Den's mouth room brings up the Den's first room.
  The slot's level is the level record's Vis n (Levels.txt's plus the
  act's links, added both ways: FUN_00642920); in it FUN_0066c220 takes the
  slots j whose Vis names this level, for a warp the k-th of them (k this
  slot's rank among this level's slots to it) first. So a close level that
  neither Vis names (the Black Marsh's east edge by the Monastery Gate)
  brings nothing up. Oracle: `tools/emu/near_rooms.py` (FUN_0061b730 on each
  room, room2 +8 / +0x2c) against `test_room_near --near`: seeds 0x1234 and
  0xbeef, 56 levels of all five acts, 3877 rooms, all lists equal (2026-11-22).
- **Populating** (FUN_0052d160, each game tick while an act is marked):
  the act's room list from the head (newest first), every room1 without
  flag 1 (+0x34): its presets (FUN_005559a0), FUN_00542b40, FUN_00552610,
  then FUN_0054ec90, and the flag set. A player arriving through a warp
  (FUN_0056cf40) has the landing room made and populated at once
  (FUN_0052d0f0) before the rest.
- **The room seed** population rolls is the room1's (+0x6c, `{s, 666}`):
  FUN_006422a0 steps the room2's seed (+0x14/+0x18) once after its tiles
  were picked and takes the low word. Proven: `diff_drlg.py <range> 2|8
  seeds` (300 seeds each, the Blood Moor and the Den, rooms brought up in
  list order).

- **Every unit made steps the game seed.** FUN_00555230 (the server's
  unit maker, every type but players) calls FUN_00552df0(unit, game
  +0xd0): one step, the low word is the unit's init seed (+0x28) and its
  seed (+0x20) is `{low, 666}`. So a room's preset monsters, objects and
  warp tiles, and each monster population places, take a step between
  the density rolls; so do items, missiles, the merc and the camp's NPCs
  wherever they're made, which puts the stream's absolute state out of
  reach without modelling every unit (d2d steps only for what rooms make).
- **Its look** (FUN_00574250 → FUN_00573cb0 → FUN_005739d0, ECX the
  type's region entry from FUN_00547bc0, EDX the unit) is the first roll
  of the unit seed: `rand(entry +3)`, and that set's 16 bytes go to
  monster data +4. A type the region lacks rolls each of the 16 layers
  with at least one choice (MonStats2 +0x15.., FUN_006647c0), a
  one-choice layer included. Checked in the emulator: 2000 seeds.
  FUN_00573cb0 then rolls the monster's life on the same seed.
- **The stat init's draws, in order** (FUN_00573cb0 on the unit seed,
  after FUN_00547bc0's join, whose new entry rolls its sets on that seed
  first): the look; rows 0x137 / 0x138 (doomknight2, doomknight3) a
  rand(4) written over the look's S3 byte (data +0xe), 0x138's S4 (+0xf)
  too (0x573d68..0x573d9b), so their missile's element is the part they
  wear; the life, `min + rand(max - min + 1)` (0x573f8f: a range of one
  still steps); the MonProp row's chance and range draws (0x5741e0); the
  MonEquip walk FUN_005d6b60, one pick a row (its items take game seed
  steps, not this one). A monster's first think draws on what that left.
  `tools/emu/unit_seed_init.py` runs FUN_00573cb0 with all of these for
  real on every MonStats row x difficulty and random ones (3250 cases;
  FUN_00536b20 / FUN_0063abd0 give the inventory the walk needs) and
  `test_unit_seed_init` checks d2d's `make_monster` against its answers:
  the seed left, the life and the look. d2d: every made monster takes its
  seed off the game seed (`Spawning::game`) and its look off its level's
  region (`rules::region_sets`), room spawns, a think's laid and summoned
  monsters and the quests' alike.
- **The facing it's made with** is 0, no draw: FUN_00649d00 allocates
  the path zeroed (+0x64 / +0x65), and FUN_005735a0's first mode request
  (FUN_005a7e60) clears its direction byte (+0x14), which the mode's
  start takes as the facing. Nothing else in the spawn (FUN_00574250,
  FUN_00547d90, FUN_00552d60, FUN_005543b0, FUN_005b21b0, FUN_005b1cf0,
  FUN_005b2830) turns it. A morph (FUN_00574370) keeps the unit's path,
  so its facing. `tools/emu/spawn_facing.py` reads every monster the
  room population makes (seeds 1..6; levels 2, 3, 8, 17, 41, 79, 107):
  all 0 / 0. d2d: `make_monster`, `morph_monster`, `test_spawn_facing`.

d2d: `Spawning` (components/game/gamedata/gamedata.hpp, `start_spawning`,
`player_moved`), run by `Fight::rooms_up` every tick and on arrival. The
camp's rooms are 8×8 splits row by row, the level's list newest first
(town-start.md "The camp populating"), and closeness stands in for the
border flags.

### MonStats2 `+0x15` accessor — FUN_006647c0 (`monster_layer_choice_count`)

Verified from the disassembly of `0x6647c0..0x6647f8`: two stack words, `RET 8`
— a type entry whose first dword must be 1 (the callers pass their region
entry; both check that tag themselves before the loop), then a layer index.
An index at or past 16 skips the body, and a bad entry or tag gives 0; below
the bound the class goes to `FUN_00451fe0` (collision.md's MonStats2 row
lookup) and the byte at that row's `+0x15 + idx` returns — one of MonStats2's
HDv..S8v list lengths named above; a missing row gives 0. Callers: the look
roll `FUN_005739d0` (above) and the S→C monster-info builder `FUN_0053e2e0`
(net-packets.md), each looping over the sixteen layers.

`tools/emu/monster_layer_choice_count.py` hooks the lookup with a scripted row
pointer, fills a STUB-region block whose bytes the function reads for real, and
compares the call log plus EAX against a model that indexes the same bytes by
offset; five planted defects (a dropped tag check, a dropped index bound, the
wrong class field, a one-byte-off base, a found row yielding 0) diverge on one
fixed case each.

Run: `cd tools/emu && .venv/bin/python monster_layer_choice_count.py --exe ../../../deps/bin/game.exe --mutation-check`

## Room population — FUN_0054ec90

Per area of the room's list (FUN_0061ad50: id +0x28 set, +0x20 clear, rect
not empty), `(h·5/3)·(w·5/3)` rolls of the **game** seed: `seed % 100000 <=
density` (density capped at 10000) spawns. A LvlPrest row with Logicals gets
its areas by walls (FUN_0066d110: flood FUN_0066c580 / FUN_0066c3d0, split
FUN_0066ca50, newest first); any other room one whole-room area
(FUN_0066ccb0, w × h tiles). Spots are drawn in the area (FUN_0054dac0) and
must carry its id (FUN_0061b130). Diffed bit-exact on every Logicals room of
act 1 (against the emulator's FUN_0061ad50 lists, seeds 1-3).
Each object an object group makes before (FUN_00552560) steps the game seed
once (FUN_00555230 → FUN_00552df0): the loop's start moves with them.

1. FUN_005bde80: `room_seed(total rarity) + 1`, walk the entries subtracting
   rarity until < 1. (MonStats `spawn` may replace the pick 80 % of the
   time for flagged monsters; no act 1 wilderness monster has one.)
2. FUN_005be020 (room seed): unique/champion if under MonUMin (chance rising
   with rooms done) or under MonUMax (6 %); else a group. Its 1/2 results
   both become "group". MonUMin/Max come from Levels +0x28 / +0x2b + difficulty
   (FUN_005479c0); normal Cold Plains has 1 / 1.
3. Group size MinGrp..MaxGrp, but 1..1 for BaseId 19 (fallen1) and 91
   (scarab1) — FUN_0054ec40. sparsePopulate: `game_seed % 100 > sparse` skips.
4. FUN_0054df80 → FUN_0054dc40: up to 20 random spots in the room rect
   shrunk one subtile at the top left (room seed), skipping any within
   WarpDist² (Levels.txt, 2025) of the level's entrances (FUN_0054db50),
   testing placement (FUN_005b2a00 with flag 1 = test only). The entrances
   (LAB_00642480): rooms with flags & 0x30000 or a warp slot that placed a
   warp, then the level's type 0xb tile: the waypoint's, or a Levels
   Position level's own tile (the Canyon of the Magi, WarpDist 3800; not
   its waypoint's too). d2d stands the waypoint's room in for the 0x30000
   rooms; every acts 1–3 level matches (`sweep.sh ... monsters`).
5. The leader at that spot; FUN_005b2830 adds PartyMin..PartyMax minions
   (minion1/minion2 alternating, radius 4) — how Fallen come in packs;
   then `rand(max-min+1) + min - 1` more of the type (radius 3).

FUN_005b2a00 places by rings of 3 subtiles out to 3 × radius (radius −1:
the point only), each walked from a random point round the square (room
seed: parity bit picks the axis, `rand(c)` the offset, two sign bits), the
first spot inside the room whose collision (FUN_0064d9b0, MonStats2
spawnCol → mask 0x3c01 / 0x1c0 / 0x3f11 / 0) is clear.

## Placing a pack at a unit — FUN_005b2f70

`FUN_005b2f70(game, record, unit, class, count, radius, request)` (`ret 0x14`)
fills the 40-byte block `FUN_005b2a00` reads, calls it and hands its answer
back. The block, in the order `FUN_005b2a00` consumes it:

| block | value |
|---|---|
| +0x00 | the game |
| +0x04 | `unit_roomtype(unit)`, the room to place in |
| +0x08 | the record (a null record picks a spot inside that room) |
| +0x0c | the MonStats class |
| +0x10 | the count |
| +0x14 | 0 |
| +0x18 / +0x1c | the spot x / y |
| +0x20 | the radius |
| +0x24 | the low word of the request word |

The spot is the one a unit already stands on. A type at `[unit]` of 2, 4 or 5
reads the static path: x at `path+0xc`, y at `path+0x10`, the path pointer
taken as it comes. The other types call `path_get_x` / `path_get_y` on
`unit+0x2c`, and a null path gives 0 for both without a call.

The four callers push the same five words with the unit last and a count of 1.
`FUN_0054e1e0` (the champion company, place-unit-then-company.md) passes
radius 4 and its caller tests the answer for 0 before the champion mods
(FUN_005a48c0); `FUN_005a0c00` (a unique's minions) passes radius 3 with
the request word 0x40 (0x5a0c69..0x5a0c75), and takes `FUN_005b23c0` on the
same five words when its record is null; `FUN_0054df80` and `FUN_0054e090` pass radius 3 with a
request word of 0.

Modelled by tools/emu/place_monster_at_unit.py.

## Champions and uniques

- **The roll** (FUN_005be020, room seed) per spawn hit: while the level has
  made fewer uniques than MonUMin (region +0x2c8 vs +700), a unique when
  `rand(100) < rooms_done·100 / rooms_in_level` (+4, counted by
  FUN_0054ebc0 each room; +0xc); else while under MonUMax (+0x2bd), a unique
  when `rand(100) < 6`; else one more roll, 1 or 2, and FUN_0054ec90 turns 1
  into 2: a group. Normal Cold Plains has MonUMin / MonUMax 1 / 1; the
  Blood Moor has 4 / 5 in nightmare, 7 / 9 in hell; the Den of Evil none.
- **The unique** (FUN_0054ec90 → FUN_005a43e0(game, room, 1, 0, 0, 1)): a
  type picked again (FUN_005bde80 unique flag: nightmare / hell from the
  region's rarity list; normal from Levels.txt umon1..), placed like a
  group's leader (FUN_005a09e0 → FUN_0054dc40), counted (FUN_005a0320).
  FUN_005a0320 counts a unit as it first sets flag 8, so a superunique that
  is also an act boss (FUN_005b1cf0: the Smith, Coldworm) counts once.
- **Champion or unique** (FUN_005a0760, the monster's own seed at unit
  +0x20): `rand(100) <` MonUMod row 0's `constants` (20) → champion (flags
  |= 4) with one champion mod (FUN_005a0500: MonUMod rows with `champion`
  set, `cpick` weights for the difficulty); else `rand(1) + 1 + difficulty`
  unique mods, at most 8 in all (FUN_005a0600: rows without `champion`,
  `upick` weights, none twice). A row is allowed (FUN_005a03e0) when
  enabled, not an LoD row in a classic game, the monster isn't of an
  `exclude1/2` MonType, and fPick 2 (multishot) isn't on a monster with
  MonStats +0xc bit 1 (isMelee) or +0xe bit 1 (nomultishot: vampire1..9,
  slinger5, slinger6), `0x5a046e..0x5a04c7` (fPick 1 / 3 test
  FUN_0046c140). `tools/emu/umod_can_take.py`: every MonStats row x every
  MonUMod row, 31,562 pairs.
- **Its company**: a champion (FUN_0054e1e0) brings `rand(3) + 1` more of
  its type at radius 4, each a champion with mod 16 (FUN_005a48c0); a
  unique (FUN_005a0c00 from FUN_005a2120) brings `rand(4) + 3` of MonStats
  minion1 (else its own type) at radius 3, flagged minions (0x10).
- **What the mods do** (FUN_005a2120: fixed mods 1..4 for uniques, 0x6e2168,
  then its own, through the table at 0x73c008), with MonUMod's
  `constants` column (row: 0 champion chance, 1–3 minion +hp%, 4–6
  champion +hp%, 7–9 unique +hp%, 10 champion +tohit%, 11 champion +dmg%,
  12 minion +tohit%, 13 unique +tohit%, 14 minion +dmg% (strong), 15
  unique +dmg% (strong), 16–21 minion elemental min / max %, 22–27
  champion's, 28–33 unique's; each triple by difficulty):
  - 1 rndname: the name seed (monster data +0x14) from the monster seed;
  - 2 hpmultiply (FUN_005a0dc0 → FUN_005a0d20) adds the row's percentage
    of life to both max and current life. FUN_00573cb0 can roll zero life.
    FUN_005a0d20 uses the same integer multiply/divide as FUN_00483360 on
    life in 256ths, and the possessed or berserker modifier applies to
    the resulting value. The boss_level.py oracle compares the raw stat 7 value.
    A zero roll lives and thinks: game.exe's dead test is the mode
    (FUN_005541b0: DT or DD), and a landed hit kills it whatever its
    damage (life <= 0 after it, 0x57c8e2; a hit of no damage skips the life
    write at 0x57c857). d2d's dead test is life, so such a unit holds one
    point and `Monster::lifeless` makes any landed hit kill it (`hurt`;
    `tests/game/test_zero_life.cpp`).
  - 4 leveladd (FUN_005a0e40): level + 3, experience × 5;
  - 16 champion (FUN_005a0e80): level − 1 (net + 2), experience − 2/5 (×
    3), +dmg% (stat 0x19) and +tohit% (0x77) from rows 11 / 10 scaled by
    the difficulty's +0x34 percentage, velocity + 20 %. Willowisp's BaseId
    0x76 (FUN_00463860) halves the scaled damage bonus. The same check
    applies to berserker and Extra Strong. The to-hit bonus uses its usual scaling;
  - the champion kinds (one of 16 / 36..39 by cpick, each weight 1):
    36 ghostly (FUN_005a1080): monster data +0x16 |= 0x40 (drawn
    see-through — see `### Ghostly blend (client flag 0x40)` below),
    damageresist (stat 0x24) set to 80, FUN_005a0e80 with no speed change
    (it returns at 0x5a0ff8 for mod 36: the −33 % at 0x5a1062 is dead code),
    then cold (stats 0x36 / 0x37 += MonLvl DM, L-DM in an expansion game,
    for its level × constants rows 22 / 25 + difficulty %; 0x38 length
    += 150);
    37 fanatic (FUN_005a11f0): item_armor_percent (0x10) set to −70,
    FUN_005a0e80 with speed as `fast` (2048 / Velocity − 128, 10..100);
    38 possessed (FUN_005a1230): +0x16 |= 0x20, life +100 %
    (FUN_005a0d20, EDI = the %), FUN_005a0e80 (+20 %);
    39 berserker (FUN_005a1280): life −75 %, then damage % (0x19) and
    to-hit % (0x77) + 300 × DifficultyLevels +0x34 / 100 (the damage part
    halved when FUN_00463900 gives 0x76); no FUN_005a0e80: no level,
    experience or speed change. FUN_005a0e80's speed needs MonStats
    Velocity > 0. d2d: `boss_stats` (test_monsters).
  - 5 strong (FUN_005a17e0): rows 15 / 13 (unique) or 14 / 12 (minion);
  - 6 fast (FUN_005a1910): velocity % = 2048 / MonStats Velocity − 128,
    10..100;
  - 9 / 17 / 18 fire / lightning / cold enchanted (FUN_005a1990 & co):
    element min / max = MonLvl damage for its level × (elemental rows) %,
    cold enchanted (FUN_005a1c70) also the cold's length: the unit's level
    × 5 + 100 frames (stat 0x38; ghostly's FUN_005a1080 adds 150),
    then FUN_005a1370. Each sets its own stats on the unit (FUN_006272b0:
    0x30 / 0x31, 0x32 / 0x33, 0x36 / 0x37), so two or three stack; a swing
    sets its mode's elements on the hit's list apart (FUN_005a4f50 ->
    FUN_00627150), so the enchants come with every blow. d2d:
    `MonStats::enchants`, rolled after the swing's elements (monster_blow);
  - A unique's or superunique's minions: FUN_005a2120 runs each mod's init
    (the fixed four at 0x6e2168, then the unit's mod bytes +0x1c) with
    flag 1 on the boss, then FUN_0058f380(0, FUN_005a2100) runs it with
    flag 0 on each member of its party: the minions, made before it. The
    minion rows answer flag 0 (strong 14 / 12, the elemental 16..21, mana
    burn 0x10 / 0x13); FUN_005a1370 (resists, stone skin's defence),
    teleport (FUN_005a1600) and the aura (FUN_005a1650) return at once on
    it. The minion does get the leader's mod bytes that MonUMod's xfer (+7)
    allows (`FUN_005a0930`, from `FUN_005a0c00` as it's made), but the
    fight's events (below) ask for the unique flag, so none are its own. d2d: objgroups.cpp and the Act 4 seals hand the
    leader's mods to make_boss, which keeps `Monster::mods` empty for a
    minion; `tools/emu/umod_stats.py` (kind m) checks the stats.
  - FUN_005a1370, unless the monster already has two immunities: 8 magic
    resistant +40 cold, fire, lightning (each under 100); 9 / 18 / 17 / 23
    +75 fire / cold / lightning / poison; 25 mana burn +20 magic; 27
    spectral hit +20 cold, fire, lightning (each under 75); 28 stone skin
    damage reduction + 50 (its defence × 2 comes before the two-immunity
    check, so an immune monster doubles it too).
- **Superuniques** (FUN_005a49b0): SuperUniques Mod1..3 (mod 24 skipped),
  then `difficulty` more unique mods (FUN_005a0600, none twice), then
  FUN_005a2120 as for any unique (mod 30 aura also runs FUN_005a1650).
- **Random unique names** (client, FUN_004ac870): on `{name seed, 666}`
  (the seed mod 1 wrote from a step of the monster's seed, low 16 bits),
  a UniqueSuffix then a UniquePrefix into string 0x6b9 ("%0 %1"); then
  `rand(100) < 50` builds it again from an appellation, a suffix and a
  prefix into 0x6ba ("%0 %1 %2"): "Bane Poison the Hunter".
  The formatted client text is installed by FUN_0063e810: for a nonnull
  monster unit with MonsterData and a nonnull input string, it allocates and
  copies a NUL-terminated UTF-16 name into MonsterData +0x2c. Other unit types
  and null inputs leave that slot unchanged (`tools/emu/monster_name_slot.py`,
  including a no-op mutation control).
  The corresponding d2d name is stored directly in `Monster::npc.name` by
  `make_boss` (`components/game/ai.cpp`);
  its unique path builds the display string in `unique_name`.
- Loot: champions MonStats TreasureClass2, uniques TreasureClass3,
  superuniques their SuperUniques TC (by difficulty).
- **The label under the name** (client FUN_004adea0, from FUN_00452580,
  from FUN_00454ad0): only for uniques (flag 8, FUN_004ae360) and minions
  (0x10, FUN_004ae380). It starts with "Demon" (0x275e, MonStats flag
  byte +0xd) or "Undead" (0x275d, FUN_0063e990), if either. A minion's is
  then "Minion" (0xc95, after 0xf9b). A unique's is then each of its mods
  (up to 9, in order) with a string in the u16 table at 0x725188, by
  MonUMod id: 5 Extra Strong 0xc85, 6 Extra Fast, 7 Cursed, 8 Magic
  Resistant, 9 Fire Enchanted 0xc89, 17 Lightning Enchanted 0xc8b, 18 Cold
  Enchanted 0xc8a, 24 Thief 0xc91, 25 Mana Burn 0xc8c, 26 Teleportation
  0xc8e, 27 Spectral Hit 0xc8d, 28 Stone Skin 0xc8f, 29 Multiple Shots
  0xc90, 30 Aura Enchanted 0xc92; the rest have none. Each word comes
  after the joiner at 0x7c0c58, a space: start-up zeroes it and
  FUN_004ac870 copies L" " into it. The line stops once it passes 480 px.
  Monsters 0x2c0..0x2c5 get no mod words.
  Any other monster still gets a label (`FUN_00454ad0`, 0x454da5..0x454e8b,
  when `FUN_00452580` made none): "Demon" (`FUN_0063e940`) or "Undead"
  (`FUN_0063e990`), then 0xf9b (a space) and its MonStats DescStr (row +8,
  `FUN_00451f80`: stride 0x1a8 at `0x744304` + 0xa78) unless that is 0x1506
  ("an evil force", what "Dummy" reads); with neither lead, the DescStr
  alone. It is set with the name's colour (`[EBP-4]` to `FUN_00452520`,
  0x454e54).
  `FUN_00452580` itself (read 2026-12-25) returns 0, making none, before it
  looks at the flags when `FUN_0045ae90` (the side-panel state, `DAT_007a5210`)
  is 3 (both sides, or a store, stash, cube: menu.md) or `FUN_004b3230` is
  nonzero (it returns `DAT_007c0d29`, set while an NPC talk is open by
  `FUN_004b1640`, and writes `DAT_007c0d25`, the unit's id, out through ECX).
  A unique or minion then gets the plain label above too.
  d2d: `draw_monster_bar`, `MonType::desc_key`; the gate is
  `rules::unique_label_made` (`test_unique_label_gate`,
  `tools/emu/monster_label_gate.py`, 8 inputs); `draw.cpp` feeds it
  `view_state()` and the open NPC menu, speech or store.
- **A champion's name** (client FUN_004ac870, the handler at 0x724d78 for
  mods 1, 12, 16 and 36..39; FUN_004ad020 runs the fixed mods 1..4, then
  the monster's own, and the last write wins): "%0 %1" (0x2b40), with the
  word for its champion mod from the table at 0x6da488 and then its
  MonStats name. The words: 16 "Champion" (0xc94), 36 Ghostly, 37 Fanatic,
  38 Possessed, 39 Berserker (0x2b4c..0x2b4f). The search checks the
  first four keys; no match gives the fifth. So: "Champion Zombie",
  "Possessed Zombie". Champions get no label.
- **The warping shrine** (FUN_00583050 → FUN_005a4940): the nearest
  monster passing FUN_00582750 (a monster, not already a boss, ...)
  goes through FUN_005a0760 with champions allowed and FUN_005a2120:
  a champion or a unique, no pack.

## Boss mods in the fight

The stat mods (above) run once, at spawn. What a mod does in the fight
runs through the server's event table at 0x73c0b8: six hooks a mod
(`[mod * 6 + event]`), run by `FUN_005a4270` for each of the monster's
9 mod bytes, with the monster's flag 8 (unique) passed along. Most
handlers do nothing without it, so a unique's minions don't explode.

| Event | Run from | When |
|---|---|---|
| 0 | `FUN_005a7c20` (`FUN_005a4350`) | a mode change, before |
| 1 | `FUN_005a7c20` (`FUN_005a4360`) | a mode change, after |
| 2 | `FUN_005a4370`, the unit event 7 (0x6e2490[7]) | the event 1 handlers queue it (`FUN_005417d0(7, frame + n)`) |
| 3 | `FUN_0057c6c0` | its hit lands on a target |
| 4 | `FUN_0057cee0` | it takes damage |
| 5 | `FUN_0059fa30` (`FUN_005a43b0`) | it makes a missile |

| Mod | Hooks | What |
|---|---|---|
| 9 fire enchanted | 1 `FUN_005a25f0`, 2 `FUN_005a2620` | on death (mode 0), event 7 four frames on. Then the blast: missile 117 (monstercorpseexplode) for the look, and `FUN_0057e090` hits everyone within difficulty + 4 subtiles. v = max life × MonsterCEDamagePercent (DifficultyLevels +0x3c: 50 / 35 / 20) / 100, then ×3/4, ×2/3 or ×1/8 by difficulty. The roll runs from 60 % of v to v (the monster's seed), and the damage struct takes roll << 6 as both physical (+8) and fire (+0x10) through `FUN_0057c1e0` (flat DR before % DR, MDR before fire resist and gear absorb, signed cross-field sum; `tools/emu/death_blast_thorns.py`). d2d: `Fight::fire_blast`, `rules::blast_damage` (`test_death_blast_thorns`) |
| 17 lightning enchanted | 1 `FUN_005a37d0`, 2 / 4 `FUN_005a29a0` via `FUN_005a2ba0` | a hit into GH: event 7 two frames on; event 4 (a soft hit) out of GH: at once, in GH nothing (`FUN_005a2ba0` tests mode 3 at the hit). Either way at most once every 10 frames (monster data +0x18, flag 0x100). 8 missiles 195 (lightunique), 4 ways (0x6e2188 / 0x6e2178: N, E, S, W) × 2, at level mlvl / 2 (at least 1), steered by `FUN_005c9290` |
| 18 cold enchanted | 1 `FUN_005a3800` (needs flag 8), 2 `FUN_005a2bd0` | on death, 4 frames on: a nova (`FUN_0056d400`) of missile 194 (coldunique) at level mlvl / 2, range from missile 119's |
| 7 cursed | 3 `FUN_005a2530` | on a hit, 3 in 4 (its seed): Amplify Damage (skill 66) at level mlvl / 5 + 1, radius from the skill's calc (1..40), through `FUN_0056dbc0` |
| 27 spectral hit | 0 `FUN_005a3040`, 5 `FUN_005a30b0` | at each mode change, and on a missile: one of five elements (0x6e21b8: fire 48 / 49, lightning 50 / 51, magic 52 / 53, cold 54..56, poison 57..59), min / max = MonLvl damage (DM, L-DM in an expansion game) × MonUMod constants row 28 / 31 % (the normal rows on every difficulty); cold and poison length + 40 |
| 29 multishot | 5 `FUN_005a3610` | a missile it makes: two more, from the same skill and level, aimed a subtile to either side (flag 0x80 while they're made) |
| 23 poison hit | init `FUN_005a1e00` | poisonmindam / maxdam (stats 57 / 58) = MonLvl damage × MonUMod constants rows 0x10 / 0x13 + difficulty (0x1c / 0x1f with the unique flag) / 100, poisonlength (59) = (mlvl × 5 + 150) × 2, then `FUN_005a1370` (+75 poison resist); `FUN_0057b7d0` rolls 57..59 into every hit it lands. The Maggot Queen's (`FUN_005b1cf0`, BaseId 0x11c: mods 23, 22) |
| 20 scarab | 1 `FUN_005a2eb0`, 2 `FUN_005a2ee0` | into GH or DT: event 7 two frames on, then 8 missiles 225 (buglightning), 4 ways (0x6e21a8 / 0x6e2198) × 2 at its level (stat 12), steered by `FUN_005c9290`; no 10-frame limit |
| 10 poisondead | 1 `FUN_005a3800`, 2 `FUN_005a2c20` | on death, 4 frames on: missile 155 (corpsepoisoncloud) at its own spot, level = its level (at least 1), through `FUN_0056ecb0` |
| 24 thief | 3 `FUN_005a30e0` | on a hit, with the unique flag: rand(100) on its seed at least 30 (7 in 10); its target (`FUN_00553540`) a player; the first item in belt slots 0..15 (`FUN_0063c7f0`), if it's an item in the belt (+0x10 mode 2) and nothing is on the cursor (`FUN_0063c1e0`): a copy (`FUN_0055a2a0`) dropped at the player's feet (`FUN_00555da0`, `FUN_00558aa0`; flag 0x2000), the original taken from the belt (`FUN_00561e70`) and its column moved down (`FUN_0055edc0`). Never reached: MonUMod row 24 has enabled 0 and no cpick / upick (`FUN_005a03e0` refuses it), `FUN_005a49b0` skips it in a superunique's Mod1..3 (0x5a4b07; Lord De Seis has 5, 30, 24), and no other `FUN_005a4850` caller passes 24 (a fixed mod, a family's in `FUN_005b21b0`, a boss's in `FUN_005b1cf0`, Skills.txt sumumod, or a copy of another unit's mods). d2d: never applied (`can_take`, `superunique_mods`; `test_thief_mod`) |
| 13 rage, 11 durieldead | none | no init (0x73c008) and no hooks (0x73c0b8) |
| 33 suicideminion | 1 `FUN_005a3e70`, 2 `FUN_005a3ef0` | GH puts it straight into death; dead, 4 frames on, its A1 roll as physical plus aip1's element through `FUN_0057c1e0` (flat DR before % DR, MDR before resist and absorb, signed cross-field sum, `chill_length` independent of MDR; `tools/emu/death_blast_thorns.py`), within aip4 (monster-ai.md "Act 5's monster skills"); the look on its spot by aip1: 1 suicidefireexplode (427), 2 up suicideiceexplode (428), else suicidecorpseexplode (426) (0x5a4002..0x5a414b). Every suicideminion row has aip1 15, so every one goes off as cold. d2d: `Fight::suicide_blast`, `rules::blast_damage` (`test_suicide_blast`, `test_death_blast_thorns`) |
| 31 goboom | 1 `FUN_005a3800`, 2 `FUN_005a2840` | only the Fire Golem has it (`FUN_005b1cf0` case BaseId 0x124: `FUN_005a4850(0x1f, 0)`, no flag 8; no init in 0x73c008). On death, 4 frames on: missile 0x75 (monstercorpseexplode) on its spot (`FUN_0056ecb0`, EDX 0x75); when that's made, `FUN_0057e090` (radius 6, flags 0x583) with a 0x70-byte record of 0x6400 physical (+8) and 0x6400 fire (+0x10), 100 points each in 256ths, on every unit within 6 subtiles (dx² + dy² ≤ 36) with the line clear of 0x805 that is its enemy (`FUN_00554200`: the missile's owner, the golem, stands for its owner, the player), not the golem itself. d2d: `Fight::golem_blast` (`test_golem_blast`) |
| 32 firespike_explode | 1 `FUN_005a3800`, 2 `FUN_005a3d20` | a trap's: Wake of Fire, Inferno and Death Sentry's Skills.txt sumumod (skill record +0xe4), put on the trap by `FUN_005c4470` (0x5c4934: `FUN_005a4850(sumumod, 1)` when 0 < sumumod < 0x2b) from do 45's `FUN_005d5e10`. On death, 4 frames on: fire (+0x10) = (El1MinD + rand(El1MaxD − El1MinD) on its seed) << 8, the normal columns (MonStats +0x10e / +0x120) on every difficulty, nothing physical, no missile; `FUN_0057e090` (flags 0, so 0x583) within its level (stat 12) × aip3 (+0x62 by difficulty) subtiles. Only wakeofdestruction has El1 damage (5..10). d2d: `Fight::golem_blast` (`test_trap_blast`) |
| 21 killself | 2 `FUN_005a3aa0` | given by MonUMod 22's death hooks (`FUN_005dfbf0`, superuniques.md) with its event 7 queued: alive, in state 0x36 another 3 frames on; owned by a player (`FUN_0058f0d0` a type-0 unit) its pet is dropped (`FUN_005750e0`); else into mode 0 (death, no credit). d2d: `Fight::quest_death`, `Monster::killself_at` in `Fight::boss_events` (`test_game_missiles`) |
| 35 shatter_on_death | 1 `0x5a3a80` | every frozenhorror1 (Frozen Horror .. Frozen Abyss, BaseId 0x1f5, `FUN_005b21b0`): as it dies (mode 0), state 107 shatter (`FUN_00639db0(unit, 0x6b, 1)`), no unique flag needed. d2d: `Fight::boss_events` sets `Monster::shatter` (`test_on_death_mods`) |
| 42 lightningdeath | 1 `FUN_005a3800`, 2 `FUN_005a2910` | a Shadow Warrior's or Master's: Skills.txt sumumod 42, put on by `FUN_005d6cf0` with `FUN_005a4850(.., 1)` (the unique flag, which hook 2 needs). On death, 4 frames on: level = its owner's Shadow Warrior (0x10c, also for a Shadow Master) level (`FUN_006442a0`) / 2 + 1, 1..15, but 1 when it died above 10 % life (`FUN_00621f20`); a nova (`FUN_0056d400`) of missile 0x5a (nova) at that level, the last argument `FUN_00663270(0x5a, 0)`. d2d: `Fight::shadow_nova`, `rules::shadow_nova_level` (`test_on_death_mods`) |
| 40 worms_on_death | 1 `0x5a4200` | never reached: nothing gives a monster mod 40 (stubs.md) |
| 41 always_run_ai | init `FUN_005a1330`, 2 `0x5a4230` | never reached: nothing gives a monster mod 41 (stubs.md) |
| 14 spcdamage | 0 `FUN_005a3b50` | the trap monsters' (BaseId 0x162 trap-melee by `FUN_005b21b0`; the others of 0x146..0x171 reach it by their own rows): level (stat 12) = the area's monster level (`FUN_0061a1b0`, at least 1; 2 with no room), stat 0x13 = level + 50 (at most 90), and by class into its stat list (`FUN_00625760`, list 1): 0x146 trap-firebolt fire 0x30 / 0x31 = level / 2 .. 3 level / 2, physical 0; 0x147 / 0x148 the arrows physical 0x15 / 0x16 = min(level / 2 + 1, level) .. level; 0x149 trap-poisoncloud poison 0x39..0x3b = level, 2 level, 2 level; 0x14a / 0x171 lightning 0x32 / 0x33 = level / 2 .. 3 level / 2. Hook 0 is the event run by `FUN_005a4350` from `FUN_005a7c20` (every mode request except mode 3, after the swing's stats `FUN_005a4f50`), not at spawn: the level is set at the first such change. The hook's ECX is the game (+0x6d difficulty, +0x70 expansion), EDX the unit. 0x171 is in the switch but `FUN_005b21b0` gives the mod only to 0x146..0x14a and 0x162. `tools/emu/spcdamage.py` runs it for BaseId 0x140..0x175 x 20 areas (also no room); d2d: `rules::spcdamage`, `make_monster` sets the trap-melee's level (`test_spcdamage`, `test_spcdamage_level`); a swing's own mode request runs the hook (0x5a7d42) before the mode's start function (0x5a7d67) and so before its action frame's hit, so the first swing already rolls with stat 0x13. `make_monster` also sets the trap-melee's stat 0x13 (`Monster::spc_to_hit`, put over each swing's to-hit in `swing_stats`, after the classic cut as hook 0 follows `FUN_005a4f50`). The stat-list pairs are in `rules::spcdamage` but unused: d2d makes no monster of 0x146..0x14a (chest traps stay objects, kTrapLevel in objects.md "Trap monsters") |
| 15 partydead | 1 `FUN_005a2d10` | boneprison1..4 (0x154..0x157 by `FUN_005b21b0`; skill-made ones by `FUN_005aeda0`, `FUN_005c56c0`, `FUN_005c5bc0`): as it dies (mode 0), with an owner (`FUN_0058f0d0`, AI control +0x28's): each of the owner's minions (`FUN_0058f380`) leaves the group and, alive, dies (`FUN_005a2cc0` -> `FUN_005a7e60` mode 0, no credit); it leaves the group; then the owner, when a monster other than itself, dies. Diablo's prison (`FUN_005b3270`, 0x73d4f0): the later bones are made minions of the first (`FUN_005b31b0`, `d2d_ai_minion_attach` of its id), so one of them dying takes the prison down, the first falls alone. d2d: `Monster::party_owner`, `Fight::boss_events` (`test_bone_prison_party`); the Necromancer's bones (pets) not done |
| 34 ai_after_death | 1 `FUN_005a3840`, 2 `FUN_005a3910` | reanimatedhorde1 (BaseId 0x1b4, Act 5). Hook 1: into mode 0, and only when evil (`FUN_006259b0` is the alignment, stat 0xac: 0 evil, 1 neutral, 2 good; the old reading "unless owned" was wrong), it drops its event 7 (`FUN_00540e60`) and rolls rand(100) on its seed under MonStats +0x80 (aip8 by difficulty): event 7 at frame + 1 + aip1 (+0x56) x 10. Hook 2 first drops its event 2, then in order: not dead (`FUN_005541b0`, mode 0 or 0xc), a hidden corpse (`FUN_0063a770`), a unique (data +0x16 & 8) or alignment 2 does nothing; its spot taken (`FUN_0064d870`, pattern 1, 0x3c01) tries again aip1 x 10 + 1 frames on; the AI scratch (`FUN_0058ec50`, control +0x14) at 2 or more, a corpse `FUN_00645510` refuses (mode 0xc, not hidden, MonStats2 corpseSel, MonStats Velocity) or alignment not 0 does nothing; else skill 0x125 (Skills.txt row 293, srvstfunc 61 = `0x5d1bf0`: `FUN_005cc960`'s revive, then unit flags 0xe off) in mode 8 (`FUN_005dead0`), unit flags &= 0xfbfdffff, the scratch + 1 (`FUN_0058ec00`), its think (event 2) 0x33 frames on. A horde in DT when event 7 comes (aip1 x 10 + 1 frames is shorter than its death): with its spot open the corpse test fails and nothing happens (no retry); with its spot taken the retry comes first, as the spot test precedes the corpse test. `tools/emu/ai_after_death.py` (callees hooked; 3000 + 768 cases, `--mutation-check` 3 ways); d2d: `rules::ai_after_death_queue` (run by `set_mode` as it dies, so a death between two `boss_events` passes still queues) / `ai_after_death_rise`, `Fight::boss_events` (`Monster::rise_at`, `rising`, its think in `next_act`; the spot test is one plus at the corpse over `Fight::crowd_around`; `rising` crosses the LAN wire (protocol 7); a DT whose animation ran out of update range is ended to DD before a due event 7; `test_ai_after_death`, `test_ai_after_death_rise`, `test_rising_wire`). A curse's AI toggle (`FUN_005b0e00`: control +0x14, +0x18, +0x1c to 0) zeroes the scratch too, so a horde that has risen twice rises again after a Terror; d2d's `ai_toggle` clears `ai_state` the same way. The flags 0xe come back at its next think: ReanimatedHorde's `FUN_005e1540` ORs them in first (0x5e156c), whatever it then does (d2d: `rising` off there, `test_ai_after_death_rise`). Not traced: the S1 skill's own effect past its start, the unit flags the first death gave |
| 25 mana burn | (spawn) `FUN_005a1f90`; (hit) `FUN_0057b7d0` | manadrain min / max (stats 62 / 63) = MonLvl damage × `FUN_005a00f0`'s %, stored as `x << 8` (`0x5a20bf`, `0x5a20d7`; MonUMod's Normal minion rows 16 / 19 are 0, so in Normal only the unique burns). A plain monster's damage record (not a hireling, record flag 8 clear) adds `FUN_0057a8e0(0x3e, 0x3f)` to `+0x3c` (`0x57ba96..0x57baac`): the roll shifts each stat by 8 again (`0x57a8ef`, `0x57a91d`), so `(x_lo << 16) + rand((x_hi - x_lo) << 16)` on the unit's seed; `FUN_0057c6c0` takes it off the defender's mana (stat 8, 256ths) through `FUN_0057aa60` (under `0x100` left: 0): x_lo × 256 up to x_hi × 256 points. `tools/emu/mana_burn.py`; d2d `rules::mana_burn_fine` |
| 26 teleport | spawn `FUN_005a1600`: skill 184 MonTeleport level 1, AI-control flag 0x20 (`FUN_005dd250`); AI `FUN_005b11f0` | at a think: rand(100) < 40 (its seed), then — life under 30 % (`FUN_00621f20`), or not flagged by `FUN_00457490(class, 1)` (monsters 10 / 0x159 / 0x22d count as flagged) and AI param +0x14 < 10 — rand(100) < 15: a free spot in its room (`FUN_0054dc40`), not in town; under 30 %, rand(100) < 25 and no state 0x34: life + mlvl (stat 6 + mlvl × 256); then cast 184 there |
| 30 aura | spawn `FUN_005a1650` | the table at 0x73bf68 {min mlvl, add, mul, div, skill}: Might 98 /6, Holy Fire 102 /6, Blessed Aim 108 /5, Holy Freeze 114 /7, Conviction 123 /8, Fanaticism 122 /8, Holy Shock 118 /8 from mlvl 20; pick = rand(rows reached) on {name seed (monster data +0x14), 666}; superunique 37 → Fanaticism; class 0x2c0 → Conviction 20; level = (add + mlvl) × mul / div, 1..99 |

Mod 26's **client** mirror, `FUN_004acd70` (ECX unit, EDX modifier id — unused
in the body, Stack bApply): a 44-entry client dispatch table
(`MONUNIQUE_ApplyModifierEffects`, LAB_004ad097, reads it at index-by-mod-id
from 0x724d78) calls it when mod 26 is applied; with `bApply != 0` it gives
the client-side `AddSkill(SKILL_MonTeleport, 1, 1)` and sets its mode to 4
(`SetSkillMode`) — the client half of the server's `FUN_005a1600` above, so
the teleport animation plays on a joined client too. With `bApply == 0`
(the mod removed) it does nothing: no client-side skill removal.
Ghidra's proposed name for this function is `MONUNIQUE_ApplyModifierBloodRaven`
(an `llm-named` tag, unconfirmed); nothing in the body or its callers is
specific to Blood Raven — it is reached for any monster the client applies
mod 26 to, so that name looks wrong and is not used here. Not ported
(d2d's `monster_update` teleport path is server-logic only, fight.hpp).

- DifficultyLevels +0x34 / +0x30 (ChampionDamageBonus / UniqueDamageBonus,
  90 / 75 / 66) scale the champion and strong damage and to-hit bonuses.

d2d: `components/rules/monsters/uniques.hpp` (`roll_boss`, `boss_stats`,
`fire_blast`, `kSpectralElement`, `kBossBonus`), objgroups.cpp's `unique()`
with a `Population`; `make_boss` (ai.hpp) applies the stats and mana burn when a
game's monsters are made; `Fight::boss_events` runs the lightning bolts
and death effects each tick; `attack_starts` (spectral hit) and the
multishot and mana-burn hooks sit in `monster_update`.

- Built: fire, lightning and cold enchanted, spectral hit, multishot, mana
  burn, the difficulty bonus.
- Checked live on seed 3: nightmare's Gut Rend (lightning) let off bolts;
  Ash Shifter (fire) blew up for 95 + 95; Gray Maim burned 24 mana a hit.
- Simplified: a hit in GH fires the bolts at once, not 2 frames on; the
  bolts go straight; mana burn's % taken as the enchanted rows'.
- Built too (2026-09-27): Cursed (Amplify Damage on whoever it hits:
  damage reduced −100 % for its auralen), teleport (fight.hpp / ai.hpp
  `monster_update`), Aura Enchanted (`boss_aura`, `Fight::monster_auras`:
  Might / Blessed Aim / Fanaticism for monsters in range, Conviction on the
  foes, Holy Fire / Shock / Freeze strike every perdelay).
- Not built: thief (MonUMod disabled) and poison hit (not a random pick),
  so neither turns up in Act 1.
- **Family mods** (`FUN_005b21b0`, from the spawn): by MonStats BaseId,
  every monster of the family, boss or not (`FUN_005a4850` with 0: not
  counted): brute2 13, scarab1 20, mummy1 10, Duriel 11 + 22, the traps
  (0x146..0x14a, 0x162) 14, the bone prisons (0x154..0x157) 15, Act 5's
  0x1b4 34 (reanimatedhorde1), 0x1cd 33, 0x1f5 35 (frozenhorror1), 0x21c..0x21e 22. d2d:
  `rules::family_mods`; the scarabs' bolts and the mummies' cloud run in
  `Fight::boss_events` (checked 2026-10-18 in a headless game: Dung
  Soldiers in the Rocky Waste, a Decayed in the Halls of the Dead).
- Not proven against game.exe: the monster's own seed isn't the game's
  (unit creation isn't emulated).

## Preset units on the server — FUN_00555910 → FUN_005557d0 → FUN_0054e600

When a room comes up, each unit in its list (the DRLG's, docs/research/re/
drlg.md "Preset units") is spawned at the room's origin plus its subtile
(FUN_00555910 → FUN_005557d0; type 1 → FUN_0054e600, type 2 objects →
FUN_0054f490 above id 0x23d, else FUN_00555230). FUN_0054e600(game, room,
id, x, y, mode) — fastcall, id / x / y / mode on the stack:

- **MonStats row** (id < rows): FUN_0054e490, that monster at (x, y)
  (FUN_005b2f20 → FUN_005b2a00, radius −1 = the point, then radius 4 if
  it's taken, unless FUN_0054e3a0 says no: rows 0xe5, 0x11c..0x120,
  0x188, 0x189 stay put). Flag 8 when MonStats +0xe & [0x6ce270] (not
  traced). A few ids are swapped first: 0x1f2 / 0x205 with quest 0x1f in
  level 0x6e (act 5), 0x1c5 / 0x211 skipped in level 0x6e past normal.
- **Superunique** (id − rows < superunique count): FUN_005a49b0, below.
- **MonPlace** (the rest; MonPlace.txt is only codes, the meaning is this
  switch on `index − 2`, byte table 0x54eb30 into jumps at 0x54eb0c):

| Index | Code | What spawns |
|---|---|---|
| 0x02 | place_unique_pack | a type from the level's unique list (FUN_005bde80 unique flag), then FUN_005a43e0 with (0, 0): a **random spot in the room** (FUN_0054dc40), not the marker; mods and minions as a random unique |
| 0x03 | place_champion | a type from the unique list at the marker, made a champion (FUN_005a48c0 mod 16), then FUN_0054e1e0: `rand(3) + 1` more champions of it, radius 4 (the monster's own seed) |
| 0x04 | place_rogue_warner | MonStats 0x10a (Flavie) at the marker (radius −1 only); an NPC, but made here, and she blocks later spots |
| 0x05 | place_bloodraven | MonStats 0x10b (Blood Raven) |
| 0x08 | place_tightspotboss | MonStats 0x11c at the marker (radius −1 only), flag 8 |
| 0x0a / 0x0b | place_tentacle_ns / _ew | FUN_0054da60: MonStats 0x105's chain by the level (act 3) |
| 0x11, 0x12 | place_fallen, place_fallenshaman | one monster at the marker: base 0x13 (fallen1) / 0x3a (fallenshaman1) → the level's own (FUN_0063ec70) → FUN_0054e2a0 |
| 0x16, 0x17, 0x19, 0x1b..0x20 | fetish, fetishshaman, imp, minion, bloodlord, deadminion / imp / barb, reanimateddead | the same with bases 0x8d, 0x116, 0x1c5, 0x211 / 0x1ec, 0x20a, 0x1b6 (other acts); 0x1d..0x20 (bases 0x1c5, 0x1ec — 0x211 in level 0x6e —, 0x20a, 0x1b6; 0x54e9a0..) try radius −1 then 4 in mode 12 (dead), unit +0xc4 \|= 0x2000000; 0x1b6 then rolls rand(50) on its own seed for a FUN_005417d0 event 7 at frame + 250 + that: monster event 7 is FUN_005a4370 (table 0x6e2490[7]) → the MonUMod event-2 hooks (FUN_005a4270), none for a monster without mods, so it does nothing |
| 0x18, 0x1a | place_impgroup, place_miniongroup | normal only: the level's imp (0x1ec, 0x211 in level 0x6e) / minion (0x1c5) by FUN_0063ec70, then FUN_0054e090: MinGrp..MaxGrp (+0x2f / +0x30) set, the leader through FUN_005b3040 (radius −1, flags 0: its party), then `rand(max − min + 1) + min − 1` on its seed more at radius 3 round it (FUN_005b2f70, flags 0) |
| 0x00, 0x06, 0x07, 0x09, 0x0c..0x10, 0x13..0x15, 0x21..0x24 | nothing, the river monsters, amphibian, fallennest, fetishnest, talking / dumb guards, maggots, mosquitonest, **group25..group100** | **nothing** (the default; group ids 0x21..0x24 are past the table: `index − 2 > 0x1e`) |

- **The level's own monster** (FUN_0063ec70(room, base)): the Levels.bin
  record's monster list (+0x33 count, +0x36 u16 MonStats rows): the first
  whose family base (MonStats +2) is the base's wins. Else the family's
  chain (MonStats +4, next in class) is walked while the next one's level
  (MonStats +0xaa) stays within the level's +0x16 + 1.
- **Preset swaps** (FUN_0054e600 on a MonStats row): in the Bloody
  Foothills (0x6e) with quest 0x1f's record open (`FUN_005444b0`: +9, set
  for every quest as the records are made, FUN_00545d80, and cleared only
  by `FUN_00544410` at the first join for a quest the player has done)
  0x1f2 / 0x205 become 0x1f3 / 0x206; past normal 0x1c5 / 0x211 there
  aren't made. FUN_0054e490: the prison door (0x1b2) a subtile west, in
  mode 12 once quest 0x20's record is shut; the barricade doors 0x1b0 /
  0x1b1 (MonType bit 0x12) each make object 571 / 572 on their spot. An
  evil hut leader (0x210, FUN_0054df80) makes object 562 (Dummy: a 5x5
  block in mode 0) after its party. A cage (object 473, InitFn 62) makes
  a5q2's five prisoners as it's made (monster-ai.md).
- **A superunique's company** (FUN_005a49b0 by its hcIdx, each through
  FUN_005b23c0 in its group): Radament (10), Shenk (0x2a: 20 minion1s
  within 20), Nihlathak (0x3c: 20 of the level's minion within 10), Baal
  Subject 2 (0x3e: 10 skmage_cold3s within 20).
- **FUN_0054e2a0**: fallen1 in level 6 (Black Marsh) → 0x14 (fallen2); in
  7, 12, 16 (Tamoe Highland, the Pit) → 0x15 (fallen3). fallenshaman1 in
  6 / 7 → 0x3b; 12 / 16 → 0x3c.
- **Superuniques** (FUN_005a49b0(game, room, x, y, index)): once a game —
  a bit per superunique at game +0x1d30, unless the record's +0x26 lets
  it come back (a guard returns for difficulty > 2). At the marker, or a
  random spot when the record's +0x24 is set
  (FUN_005a09e0: (0, 0) → FUN_0054dc40). Flagged unique (+0x16 |= 2),
  mods as in "Champions and uniques", then per SuperUniques Class (the
  record's +8) a few specials (the Countess, the Smith, Griswold's …:
  cases 6, 10, 0x1a..0x1d, 0x24..0x27, 0x2a..0x2d, 0x3c, 0x3e — spawn
  their company or set quest state; not traced one by one), and MonUMod 22
  (questcomplete) for all. **Minions** (FUN_005a2120 → FUN_005a0c00):
  `MinGrp + rand(MaxGrp − MinGrp + 1)` of MonStats minion1 (+0x26, else
  its own type), MinGrp and MaxGrp each + difficulty when both are set; a
  random unique's are the fixed 3..6. Each is placed by FUN_005b23c0 →
  FUN_005b2a00 at radius 3 round the leader (rings of 3 subtiles, see Room
  population) and flagged minion (+0x16 |= 0x10).
- **Act 1's presets** use (tools survey of every Act 1 LvlPrest file):
  place_fallen 76, place_fallenshaman 118 (the Blood Moor's Fallen Camp 1 /
  2 and Tree Fill, cave themes, cottages, the ruin), place_champion 16,
  place_unique_pack 27, place_bloodraven 1, place_nothing 8,
  place_fallennest 1, place_group25 / 50 / 75 / 100 (3 / 10 / 2 / 13: the
  Crypt, Jail, Catacombs, Fence Fill 1, Cottages 2); superuniques
  Bishibosh, Rakanishu, Griswold, Treehead, Coldcrow, Bonebreak, Boneash,
  Pitspawn, Corpsefire, the Countess, the Smith, the Cow King; monsters
  gargoyletrap 17, Andariel, chickens, cows, rogues, the town NPCs.

## Nightmare and Hell (2026-10-17)

Every difficulty populates through objgroups.cpp's port (game.exe's to the
subtile; `sweep.sh` monsters, acts 1–4, `$DIFFICULTY` 0..2). What differs
from normal:

- **Mazes grow by difficulty**: LvlMaze.txt `Rooms` / `Rooms(N)` /
  `Rooms(H)`. `GameData::difficulty` (set with the map seed by
  `set_map_seed`) picks the column.
- **Density and MonUMin/Max** by difficulty (Levels `MonDen(N)`,
  `MonUMin(N)` ...), so NM / hell rooms roll uniques and champions where
  normal has none (the Blood Moor: 4 / 5 in NM).
- **The unique's type** (FUN_005bde80 with its unique flag set, from
  FUN_0054ec90 at 0x54ef0b and FUN_0054e600's preset codes 2 / 3 at
  0x54e873): normal picks one of Levels umon1..; NM / hell pick by rarity
  off the region like a group, with the placespawn swap at threshold 0
  (`rand(100) > 0`, a group's call passes 20): a crow nest unique is a
  foul crow.
- **Mods**: a unique's `rand(1) + 1 + difficulty` (FUN_005a0760); a
  superunique's `difficulty` more unique mods (FUN_005a0600) on its own
  seed before its minions, and MinGrp / MaxGrp each + difficulty when both
  are set (FUN_005a0c00).
- A boss's draws are all on its own unit seed (+0x20) after the ones it
  was made with (FUN_005a0c00 at 0x5a0c4a: ECX = unit + 0x20; FUN_0054e1e0
  likewise), and FUN_005a0320 counts every boss once (flag 8 marks it
  counted, champions too).
- A placed monster blocks the next one's plus-shaped test only on its own
  subtile (FUN_005b2a00 with pattern 2): a diagonal neighbour fits.

Not yet: tiles still come up in list order at load (drlg.md); in game.exe
they come up with the room1 as the player walks, so edge-shared tiles (and
the room1 seeds after them) can differ off that order.

Seed 3's Blood Moor: 155 monsters (107 fallen1, 24 quillrat1, 24 zombie1).

## Colours (FUN_00466360, FUN_00477530)

The client picks a monster's colour index as it makes the unit:
1. MonStats `TransLvl` + 2 (TransLvl 8 and up: 2);
2. a unique (monster flag 8; superuniques too), unless MonStats2
   `noUniqueShift`: `rand(30) + 9` on a seed made for it: {unit id + the
   name seed's low byte, 666}, one step (`FUN_00477620` via `FUN_00650e40`;
   the 0xac handler keeps only the low byte of the 16-bit name seed,
   0x45f387: bugs.md #49);
3. MonStats2 `Utrans` for the difficulty, when set (0xff: `FUN_004791b0`);
4. a superunique's own SuperUniques `Utrans` for the difficulty, when set;
5. 30 and up: 2.

Drawn (`FUN_00477530`, the palette the unit draw passes): 0 and 1 none
but for monster types 0x16b / 0x16c, the Necromancer's skeletons, whose
Utrans is 0xff: 1 for a pet whose owner isn't hostile, else 0
(`FUN_004791b0`'s answer turned round at 0x46665c); 2..7 the table of the graphic's
`Data\Global\Monsters\<code>\COF\palshift.dat` (8 x 256: tables 0..2
plain, 3..6 Carver, Devilkin, ... colours); 8..29 `RandTransforms.dat`
table - 8 (30 x 256: reds, oranges, greens, teals, blues, purples). A
second set (+0x800) is used when a setting (+0x11c) is 2; untraced.

d2d: `World::monster_colour` (game.exe's roll: the same colour for the
same unit id and name seed), `Scene::monster_map`, pets, hirelings and a
game.exe host's monsters too. A state's
colour shift (states.md) replaces it while it lasts.

### Ghostly blend (client flag 0x40)

Champion mod 36 (Ghostly, `FUN_005a1080`) sets a bit on the monster:
`pMonData[0x16] |= 0x40`. Client-side, this is the marker that says
"draw this unit see-through with an extra bright pass". No `Trans*.dat`
palette is involved — it's a runtime alpha, not a colour LUT.

Client sprite draw dispatch (`FUN_00470ec0` → `FUN_00471ec0`, source
string `.\ENGINE\Gfx.cpp` line 0x52b): picks a per-layer draw type
`local_c` and a `param_2` low byte (alpha), then calls
`FUN_004f6480(local_b4, x, y, alpha_and_flags, draw_type, palette)`.
Draw types seen in the branches: **5** normal alpha, **6** overlay, **7**
"bright alpha" (`FUN_004f6480` -> vtable slot at
`(*DAT_007c8cc0)+0x84`).

The type-7 branch has the doubled-alpha formula (`unit_draw.c:193-203`):

```c
if (local_28 == 0 && local_54 != 0) {           // bright pass gate
    uVar8 = (param_2 & 0xff) * 2;               // double the alpha
    local_c = 7;                                // draw type = 7
    if (uVar8 < 0x41)  uVar8 = 0x40;            // floor at 0x40
    if (uVar8 > 0xfe)  uVar8 = 0xff;            // ceiling at 0xff
    param_2 = (param_2 & 0xffffff00) | uVar8;
    FUN_004f6480(local_b4, x, y, param_2, 7, palette);
}
```

- `local_54 = FUN_00464370()` — cursor hover check ("is this the unit
  under the cursor"), which lighting.md confirms doubles a hovered unit's
  light. Not the ghostly gate.
- `local_28 = FUN_004db360(&local_c, local_40)` in
  `.\ENGINE\GfxUtil.cpp` — a state-driven draw-type override reading
  stat 0xb5 and the layer's state at `+0x12d`. This IS the state /
  ghostly path in game.exe, but the +0x16 & 0x40 bit itself isn't read
  here — the ghostly mod's link is through the stat / state pipeline
  (untraced this pass).

**Ponytail note:** the formula above (double the alpha, clamp
[0x40, 0xff], draw type 7) is the same shape D2 uses for both the
cursor highlight and the ghostly effect — the difference is which gate
sets `local_c = 7`. Wiring it in d2d for cursor hover is the smaller,
verified port; the +0x16 → 0x40 → type 7 hookup for champion-Ghostly
monsters needs a second trace of `FUN_004db360` and stat 0xb5's
setter (a state or a stat FUN_005a1080 sets after `|= 0x40`).

Concrete examples of monsters that carry `|= 0x40`: any champion mob
rolled with cpick 36 (Blood Moor fallen1 champions, Cold Plains
zombies etc.). No unique monster is Ghostly by default in vanilla —
it's rolled per-pack on champion mods only.

## Act 3's jungle (2026-10-13)

Checked: `diff_drlg.py 76|77|78 monsters` (rooms and seeds), `LEVELS=75,76,77,78
diff_drlg.py game`.

- **Water spawns.** FUN_005b2a00 hands a spawnCol 1 type (but rows
  0x102..0x107, the tentacles, and 0x99) to FUN_005b2700 instead of its
  ring walk: the room's floor list (room1 +8: entries +8, count +0xc;
  0x30-byte `{.., +8 x, +0xc y, .., +0x18 tile}`), from `rand(count)` on
  the room seed (0 taken as 1) round to the one before the start
  (never tried), a tile with DT1 material bit 2 (water, tile +6) whose
  middle subtile (x·5 + 3, y·5 + 3) has no 0x100 and a plus clear of
  0x1c09 at one of (0,−3) (3,0) (0,3) (−3,0) (0x6e2d50). The asked spot
  is ignored. FUN_0054dc40's 20 tries each check the area (FUN_0061b130)
  and WarpDist, then that scan. The Great Marsh's Swamp Dwellers.
- **Tentacles.** A leader of base 0x105 (FUN_005b2830 → FUN_005b2570):
  PartyMin..Max on its seed (FUN_004cc790), then a step `% 6`; each
  minion1 at its spot only (radius −1, flags 0x40) at 0x6e2cf0[6k + r],
  r going (r + 5) % 6; k 0 for a head placed with flags 4 (MonPlace 10,
  north-south), else 1.
- **MonPlace in FUN_0054e600:** 0x16 / 0x17 the level's 0x8d / 0x116
  (fetish, fetish shaman) as the Fallen are; 10 / 11 a tentacle head
  (0x105 down NextInClass by level: 0x54eb60 — 76–78 one, 92–93 two,
  else none), its spot only; 9, 0x0c, 0x0d, 0x13–0x15, 0x21–0x24 make
  nothing there.
- **The Dark Wanderer** (object 368, InitFn 43, FUN_005bd1f0, a3q7):
  MonStats 0x170 at the marker's x + 7, its spot only, once a game
  (a3q7's init, FUN_005bd300, sets the record's "due" byte; record 0x1c,
  word 0x20: data +1 due, +4 / +8 the spot). His think is MonAI 91,
  DarkWanderer (FUN_005ea130, search type 1). His spot (FUN_005bd0d0,
  worked out once, +2): 20 subtiles north, else 11 north, 2 east or west
  of that, else 8 north, else 3 north, the first clear of 0x3c01
  (FUN_006229f0). AI control +0x14 0 -> 1. A foe 20 or more off (the
  think's AI distance): stand 40. Under 20, state 1: walk there
  (FUN_005ded90), state 2. State 2: within 2 of the spot (FUN_005dc5c0),
  or after 3 more walks (+0x18; each a player's path: FUN_005de190(unit,
  1, 0, 0) gives the next mode path type 7, FUN_005a63f0 -> FUN_005a6290,
  which falls back to 0xf when it finds none), unit flag
  0x20000, gone (FUN_005ddfc0), and the record (FUN_005bd4a0: +0xd, +0x10
  his id) two ticks on (FUN_005bd390) gives every player in act 3 word
  0x20 bit 0 (FUN_005bd260) and leaves 7 or 8 objects 0x83 ("vile dog
  afterglow", InitFn 59: lit, mode 1, gone 27 frames on) round his spot
  at (±3, ±3) (0x741538), from offset `seed & 1` on, each at a free spot
  near it (FUN_00545340, 0x3f11). The spot is where he went (his unit,
  FUN_00552f60 by the record's +0x10 id); the offsets (0x741538, index 7
  repeats index 2: bugs.md #20) start at the quest seed's next step & 1.
  d2d: ai/act3.cpp's DarkWanderer, `gone`; world/tick.cpp's afterglow (`fires`,
  object 131 in OP, 27 ticks). `tests/quests_d2d.py` walks him off (map seed 3).
- **Unkillable monsters** (MonStats killable 0: the Dark Wanderer, the
  compelling orb, chickens, bats, the camp's cow, traps) are made without
  unit flag 0x4 (game.exe's Dark Wanderer: +0xc4 0x8200a, a plain monster
  0x8200e), so FUN_005dca70 and the merc's search pass them over and no
  hit lands. d2d: `Monster::killable` in `targetable()`.
- The collision grid (FUN_0064c900) takes the shadow layer's DT1
  subtile flags too (act 2's desert's prickly shadows; Act 1's shadows
  carry none).

## Kurast and Travincal (2026-10-13)

Checked: `diff_drlg.py 79..83 monsters` 5/5 (446 + 97 rooms), `LEVELS=75,..,83
diff_drlg.py game`. Kurast needed nothing new. Travincal:

- **The compelling orb** (object 404, InitFn 60, FUN_005bbba0, quest
  0x13's record): unless the record's +0x28 says it's made, MonStats
  0x16e on the object's spot (FUN_005b3090 → FUN_005b2a00, radius −1:
  the spot only, mask by spawnCol); then +0x28 = 1, +0x2c its id; with
  +0xc set the object goes to mode 2. The InitFn (FUN_00555230 at
  0x5553fe) runs before the object's mode and footprint (0x55545d), so
  the object doesn't block its own orb.
- **The orb broken**: record 0x13's join (FUN_005bb480) sets data +0xc
  when a player's word 0x12 (Khalim's Will) has bit 0; striking the orb
  with the Flail (FUN_005bb980) sets it too. InitFn 60 then puts object
  404 in mode 2 (one frame, no light, no collision, not selectable) and
  still makes the orb monster (+0x28 is per game; checked in the
  emulator: mode 2, then 0x16e made). The records' "made" bytes (the
  orb's +0x28, Hratli's 0xe +0 / +1, Natalya's 0x14 +0x20) only stop a
  second unit when a room comes up again; d2d populates each room once.
- **FUN_005b1cf0** for base 0x16e: FUN_005436b0(0x13), unit flag
  0x20000, MonUMod 22. The whole switch, by BaseId (an uber by its own
  row): Andariel 22 + quest 6, uber (0x2c3) 23, 6, 29; Duriel quests 0xd,
  9, uber (0x2c4) 6, 18; Radament (0xe5) quest 8; Mephisto 22 + quest
  0x14, uber (0x2c0) 22, 30, 17, 8, 6; Diablo 22 + quest 0x17, uber
  (0x2c1) 22, 8, 6; the Summoner (0xfa) quest 0xc, flag 0x800,
  FUN_00573570; Izual 22 + quest 0x16, uber (0x2c2) 6, 18; Blood Raven 12,
  22, quest 2, stat 0x76; the Maggot Queen 23, 22; the Fire Golem
  FUN_005a4850(0x1f, 0); the bone prisons (0x154..0x157) flag 0x20000;
  the Smith 22; fetish11 (0x197) quest 0x11; Hephasto (0x199) quest 0x18;
  the prison door (0x1b2) quest 0x20; Nihlathak (0x20e) 22 + quest 0x22;
  the ancients (0x21c) FUN_005b1c50; Baal (0x220) 22 + quest 0x24, uber
  (0x2c5) 22, 18, 8, 6. d2d `rules::act_boss` has every mod list (read
  from the code; only Act 1's, the Maggot Queen's and the orb's diffed);
  the Fire Golem's is `Fight::golem_blast`, the ancients' gear is
  `rules::ancient_gear` (below).
- **The ancients' gear** (FUN_005b1c50, `EBX` the unit; no mod, no
  quest): four items each from the table at 0x6e1bb0 + class × 8, one
  row of 8 bytes per ancient, 0x18 apart (the code, then at +4 the
  BodyLocs row it goes on; +5 is 1 in every row and isn't read). In
  Nightmare (game +0x6d 1) the code is its record's +0x88 (ubercode), in
  Hell (2) +0x8c (ultracode). Each goes through FUN_00573b20 (`ECX` the
  game, `EDX` the unit, the row, item level the unit's stat 0xc, quality
  4, magic): FUN_00559ce0 makes it, item flag 0x1000 (FUN_006280d0), the slot
  byte from the row, worn there (FUN_005606b0; freed if that fails),
  stat 0x48 set to its max durability (FUN_00625e00).

  | Class | Ancient | Rows (code: slot) | Nightmare / Hell |
  |---|---|---|---|
  | 0x21c | ancientbarb1, Talic | bsd: rarm, tow: larm, fld: tors, hbt: feet | 9bs xow xld xhb / 7bs uow uld uhb |
  | 0x21d | ancientbarb2, Madawc | tax: rarm, tax: larm, hgl: glov, hbt: feet | 9ta 9ta xhg xhb / 7ta 7ta uhg uhb |
  | 0x21e | ancientbarb3, Korlic | vou: rarm, rin: rrin, fld: tors, crn: head | 9vo – xld xrn / 7vo – uld urn |

  Re-check: the 96 bytes at 0x6e2c90..0x6e2cef in game.exe (rows 0x18
  apart, an 8-byte entry per ancient); the codes from
  Weapons.txt / Armor.txt ubercode and ultracode. Misc.txt has neither
  column: the ring's record +0x88 / +0x8c are 0 (read from game.exe's
  loaded tables in tools/emu), so FUN_00573b20's FUN_00633640 finds no
  item and Korlic wears no ring past Normal, no seed stepped for it.
  FUN_005b1cf0 runs inside FUN_005b2a00, before FUN_005a49b0's superunique
  setup: the items take the unit's start level. d2d: `rules::ancient_gear`,
  made by `World::seal_boss` on the game seed (`spawn_gear`), worn as any
  monster's (`wear_gear`); test_ancient_gear.
- The oracle needs `objgroups.QUEST_STUBS` here: the council's
  superunique specials read quest flags (FUN_00544760).

**The act in one game** (`LEVELS=75,..,83 diff_drlg.py game`, rooms up in
a shuffled order) needed three things the one-level diffs never hit:

- A room's floor list (FUN_00619660: room1 +8 → +8 entries, +0xc count)
  and its Logicals areas (FUN_0066d110, from the near rooms up as it comes
  up) depend on the order rooms come up, so both follow each relevel, as
  the tiles and room1 seeds did.
- FUN_005b2700 searches the room1 it's handed, on that room1's seed
  (+0x6c). Round a point (a pack's or a party's spot) that's the room
  holding the point, and a water spot can be on a room's shared edge row,
  the next room's: its floors, its seed stepped, even before it populates.
- Tiles shared across a level's edge (Travincal's bottom row on the
  Causeway's top) come up with the other level's rooms already up, as the
  camp's did for the Blood Moor.

**Area ids** (+0x28) carry across rooms. A room without Logicals
(FUN_0066ccb0) is one area of id 1 and sets the level's counter (+0x1dc)
to 1. A Logicals room (FUN_0066d110) labels from the counter (0 taken as
1; the first label one past it; after, one past the last), then
FUN_0066d040 joins it to each near room of its level that's up and
touches it (FUN_0066b860 gap 1): along its border, top and bottom rows
then left and right columns, edges included (FUN_0066cf60), a cell on
the other room too with both ids set, different and alike in +0x20 gives
this room's id the other's (FUN_0066c770: every area of the room with
that id, and, if any changed, the same in its near rooms of the level,
whole rooms aside). Lookups read the room's grid of records over its
(w+1)x(h+1) cells, the rects unclipped (+0x00), not the clipped +0x10.
So most open floor is id 1, level-wide.

FUN_0061b130(room1, x, y) is the id at a point: the room holding it, the
given one or one of its near list, any level (FUN_00463740); 0 when none.
Population compares it inside one room; mode 5's search (FUN_005dca70)
and the pet and merc thinks (FUN_005e45d0, FUN_005e52d0, the follow's
candidate spots) compare two points, so two outdoor levels' whole rooms
(both 1) count as one area, and a Logicals room's walled-off part as
another. d2d: room_tiles.hpp `logic_areas` / `merge_areas`,
`game::area_id_at`; `tools/emu/area_ids.py` calls FUN_0061b130 at every
tile as each room populates.

**Across a level's edge** a monster walks on, as from room to room. A step
(FUN_00554ca0, from the mode actions: FUN_005a7670 the ordinary one,
FUN_005a8670 a sequence's) moves the path (FUN_00650840, flag 0x400);
when the path's room changed (FUN_00620f50), FUN_00554670 takes the new
room from FUN_005545c0: the path's next room (+0x20, FUN_00648aa0) if it
is one of the act's rooms (the list at game +0xbc + act * 4, next +0x7c),
else none (FUN_00648ab0 clears it). Nothing compares levels. FUN_00554670
then clears a monster's spawn area (monster data +0x50) and tells the
clients of the old room and of the new one (room +0x48 list, +0x78
count). d2d runs one level's monsters at a time, so
`Fight::monsters_cross` (World::cross_level, before `Fight::enter`)
brings the level's monsters near the player into the next level's list,
moved by the levels' offset. The client keeps such a chaser while its
room, still the level left's, is in the player's room's near list (an
act's rooms, any level): `World::view` looks its room up next door
(Level::nearby) when the level the player is on holds none there. Not
traced: what FUN_00648aa0's next room is set from (D2Common's path step).

## Act 4's population (2026-10-16)

- **The knights' variant** (FUN_00573cb0, after the look, before the life
  roll): MonStats rows 0x137 (doomknight2, Abyss Knight) and 0x138
  (doomknight3, Oblivion Knight) roll `rand(4)` on the unit seed into
  monster data +0xe (0x138 also +0xf): the row DoomKnightMissile adds to its
  missile (FUN_005cdfb0: EDX = srvmissilea + that byte, undeadmissile1..4). One more unit-seed step, so their groups' counts come after it.
  d2d: `rules::monster_variant`, `Monster::variant`.
- **Trapped souls** (InitFn 46, FUN_005506d0, object 369 "trapped soul
  placeholder", from ObjGrp 46's scatter): on the object seed,
  ((w·h) >> 7)·30 >> 8 souls for the room; up to 12 tries of a spot
  rand(w − 4), rand(h − 4) in that FUN_00550220 takes (3x3: the room's
  margins, no 0xc01 in 10x10, no 0x3f11 in 3x3); a hit makes a soul (odd
  step 0x194 trappedsoul2, else 0x193) at the placeholder (FUN_005b2f20,
  mode 1, that spot only; made: the object to mode 2), then hops on from
  the random spot: hop k (from 1) goes on while rand(k >> 1) is 0, up to
  max(left, 4)·3 steps of dir = step & 7, (step % 5 + 5)·2·0x731b7c[dir]
  then the same for y (0x731b9c), until FUN_00550220 takes one (a soul
  there); none: rand(k >> 1) once more, and the try ends. d2d:
  objgroups.cpp `trapped_souls`; `monsters.py` counts each soul alone.

## The monster leaves (2026-11-08)

25 small MONSTER functions run in stock game.exe 1.14d against hand-written
models; callees are hooked and logged, and their addresses are written with an
underscore (0x55_4d00) because this section does not claim them. Oracles:
`tools/emu/monster_data_fields.py`, `monster_pools.py`, `monster_talk.py`,
`monster_bind.py` (each has `--mutation-check`). "Unit" is the 0x1a8-byte-class
unit record; "data" is the monster data at unit +0x14. A talker chain is nodes
{+0 talker, +4 state, +8 next} behind a head cell whose address is the dword at
data +0x30. In address order; "halts" is a fault or an early return; "none" is
what the oracles found on the paths they ran:

| Function | Arguments (convention) | Does | Returns / halts |
|---|---|---|---|
| FUN_00547b50 | ECX pool, EDX array (fastcall, plain `ret`) | releases array[1 .. count-1] that are non-zero to the pool entry 0x40_b480, count = signed dword [0x744304]+0xc5c, line 0xc5 | no value claimed; none |
| FUN_00572ba0 | ECX game | allocates 4 bytes from the pool at game +0x1c (line 0x17b), zeroes them | the block; none |
| FUN_00572bc0 | ECX game, EDX head cell | releases each chain node (line 0x188), then the cell (line 0x18b); the cell keeps its old value | none |
| FUN_00572c10 | EAX npc, EBX talker, stack (game, cell, arg), `ret 0xc` | adds a talker to an NPC's chain: see the gates below; the add path makes the 0x55_31c0, 0x53_87c0, 0x57_6770, 0x55_4120, 0x66_1240, 0x54_3d10, 0x66_1480, 0x53_c8d0 (message 0x27, npc type byte, npc id), 0x66_12a0, 0x54_4520, 0x54_3520, 0x53_d670 (DL 0x28) calls | 0 when 0x55_4d00 is non-zero, npc null, npc +0x10 is 0 or 0xc, 0x53_5060 gives exactly 1, or class 0x92 and 0x59_4610 is non-zero; 1 when 0x45_7490(class, 9) is 0 or the talker is already listed; 0 after an add; none |
| FUN_00572da0 | ECX head cell | counts nodes whose talker is non-zero | the count; none |
| FUN_00572de0 | ECX head cell, EDX talker | 1 when a node holds the talker | 0 or 1; none |
| FUN_00572e00 | ECX game, EDX talker, stack cell, `ret 4` | unlinks the first node with that talker and releases it (line 0x229); a null cell does nothing | no value claimed; none |
| FUN_00572e60 | EDX talker, stack (arg, cell), `ret 8` | node state 0 becomes 1 and 0x57_8e70(arg) is called; other states do nothing | no value claimed; none |
| FUN_00572ea0 | ECX unit, EDX talker | finds the node through the unit's cell address; state 1 becomes 2 | the node or 0; faults at address 0 when the unit is not type 1, has no data, or data +0x30 is 0 |
| FUN_00572ee0 | ECX unit, EDX talker | 1 when the node's state is 2 | 0 or 1; the same fault as FUN_00572ea0 |
| FUN_00573020 | ECX game, EDX talker, stack (npc, cell, arg), `ret 0xc` | loads EAX, EBX and the stack for FUN_00572c10 and calls it | FUN_00572c10's result; none |
| FUN_005730e0 | ECX unit | data +0x38 | the dword, 0 when the unit is null, not type 1 or has no data; none |
| FUN_00573100 | ECX unit | data +0x34 | as FUN_005730e0; none |
| FUN_00573180 | ECX game, EDX unit, stack (callback, flag byte), `ret 8` | for each node of the unit's chain: 0x55_31c0, 0x53_d6d0 (DL 0x62), with flag byte non-zero 0x55_4100 and, when it answers 1 for the node and the id matches 0x45_1f50(unit), 0x55_4190, else (flag 0) 0x55_4190 directly; then the callback (ECX talker) if given; releases the node (line 0x36b); finally zeroes the cell | no value claimed; returns at once when the unit is null, not type 1, has no data, or the cell address is 0 |
| FUN_00573270 | ECX game, EDX owner, stack (monster, id, record, flag), `ret 0x10` | binds a monster to an owner: monster +0xc4 \|= 0x4020200, then 0x80000000 once 0x66_37f0 answers; 0x57_5e90 gets {record+4, record word, buffer dword 0}; id word 0xffff adds 0x65_62f0, 0x62_7260, 0x57_2840, 0x57_26c0; ends with 0x5a_4850(0x13, 0) and zeroes data +4, +5, +9, +0xa, +0xb | no value claimed; returns early on null owner, monster or record, owner type not 0, 0x66_37f0 = 0, or (id 0xffff) 0x65_62f0 = 0 |
| FUN_005734c0 | ECX unit, EDX value | data +0x54 = value | none |
| FUN_005734e0 | ECX unit | data +0x54 | the dword; 1 (not 0) when the unit is null, not type 1 or has no data; none |
| FUN_00573500 | ECX unit, EDX value | data +0x58 = value | none |
| FUN_00573520 | ECX unit | data +0x58 | the dword, 0 by default; none |
| FUN_00573540 | ECX unit, EDX mask | the word at data +0x5c tested against DX | 1 or 0; none |
| FUN_00573570 | ECX unit, EDX mask, stack flag, `ret 4` | flag non-zero: word at data +0x5c \|= DX; zero: &= ~DX (16-bit) | none |
| FUN_005735a0 | ECX obj, EDX monster, stack (a, b, unused), `ret 0xc` | reads the MonStats word at row +0x32 (row = [[0x744304]+0xa78] + class*0x1a8), calls 0x64_8690(monster +0x2c, word << 8, file, line 0x17f) and 0x62_3f50 (line 0x180), has 0x5a_7e60 fill a 0x20-byte block, sets block +0xc = a and +0x10 = b, calls 0x5a_7c20(obj, block, 1) | faults at address 0x32 when the monster is null or the class is outside [0, [table+0xa80]) |
| FUN_00597d70 | ESI monster, EBX client record, stack target, `ret 4` | announces a monster: id = -1 for null ESI, else ESI +0xc; to the one client (0x53_d530, DL 1) when EBX is set and 0x53_87f0(EBX, target) accepts, else 0x53_d4d0 (DL 1) with the words 0x64_8a10 and 0x64_8a00 read from ESI +0x2c | no value claimed; returns when 0x62_0250(ESI) is 0; faults when ESI is null and it takes the 0x53_d4d0 path |
| FUN_005a6490 | ECX game | allocates 0x24 bytes from the pool at game +0x1c (line 0x13f), zeroes nine dwords | the block; none |
| FUN_005a64d0 | ECX game, EDX block | releases the block (line 0x147) | none |

Findings: the head of a talker chain is a pointer to a cell (data +0x30 holds
the cell's address), not the first node itself; an NPC whose data +0x30 is 0
makes FUN_00572ea0 and FUN_00572ee0 read address 0. FUN_005734e0 is the one
getter here whose default is 1. FUN_005735a0 takes three stack words and reads
two; FUN_00597d70 takes ESI and EBX as register arguments (its prologue pushes
ESI, which 0x62_0250 pops). In FUN_00573270 the 12-byte block it hands to
0x57_5e90 sits inside the 0x48-byte frame buffer that 0x66_37f0 fills, so
the callee must write only the first 0x3c bytes for the block to be what the
model says; the oracle's stand-in does.

Read statically, not against an oracle: `FUN_00579130` (ECX game, EDX
talker, stack npc, `ret 4`) resets the talker (`FUN_00554190`: `+100` =
-1, `+0x68` = 6, `+0x6c` = 0), then calls `FUN_00572e00` to unlink it,
passing `npc`'s data `+0x30` as the cell only when `npc` is non-null,
unit type 1 (monster, at `+0`; not mode — mode is `+0x10`) and has data
(`+0x14`, index 5); otherwise it
passes a null cell, so `FUN_00572e00` does nothing and only the reset
happens. Not traced: what its two callers (`005350f0`, `005351c0`) are.

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_004add90`, `FUN_004ade40`, `FUN_004ade50`, `FUN_004ade60`, `FUN_004ade70`, `FUN_004ade80` | walks the monster's 9 modifier bytes and calls the client table 0x724e28 + mod x 0x14 at slot 0..4 | its rules::umod handling runs each modifier where its event happens (fight/deaths.cpp, fight/uniques.cpp) |
| `FUN_0058f440`, `FUN_0058f4d0`, `FUN_005a4440`, `FUN_005a46e0` | callers FUN_005421a0 / FUN_005424f0 only (a room's units parked and brought back): copies the mod bytes, name seed, boss flag, superunique row and minion list out and back | keeps a left level's monsters whole (Fight::kept), their mods, leader and minions with them: no inactive-unit record to remake them from |
| `FUN_005a4390` | FUN_005a4270 with event 1 (a mode's start) and 3 (its hit lands), nothing else | its rules::umod handling runs each modifier where its event happens (fight/deaths.cpp, fight/uniques.cpp) |
| `FUN_00642820` | Levels SaveMonsters, asked as a unit's room sleeps: 0 only for the towns and the empty Harem 1 in 1.14d, whose NPCs d2d keeps in npc_states | keeps a left level's monsters whole (Fight::kept) |
| `FUN_00664930` | a part's number of choices (+0x15 + part) and code n of it, bounds checked: container reads | reads MonStats2's look lists into vectors (GameData, gamedata_look.cpp) |
