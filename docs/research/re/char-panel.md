# Character panel — game.exe 1.14d

The stats page ('C'). Art: `data\global\ui\PANEL\invchar6.dc6` frames
0..3 (2x2: 256+64 wide, 256+176 tall); frames 4..7 are the inventory.
In 800x600 the left panels sit at x 80..400, y 60 (the inventory, a right
panel, at 400..720 per inventory.txt).

Layout is two tables in game.exe, panel-relative, text centred in
`[x0, x1]` around `y`:

- **Labels** at `0x724818`, 15 records of 18 bytes
  `{u32 x0, u32 y, u32 x1, u16 string id, u32 strlen+1}`:
  Level 0xfd9 (11..52, 44), Experience 0xfda (65..180, 44), Next Level
  0xfdb (193..308, 44), Strength 0xfdc (10..73, 97), Dexterity 0xfde
  (10..73, 160), Defense 0xfe0 (174..268, 207), Vitality 0xfe2 (10..73,
  245), Stamina 0xfe3, Life 0xfe4, Energy 0xfe5, Mana 0xfe6, and the four
  resistances 0xfe7..0xfea ("Fire\nResistance" — two lines).
- **Values** at `0x724928`, 18 records of 16 bytes
  `{u32 x0, u32 y, u32 x1, u32 stat id}`: level 12, experience 13, next
  level 30, str 0, dex 2, defence 31, vit 3, stamina 10/11, life 6/7,
  energy 1, mana 8/9, resistances 39/43/41/45.

Stats 0..15 come straight from the save's `gf` section (d2s_items.hpp
`parse_stats`; life/mana/stamina are 8.8 fixed point); 30, 31 and the
resistances are computed from experience.txt and equipment.

Found by searching game.exe for the label string IDs (Strength 0xfdc,
Dexterity 0xfde, Vitality 0xfe2 within a few bytes of each other).

## Drawing (FUN_004a7d00)

Every string is centred in its box as `x0 + (x1 - x0 + 1 - w) / 2`
(left-aligned at `x0` when it doesn't fit); `y` is the baseline — font
DC6 cells blit bottom-anchored like any DC6 (font6 cells are 11 px tall,
baseline on row 8; font16 16 px, row 14), so the cell top is
`y - cell_height + 1`, not `y - tbl_height`.

- **Labels**: font 6 (`font6`). A label with a `\n` (the resistances)
  draws its two halves at `y - 4` and `y + 4`.
- **Name**: box 13..161, baseline 25; font16, font8 when the name is 12–13
  chars, font6 at 14+. **Class**: font16, box 193..311, baseline 25.
- **Values**: font16. Life/mana/stamina/defence drop to font8 when > 999
  or at least as wide as the box. Each value is the unit's full stat
  (FUN_00625480: gear, passives and states), so an aura, curse, shrine or
  potion shows. Colour (`local_8`): the attributes and the maxima 3 blue
  when the full value beats the base (FUN_006253b0), 1 red when below.
  Defense and the resistances take a state's States.txt colour: blue for
  armblue / rfblue / rcblue / rlblue / rpblue, red for the reds (red wins);
  defense is also blue with state 0x65 (holyshield) and an item in hand
  (FUN_0063c8f0). A resistance at its cap is 4 gold unless blue; one below
  0 is red.
- **State colour lists**: the States.txt loader (FUN_00618100) maps each
  flag to a bit: damblue 7, damred 8, attblue 9, attred 0xa, armblue 0x13,
  rfblue 0x14, rcblue 0x15, rlblue 0x16, rpblue 0x17, stambarblue 0x18,
  armred 0x19, rfred 0x1a, rcred 0x1b, rlred 0x1c, rpred 0x1d. Bit n's
  states are a list at data tables +0xcc + 4n, and FUN_0063a130 (through
  FUN_0063a380.. / FUN_0063a550..) asks whether any is on the unit. Each
  panel read matches its name: defense +0x118 / +0x130, fire +0x11c /
  +0x134, cold +0x120 / +0x138, lightning +0x124 / +0x13c, poison +0x128 /
  +0x140, damage +0xe8 / +0xec, attack rating +0xf0 / +0xf4.
- **Next level** (30): experience.txt row `<level>` (same for every
  class); blank at max level.
- **Resistances**: stat + difficulty penalty (expansion: DifficultyLevels
  `ResistPenalty`, 0/-40/-100; classic: hard-coded 0/-20/-50), clamped to
  `[-100, min(75 + max-res stat, 95)]`.

The save's active difficulty is the `difficulty[3]` byte at d2s 0xA8
with bit 0x80 set.

## Attack blocks (FUN_004eda20 -> FUN_004ed570, UI\SkillDesc.cpp)

FUN_004a7d00 calls FUN_004eda20(player): the left skill (FUN_00620190 ->
FUN_00643930, skill list +8) as block 0, the right (FUN_006201d0 ->
FUN_00643960, +0xc) as block 6. Boxes `{x0, y, x1}` (i32) at 0x72d840,
six per block, panel coordinates with the same y base as the values:

| rec | left | right | what |
|---|---|---|---|
| +0 | 162, 93, 258 | 162, 117, 258 | name |
| +1 | 162, 101, 258 | 162, 125, 258 | "Damage" (0xfdd) |
| +2 | 263, 98, 307 | 263, 122, 307 | damage value |
| +3 | 162, 160, 270 | 162, 184, 270 | attack rating label |
| +4 | 162, 163, 270 | 162, 187, 270 | unused |
| +5 | 270, 160, 310 | 270, 184, 310 | attack rating value |

Languages 6..9 move records 0 and 6 up a pixel once (0x72d844 / 0x72d88c;
d2d: `language_raises_text`).

- **Name**: SkillDesc `str alt` (FUN_004e6e30: +0xe; 0x1506 "an evil
  force" if missing), upper-cased through the table at 0x730578
  (FUN_00452180), font6, colour 0. Always drawn.
- **Gate**: damage needs SkillDesc `descdam` (+0x12) with a handler in
  the table at 0x72d768; the rating needs `descatt` (+0x14) with one in
  0x72d7f8. Both need FUN_004d9fc0 (usable) in {0, 1, 6, 8}.
- **Damage**: "Damage" in font6 at +1, then the descdam handler draws the
  value at +2 through FUN_004e96e0: max raised to min + 1 if not above
  it, `"%d-%d"` (`"%s%d-%dK"` / `"%s%dK-%dK"` past 9999, each K figure
  `(value + 500) / 1000`, the `%s` the empty string at 0x6cc837: the byte
  before "Diablo 2.EXE" at 0x6cc838 in game-strings.tsv); font16, or
  font6 one pixel up when 11/7 of its font6 width overflows `x1 - x0`.
  - 1 (0x4ea170; Attack): two weapons (FUN_006235a0: barbarian /
    assassin) -> FUN_004e99f0, else FUN_004ea010.
  - 7 (0x4ea010; Jab, Bash ..): FUN_004e86f0 the weapon (stats 21/22,
    23/24 two-handed, 1-2 + 1/+2 barehanded; floors 1 / 2) x (100 + 18 /
    17 + % ) / 100 + 111 + `ddam calc2`, where % = `ddam calc1` + 25 +
    the weapon mastery (FUN_00645830) + str x StrBonus + dex x DexBonus
    (all strength barehanded), at least -90; FUN_004e89a0 its elements
    (table 0x6dbee4: fire 48/49 colour 1, lightning 50/51 colour 9, cold
    54/55 and magic 52/53 colour 3, each with its mastery, min kept <=
    max; poison 57/58 x 59 >> 8 colour 2), then min >= 1, max >= min + 1;
    plus the skill's MinDam (FUN_00647bc0) and EMin with mastery
    (FUN_00644d50), both >> 8.
  - 5 (0x4ead60; Fire Bolt, Magic Arrow ..): colour by EType
    (FUN_004e6fb0: fire 1, lightning 9, cold / magic 3, poison 2), SrcDam
    / 128 of the weapon's (FUN_004e9660), the skill's MinDam and EMin
    (x ELen for poison, FUN_00644f20, no floor: a length of 0 shows none).
    FUN_004e9660 runs FUN_004e86f0 and FUN_004e89a0 on its own sums, so
    the weapon's elements recolour the line (004e8b37) and damblue /
    damred win last (004e8d58). 1 and 7 don't multiply poison by ELen.
    Oracle: `tools/emu/panel_damage.py`.
  - 8 (0x4eb290; Inferno, Arctic Blast, Inferno Sentry): EMin / EMax with
    mastery x `ddam calc1` x 25 / `ddam calc2` >> 8 (FUN_00646d00 on
    SkillDesc +0x18 / +0x1c, each 0 taken as 1); colour by EType; no
    weapon.
  - 9 (0x4eb390; Blaze, Fire Wall, Firestorm): (MinDam << HitShift, no
    level brackets, + EMin with mastery) x 75 >> 8, the same for the max;
    colour by EType; then the weapon's share as 5.
  - 24 (0x4eae70; Blade Fury): 5's sum in another order (MinDam, the
    weapon's share, EMin).
  - 14 (0x4eb940; Hunger): FUN_004e86f0 with no ddam calcs (pushes 0 at
    0x4eb960), then each end + end x Skills +0x158 (Param5, -75) / 100,
    the row found through the data tables ([0x744304] +0xb98, id from
    FUN_00643ce0; IMUL 0x51eb851f, truncated: 0x4eb9c4..0x4eb9f9), then
    FUN_004e89a0 and one value (FUN_004e96e0). Oracle:
    `tools/emu/panel_damage.py`.
  - 23 (0x4eaf90; Rabies): 17's (0x4ebd50) with no ddam calcs (0 pushed
    at 0x4eafbb, EAX 0); both push share 0x80 to FUN_004e86f0 (0x4eafb5 /
    0x4ebdbc: the weapon unscaled whatever the row's SrcDam, Rabies' 0),
    then FUN_004e72d0's element (poison x ELen) under it.
  - 15 (0x4eba30; Dragon Talon, Dragon Flight): the % is FUN_004e6ff0
    (the charge-ups' share: each listed skill's charges stat 0x15f x its
    ln12, data +0x16c) + FUN_004e6ca0's ln12 (Param1 + Param2 x (lvl - 1)),
    colour 3 when not 0. FUN_00646280 from 0 with that % in (stat 137, the
    boots' mindam / maxdam, their Str / DexBonus + stat 25 at least -90, +
    stat 17, the weapon's stats off), then each end kick + MulDiv(kick, %
    out, 100) + (MinDam / MaxDam >> 8) + MulDiv(that, the skill's %, 100)
    (0x4ebab7..0x4ebb00), + FUN_004e7120's adds; one value.
  - The charge-ups: FUN_004e6ff0 sums, over the listed states (data
    +0x16c / +0x170) the player has, ln12 (FUN_004e6ca0, ECX stat 0x15e's
    row, EDX stat 0x15f the level, 0x4e70e4) x the row's first aurastat
    (+0x54, the charges) for a prgdam-1 row (+0x44: Tiger Strike).
    FUN_004e86f0 adds it to the % when the skill's flag +4 & 8 is set
    (finishing: the field entry at 0x6165b7, bit 3 at 0x6165c7; Attack and
    the Dragon skills), colour 3. FUN_004e7120 adds each one's SkillDesc
    p<n>dmmin / p<n>dmmax (+0x24 / +0x30 + 4n, FUN_00646d00) at n = its
    charges clamped 1..3, colour by p<n>dmelem (+0x1f + n, 1..0xc,
    FUN_004e6fb0); without a SkillDesc row EMin / EMax with mastery >> 8.
    FUN_004e89a0 calls it after its clamp, for a finisher only; 15 calls
    it itself. d2d: `PanelUnit::charges`.
  - 16 (0x4ebb50; Dragon Tail): EType's colour (FUN_004e6fb0); 15's sum
    with FUN_004e6ff0's share alone as the skill's % (no ln12) and
    FUN_00647bc0 / FUN_00647d00's last argument 0; each end + MulDiv(end,
    calc1, 100) (FUN_00646ca0 on +0x138); then with an inventory the
    wielded weapon's and the other hand's weapon's (type 0x2d, usable,
    stats active) stats off (FUN_00627910), FUN_004e89a0, the wielded
    one's back on; one value. d2d: the panel's kick fighter
    (`PanelUnit::kick`), the wielded weapon off only.
- **Attack rating**: the descatt handler fills (ar, colour, ar2, colour2).
  When either is set: `"%s\nAttack Rating"` (0xfdf; 0xfe1 `"%s\nRating"`
  for skill 0, Attack) with the upper-cased name, font6, halves at y-4 /
  y+4 of +3. One value (FUN_004e9940): `%d` at +5, font16, font8 from
  1000. Two (FUN_004e9870, dual wield): font6 at y-6 / y+2 (y-7 for
  languages 6..9).
  - 5 (0x4e9040; the Assassin's kicks): FUN_00622560 `(dex - 7) x 5 + 19 +
    ToHitFactor` with the wielded weapon's stats off (FUN_00627910 at
    0x4e9091), x (1 + (119, read after they're back on, + the skill's ToHit,
    FUN_006449f0) %), + 325 when the skill's flag is set (colour 3).
  - 1 (0x4e9000; the bows, Bash, Jab, Whirlwind) and 2 (0x4e9510; Attack):
    FUN_004e8ec0 on the wielded weapon, its stats on and the weapon mastery %
    (FUN_00645830, stat 342) in; 0 for weapon type 0x26. 2 with two weapons:
    FUN_004e93a0, each hand with its own item (and mastery).
  `tools/emu/panel_damage.py` runs all five.
  - 3 (0x4e9590, FUN_004e9160) throws, 4 (0x4e95c0) the other hand.
  - FUN_004e8ec0 and FUN_004e9040 add the unit's stat 0x145 (325,
    progressive_tohit) to the % for a finishing skill (+4 & 8), colour 3;
    FUN_004e9160 doesn't. Oracle: `tools/emu/panel_damage.py` (ratings).
    d2d: `PanelUnit::progressive_tohit`.
  - Colour 3 / 1 when the states (FUN_0063a3c0 / FUN_0063a3e0, damage:
    FUN_0063a380 / FUN_0063a3a0) say so.
- Hover tooltips (chance to hit / be hit): FUN_004a7340, FUN_004a74a0,
  FUN_004a7ae0, FUN_004a7180.

d2d: `rules::attack_line` (components/rules/combat/skills.hpp) computes the
numbers on the server in `Fight::update_fighters` from the Fighter
(`phys_lo/hi/pct`, `elem`, `ar_base/pct`), `skill_tohit`, `skill_phys`,
`elem_damage`; they reach the client in the View
(`View::panel`, section 0, with the rest of the panel's numbers) and
`draw_char_panel` draws them. The weapon damage takes damblue / damred
(FUN_004e86f0, and again after the elements in FUN_004e89a0), the attack
rating attblue / attred (FUN_004e9040 / FUN_004e8ec0); red wins.
Not done: the tooltips. (Barehanded strength is in: `PanelUnit::armed`,
`test_panel_hands`.)

## Attack-rating getter and its helpers (FUN_004eda80, cited)

Traced from the decompile alone (no emulator run): every claim below is
cited, not proven. Calling conventions are as Ghidra shows them (fastcall
register arguments are partly dropped), so argument order is a reading.

- **`FUN_004a89d0` (skill_desc_record, 69 bytes)**: a Skills.txt row index
  -> its SkillDesc record. With `tables` = the pointer stored at 0x744304,
  every `[tables+X]` below is the dword read there. Rejects an index outside
  `[0, [tables+0xba0])` or a zero record, reads the short at Skills record
  `+0x194` (record = `[tables+0xb98] + index*0x23c`; the same field
  skills.md:1486 names `SkillDesc`), rejects it outside
  `[0, [tables+0xb94])` and returns `[tables+0xb8c] + desc*0x120`, else 0. Callers: `FUN_004ab7e0`,
  `FUN_004abc30`, `FUN_004e7120`, `FUN_004e85c0`, `FUN_004ea010`,
  `FUN_004eda80`, `FUN_004ec040`. The oracle `tools/emu/skill_tips.py:48`
  already uses it as "no SkillDesc row" (0). d2d: not ported; it
  joins Skills.txt `skilldesc` to SkillDesc.txt by name (`components/game/gamedata/gamedata_load.cpp:488`,
  `:509`, `:566`), which looks like the same row; no oracle run, so not proven.
- **`FUN_00620190` (left_skill, 56 bytes)**: a null argument is fatal, not a
  0: it fetches string 0x641 (`FUN_00408090`), prints it with `FUN_00408a60`
  to the log at `DAT_006cc837`, and exits through `FUN_00681e09(-1)`. Otherwise
  it tail-calls `FUN_00643930` (the left skill, list +8; named in
  names.tsv:122). d2d reads the same, cited from the decompile, no oracle run (`components/game/world/commands.cpp:364`,
  `components/rules/ai/pets.cpp:33`); it has no fatal path (its callers check the
  player first, as far as read). The register that carries the argument is not in the decompile
  (a unit whose skill list `FUN_00643930` reads is likely; not seen).
- **`FUN_006201d0` (right_skill, 56 bytes)**: the same shape as `FUN_00620190`
  with string 0x64a, tail-calling `FUN_00643960` (the right skill, list +0xc;
  names.tsv:123). d2d reads the same, cited from the decompile, no oracle run (`components/rules/ai/pets.cpp:33`); same note on
  the fatal path.
- **`FUN_00644140` (skill_record, 10 bytes)**: a skill entry -> the dword at
  its +0, or 0 for a null entry. `tools/emu/cast_mana.py:86` hooks it as "the
  Skills.txt record of that skill", and `FUN_004eda80` calls
  `FUN_004a89d0` right after it, but the decompile drops the register argument,
  so what is passed (this dword, or a Skills row index read from it) is not
  traced; `FUN_004a89d0` takes an index, not a record pointer (`FUN_004ea010`
  passes the id short `*param_3`). d2d: not ported (it keeps the
  record by id).
- **`FUN_006442a0` (skill_level, 94 bytes)**: (unit, skill entry, with_items).
  0 for a null unit or entry. Level = entry `+0x28`; when `with_items` is
  set and entry `+0x34` is -1 (no points of its own) `FUN_00644180(entry)`
  (the item / stat bonuses) is added. Negative -> 0, then capped at
  `FUN_00611830(0)` (a level at or past it returns that value). d2d reads the same, cited from the decompile, no oracle run,
  with the use: `components/game/skill_text.hpp:467` (flag 1 vs 0 = item
  levels), `components/rules/monsters/monsters.cpp:236`; the cap is not modelled in
  d2d's `skill_level` users (`grep -n FUN_006442a0 components/rules/monsters/monsters.hpp`),
  probably harmless (the cap's value was not read here).
- **`FUN_0044dcc0` (is_expansion, 6 bytes)**: returns the dword `DAT_007a04f4`.
  `tools/emu/skill_tips.py:28` sets it to 1 for "an expansion game", and
  `tools/emu/_hire_probe.py:25` does the same. Callers include
  `FUN_00455f20`, `FUN_00456300`, `FUN_004567f0`, `FUN_00456970`,
  `FUN_00456d80`, `FUN_004a7d00`. d2d: not ported by name (the panel's classic / expansion
  resistance penalty split above is the likely use; not checked per call).
- **`FUN_004eda80` (skill_attack_rating, 171 bytes)**: (player, hand) -> the
  first attack-rating value the skill's `descatt` handler writes, 0 if none.
  Null player -> 0. Hand 0 picks `d2d_right_skill`, non-zero
  `d2d_left_skill` (so the flag reads "left?", the reverse of the call
  order in `FUN_004eda20`). Then: skill record = `FUN_00644140(skill)`,
  0 -> 0; SkillDesc = `FUN_004a89d0`, 0 -> 0; `descatt` = ushort at
  SkillDesc `+0x14`. If it is below 0x48 and the table slot
  `0x72d7f8 + descatt*4` is non-zero: level = `FUN_006442a0(player, skill, 1)`
  (items counted) and the handler is called
  `(record, level, &ar, &colour, &ar2, &colour2)`; the result is `ar`
  (zero-initialised). This is the gate char-panel.md already gives
  ("`descatt` (+0x14) with one in 0x72d7f8"), as a callable. Only caller:
  `FUN_004a7d00`, twice (`:181` / `:183` in the decompile), each result
  into `FUN_004a7340` (the chance-to-hit hover), then `FUN_004a7ae0`. d2d:
  not ported as a function; `rules::attack_line` computes the number only
  for descatt 1, 2 and 5 (`components/rules/combat/skills.cpp:281`); for descatt 3
  and 4, whose handlers are listed above, it leaves the rating 0. d2d draws no chance-to-hit hover (tooltips are
  listed as not done above). The 0x48 bound is
  loose (bugs.md 65). Which register holds which argument is read from d2d's
  naming of the two skill wrappers, not from the asm.
- **`FUN_004e7120` (damage_add_listed_skills, 429 bytes)**: `(unit, &min, &max,
  &colour)`, always returns 1; adds skill-sourced damage onto the numbers
  `FUN_004e89a0` / `FUN_004eba30` (its only callers) already hold. Walks the
  short array at `[0x744304]+0x16c` (count: short at `+0x170`). For each id:
  `FUN_00639df0(unit, id)` must pass (unit type 0 / 1 / 3, id below the
  table count at `+0xc4`), `FUN_006256b0(unit, id)` gives a stat list,
  whose stat 0x15e (350) is a Skills row (`> 0`, below `+0xba0`) and stat
  0x15f (351) a level (`> 0`); the record's short at `+0x54` must index a
  table of `+0xbd4` entries and that stat on the list (`FUN_00625d00`) be `> 0`
  (it is the third value, called 1 / 2 / 3 below). With a SkillDesc
  (`FUN_004a89d0`): the third value is clamped to 1..3 (`< 2` -> 1, `> 2` -> 3)
  and `FUN_00646d00(unit, SkillDesc[+0x20 + n*4], row, level)` is added to
  min and `[+0x2c + n*4]` to max; if the byte at `SkillDesc +0x1f + n` is 1..12
  the colour is `FUN_004e6fb0` of it (the EType -> colour map, char-panel.md
  above). Without one: `FUN_00644d50` / `FUN_00644e40(unit, row, level, 1) >> 8`
  (EMin / EMax with mastery) are added instead. What the list at `+0x16c`
  holds is not identified here (stats 350 / 351 are not named in
  `ItemStatCost` by this trace). d2d: not ported; `elem_damage` covers the
  weapon and skill elements only, so a skill granted this way adds nothing in
  d2d's panel (not checked in play).
- **`FUN_004ec040` (desc_damage_handler_18, 66 bytes)**: referenced only as
  data at `0x72d7b0` (game-calls.tsv: `0072d7b0 004ec040 data`), which is slot
  (0x72d7b0 - 0x72d768) / 4 = 18 of the descdam table at 0x72d768. Body: two
  arguments must be non-null and `FUN_004a89d0` must find a SkillDesc, then it
  forwards to `FUN_004ea010` (descdam 7, the weapon-damage handler), so
  descdam 18 draws like 7 once its gate passes. Royal Strike is SkillDesc.txt's
  only descdam 18 row. d2d: `rules::attack_line` takes 18 as 7
  (`tools/emu/panel_damage.py` runs it). `0x72d7b0` is a data slot, not a
  function: nothing to trace there.

## Stat point buttons (FUN_004a7720 press, FUN_004a78c0 release)

Shown while stat 4 (unspent stat points) is non-zero. Table at `0x724a48`,
4 records of 14 bytes `{u32 x, u32 y, u32 pressed, u16 stat}`, panel
coordinates, y = the button's bottom:

| x | y | stat |
|---|---|------|
| 117 | 105 | 0 strength |
| 117 | 167 | 2 dexterity |
| 117 | 253 | 3 vitality |
| 117 | 315 | 1 energy |

- **Hit box**: x in (x, x+40), y in (y-22, y). Press sets `pressed`;
  release on the same button sends packet `0x3a` with the u16
  `stat | (count-1) << 8` (FUN_004785b0): count 1, or with Shift held
  every unspent point in batches of 32.
- **Art** (FUN_004a7d00): `PANEL\levelsocket` frame 0 at (x+5, y+5), then
  `PANEL\level` (loaded by FUN_004a6460, also the HUD's "new stats"
  button) frame `pressed` at (x+8, y+1); DC6s anchor bottom-left.
- **Points box**: `PANEL\skillpoints` (FUN_004967f0 loads it into
  0x7bef20) at (3, 364); strings 0xfeb / 0xfec ("Stat Points" /
  "Remaining") in font6 centred in 11..88 at baselines 355 / 363; the count
  in font16 centred in 92..127 at baseline 360.

What a point does is the server's: d2d adds CharStats' per-point gains
(`LifePerVitality`, `StaminaPerVitality`, `ManaPerMagic`, in quarter
points) to current and max — `components/rules` `spend_stat_points`. The
0x3a handler itself isn't traced yet. In a joined game the packet goes to
the host too (`c2s::stat_points`).

## Level up: the New Stats / New Skills buttons, the sound

**Server** (`FUN_00570880`, from the experience add `FUN_0057e510` →
`FUN_0057eb10`): level (stat 12) from experience (`FUN_00611860`),
stat 0x1e the next threshold; per level gained max life / stamina / mana
+= CharStats bytes +0x43 / +0x44 / +0x45 (×64), stat 4 += StatPerLevel
(+0x50), stat 5 += 1. Then **life to its max if above 0
(`FUN_00625d10`), mana and stamina to theirs (`FUN_00625d60` /
`FUN_00625db0`)**. `FUN_00553380(unit, 2, unit)` queues unit sound
event 2 (unit +0x6e = 2, +0x70 = the player, flag 0x400 at +0xc4); every
client gets packet 0x75 with the new level (`FUN_005538d0(…,
FUN_00570850)` → `FUN_0053da90`); items re-checked (`FUN_0055f500`).

**Sound**: the update pass sees flag 0x400 and `FUN_00571740` sends
S→C 0x2C (builder `FUN_0053d780`) to the levelling player only. Client:
`0x45e110` → `FUN_004cbde0`; a player's code outside 10..0x12 /
0x54..0x5d goes to `FUN_004cb9c0`, whose switch (`0x4cbc55`, table
`0x4cbd7c`) maps 2 → Sounds.txt 7 `cursor_level_up` (cursor\levelup.wav),
EDX 0: not placed (1 → 0xeb, 3..6 → 0xa..0xd). The merc's level up is
code 0x5b → Sounds.txt 8 at the player. Packet 0x5D also plays 7 for
some quest states (`FUN_004a2cb0`); that's the quests'.

**No overlay**: nothing visual. Overlay.txt, States.txt and Missiles.txt
have no level-up row, no LvlUp / LevelUp .dcc is in the MPQs, and the
client's stat 12 handler (`FUN_0045d3b0` → `FUN_004c1bc0` →
`FUN_004c1350`) only re-checks item requirements.

**Buttons** (UI 6 stats, UI 7 skills; art `Panel\Level` → `0x7c02dc`,
`Panel\Levelsocket` → `0x7c02e0`, loaded by `FUN_004a6460`).
`FUN_004a64c0` each frame (not with UI 0xb up): UI 6 off when stat 4 = 0,
on when ≠ 0 and the character panel (UI 2) is shut; UI 7 off when
stat 5 ≤ 0, on when > 0 and the tree (UI 4) is shut. The panel state
`FUN_0045ae90`: 1 right open, 2 left, 3 both.

| | stats `FUN_004a6b30` | skills `FUN_004a6e60` |
|---|---|---|
| hidden (held flag cleared) | `FUN_004a6a00`: both sides, UI 2, UI 0xc (store), UI 0x16 with 1 or 4 | `FUN_004a6d50`: both sides, UI 4, UI 0xc, UI 0x16 with 1 |
| socket x | 40; W/2+40 with a left panel | W−73; W−W/2−73 with a right panel |
| label | string 3986, bottom H−142 | 3987 |
| hit box (`FUN_004a6580` / `FUN_004a6630`) | x < mx < x+34, H−139 < my < H−102 | x < mx < x+33, H−138 < my < H−102 |
| held flag | `0x7c02e4` | `0x7c02e8` |

UI 0x16 is the party, a left panel (menu.md), and UI 1 / 4 are the right
ones, so its rows are a both-sides case the first test already hides;
d2d's `level_buttons` keeps only the both-sides test for them.

The label (`FUN_00502320`, colour 0, the frame's current font) is
centred on the socket: x + 1 + socketW/2 − textW/2; drawn always. Then
levelsocket frame 0 at (x, bottom H−105), level frame 0, or 1 while held
and under the cursor, at (x+3, bottom H−109). Press over it
(`FUN_004a66e0` / `FUN_004a6790`): held, Sounds.txt 4
cursor_button_click. Release still over it (`FUN_004a6840` /
`FUN_004a6920`): UI 6 off and UI 2 on (the character panel) / UI 7 off
and UI 4 on (the tree); any release lets go. With `FUN_004f5160` = 2 the
buttons sit on the control panel instead (`FUN_004a6a70` /
`FUN_004a6da0`, hit `FUN_004a65e0` / `FUN_004a6690`: W/2−194 / W/2+163,
bottom H−8, frame 2 with no points, a hover tooltip at H−50); the clicks'
tables (`0x6d5fe8`, `0x6d600c`) are registered with UI 6 / 7 (`0x4557f1`,
`0x45581b`), so only while there are points. d2d: `level_buttons`' `on_panel`.

## The HUD: globes, experience, run / walk, stamina

`FUN_00499450` draws the control panel in order: `FUN_004983d0` (frames),
`FUN_00496f80` life globe, `FUN_00497110` mana globe, `FUN_00498ea0`
experience bar, `FUN_00497480` run button, `FUN_004975b0` stamina bar,
`FUN_004977c0` mini-panel button, then the belt / skill area. Shown
values go through `FUN_00496dd0` (EAX the stat: 6 life, 8 mana, 10
stamina; max `FUN_00625d10` / `FUN_00625d60` / `FUN_00625db0`; max 0
shows 0), a glide kept per stat in 16 bytes at 0x7bef30 + 0x10 n: +0 the
last value V, +4 the frame it came (t1), +8 the value it glides from F,
+0xc that glide's start t0. The frame is `FUN_0044da90` (DAT_007a0498).
With cur the stat now (256ths):
1. frame < 2: V = F = cur.
2. Life only: cur < V (a loss) sets V = F = cur, t1 = t0 = frame.
3. cur ≠ V: if |V − cur| < max / 8 (signed, rounded toward 0) then t0 =
   t1 and F = cur at max, else F = V; otherwise F = cur and t0 = frame.
   Then V = cur, t1 = frame.
4. dur = t1 − t0 clamped to 7..15 frames. With cur > 0, frame − t1 < dur
   and V ≠ F: shown = F + trunc((frame − t1 + 1) / dur × (V − F)) (x87,
   `_ftol` 0x682fd0), else cur. Then clamped to 0..max.
So a small rise or fall (under an eighth of max) glides over 7..15
frames; a big change, and any life loss, shows at once.

**Life globe** (`FUN_00496f80`): rows = cur × 80 / max; 1 row becomes 2
while not dead (mode 0x11). `hlthmana` frame 2 with state 2 (poison),
else 0, at x 0x1d, bottom H−0xd. With state 100 (a healing potion) a
preview fill up to stat 0x4a × 80 / 100 rows, at most 80, in frame 0
(not poison's 2), draw mode 0, from the fill's rows up, drawn before the
fill (draw mode 5) and only when it reaches higher; mana the same with
state 0x6a / stat 0x1a (`FUN_00497110`, frame 1, x W−0x6f). It reads the
client's player (`FUN_00463dd0`, `FUN_00625480`: its stats and gear).
There stat 0x4a / 0x1a is no regen: S->C 0x18's two 7-bit fields
(`FUN_0045d9b0` sets them with `FUN_00627260`) carry what the server works
out for the potion's end, as a percent of the max:
- life (`FUN_005485b0`): with state 100 on, ((the state's own hpregen
  (`FUN_00625d00`) × its frames to go (end `FUN_00626090` − the game's
  frame +0xa8) + life) >> 8) × 100 / (max life >> 8);
- mana (`FUN_00548640`): with state 0x6a, (frames to go × (manarecovery in
  all + (stat 0x1b + 100) × the steady rate / 100) + mana) × 100 / max mana,
  the steady rate max(max / (CharStats +0x3a × 25, or 7500), 1);
- then the low byte, 100 when that's past 100 (600 % sends 88); 0 without
  the state.

Both in 32-bit signed arithmetic (imul, sar, idiv: each product wraps,
the division truncates). Oracle: `tools/emu/end_percent.py` runs both on
the same cases as `test_hud_globe` (its fixture `end_percent_cases.inc`).
`FUN_00548760` (the server's life update, from `FUN_0052d980` as each
client's buffer is flushed) sends 0x18 rather than 0x95 / 0x96 when either
percent changed. Unforced it goes only once life (whole points) is off by
10 % of max from what it sent last, and not to 0 from above; it's forced
once the client's +0x1b0 reaches 20 (10 with +0x1b8 set, not traced), a
count of the player's frames (`FUN_005380d0` adds one) that goes back to
0 whenever the update goes; the join forces one (`FUN_00539760`). So the
preview can lag behind the potion by up to 20 frames. The gear's hpregen / manarecovery
add to the client's sum, so replenish life lifts the preview a little.
(Neither stat has Send Bits, ItemStatCost rows 74 / 26, so 0xa8 can't
carry the state's own rate: the reader `FUN_0045ee20` stops at such a stat.)

**Experience** (`FUN_00498ea0`): lvl stat 12, exp stat 13; next / prev =
`FUN_00611800(class, lvl)` / `(class, lvl − 1)` (experience.txt). If next
> prev: num = exp − prev (0 below), den = next − prev, both >> 7 when
num > 0x226b901; width = num × 0x77 / den, 0 past 0x77. Below the max
level (`FUN_00611830`) and width > 0, two lines (`FUN_004f6380`) from
W/2−0x90 to +width at H−0x26 and H−0x25, palette index 0xff. Hover
x W/2−0x92..W/2−0x17, y H−0x2b..H−0x22: string 0x1043 "Experience: %u /
%u" (exp, next), centred on W/2−0x92, bottom H−0x33.

**Hover texts.** `FUN_00502280(text, x, y, centred)` doesn't draw: it
keeps the text in one buffer (0x841ec8) and its place (0x8426c8..d8).
`FUN_00456ee0` empties it as the frame starts (`FUN_00502280(0, 0, 0)`)
and draws it near the end with `FUN_00503000`, after the panels and the
mini-panel (`FUN_0047f710`). So the experience, run and stamina texts, and
the mini-panel's tooltips, sit over everything the frame drew before.

**Run button** (`FUN_00497480`, `Panel\runbutton` → `0x7bef0c`): frame 0
walking, 2 running, +1 while held (`0x7befd8`) and under the cursor; x
W/2−0x91, bottom H−10. Hit box `FUN_00497440`: x W/2−0x91..W/2−0x80, y
H−0x1c..H−8. Hover tooltip `FUN_00497300`: 0x1053 "Run" plus 0x1052 " (%s)"
for each key bound to hotkey 0x23, centred on W/2−0x91, bottom H−0x17.
Mouse down (`FUN_00499500`, only below H−0x30): held, Sounds.txt 4
(`FUN_004b9a00`). Mouse up (`FUN_004996a0`): over it, the run flag
(`0x7a0660`) toggles, `FUN_0044be80(!FUN_0044be90())`.

**Stamina bar** (`FUN_004975b0`): colours `FUN_004fb180(r, g, b)` red
(ff, 0, 0), gold (f4, c0, 4c), blue (0, 0, ff) (the palette as RGB).
max = `FUN_00625db0`; over max + 5, or state 0x18: max = cur, blue.
width = cur × 0x66 / max (0 with max < 1); red under 0x19. Rect
(`FUN_0046efd0` → `FUN_004f6300`) at (W/2−0x7f, H−0x1b), width × 0x12,
draw mode 2. Hover x W/2−0x7f..W/2−0x19, y H−0x1b..H−9: 0x1044 "Stamina:
%d / %d" (cur >> 8, max >> 8; past max, or state 0x88, cur = max in
colour 3), centred on W/2−0x4c, bottom H−0x34.

**Globe text** (`FUN_00498120`, from `FUN_00456ee0` at 0x457104): with
"Show HP Text" (`0x7befdc`) or the cursor in x 0x1e..0x6e, y
H−0x4b..H−0xf: 0x1045 "Life: %d / %d" (cur >> 8, at least 1 alive), plain
(`FUN_00502320`), centred on 0x41, bottom H−0x5f; mana 0x1046 with
`0x7befe0` or x W−0x6f..W−0x1f, centred on W−0x50. A click on a globe
(`FUN_00499500`) toggles its flag (registry "Show HP Text" / "Show MP
Text"), unless no player or a dead one (`FUN_00463df0`, mode 0x11) or
`0x7a0620` is set (not traced); `FUN_004967f0` reads both values when the
HUD loads at the game's start.
It draws on the spot, and `FUN_00456ee0` calls it after the New Stats /
New Skills buttons (`FUN_004a6a70` or `FUN_004a6b30`, then `FUN_004a6da0`
or `FUN_004a6e60`), so the text goes over them; the kept hover texts
(`FUN_00503000`) come later still. d2d: `Hud::globe_texts`, drawn by
`draw_globe_texts` after the level buttons and the mini-panel.

**Durability alerts** (`FUN_00497fe0`, from `FUN_00456ee0` at 0x456f89
while UI 1, 0xc and 0xe are shut, before the automap `FUN_0045ad60`).
The body slots at `0x7223e8`, in order: 1 head, 3 torso, 8 belt, 9 feet,
10 gloves, 4 right hand, 5 left hand (`FUN_0063bde0`: the item there).
A slot is low when its item has durability (`FUN_00629930`: Items
`+0x112` set, `+0x113` nodurability clear, a max, stat 0x98 under 1), is
not stackable (`FUN_006289f0`, Items `+0x132`), has a max
(`FUN_00625e00`) and stat 0x48 × 100 / max (imul, idiv) is 20 or under.
With no slot low nothing draws. Otherwise each slot draws one icon
(`FUN_00497cf0`; EAX state, ECX quiver, EDX shield, the slot on the
stack): an empty hand nothing, any other empty slot state 0; an item
without durability or stackable state 0, quiver and shield 0 (unasked);
else quiver = its ItemTypes Quiver (`FUN_0062e740`, `+0xe`), shield = of
type 0x33 (`FUN_00629bb0`; ItemTypes row 51 is `shld`), and state 2 at
0 % or under, 1 at 20 % or under, 0 above (0 with max 0). The frame of
`Panel\DuroIcon` (`0x6d9f88`, loaded into `0x7bef60` by `FUN_004967f0`;
33 frames, 48 × 64) is state × 11 plus, by the jump table at `0x497dd4`:
head 1, torso 4, belt 2, feet 3, gloves 0; right hand 10 with a quiver,
else 7 with a shield, else 6; left hand 9, 5, 8 the same way. Quivers
have no durability in 1.14d's tables, so 9 and 10 never draw: a quiver
in the left hand shows frame 8. Drawn (`FUN_004f6480`, colour -1, mode 1:
half over what's there, `blit_half_at_anchor`)
by the bottom-left at x = width − 0x3c (`0x71146c`), bottom 0x6e; with
the automap up (UI 10, `FUN_004538d0`) at bottom 0x8c, or 0xb7 when
`FUN_0047a560` finds a player hostile to us. Checked against game.exe by
`tools/emu/durability_alerts.py` (22000 cases, seeds 1 and 7, all match).

d2d: `rules::durability_slot` / `durability_icons`
(durability_alert.hpp), built each frame in `ClientSession::draw` and
drawn by `draw_durability_icons` (panels.cpp) before the automap. The
hostile shift reads `View::hostile_to_us`: the host's relations, any
player's bit 8 toward ours (`FUN_0047a560`'s `FUN_004dc440(record, local,
8)`), on the wire with the View (`test_hostility_world`).

**Ammunition alerts** (`FUN_00497e00`, from `FUN_00456ee0` right after the
durability alerts and under the same gate). It clears the six column bytes
at `0x7befb4`, then:

1. The mismatch, one icon (frame 2): either hand's item (slots 4 and 5,
   `FUN_0063bde0`) has an ItemTypes Shoots (`FUN_0062e6f0`, `+0xc`) and the
   other hand is empty or not of that type (`FUN_00629bb0`).
2. Slots 4 and 5 (`0x722374`, count `0x72237c`), each with an item whose
   Items qntwarning (`FUN_00629800`, `+0x136`) is not 0: its row of the
   table at `0x722380` (five rows of five dwords, count `0x7223e4`: the
   qntwarning, the first frame, three limits). The total is the item's
   quantity (stat 0x46) and, unless it is magic or better (`FUN_0062a0f0`,
   quality 4..9), that of every other item in the inventory walk
   (`FUN_0063b2c0`, `FUN_0063dfa0`) on page 0 (`FUN_00628250`) with the same
   Items `+0x80` (the code). A worn item's page is 0xff (`FUN_00562a30`), so the
   other hand's stack and the swap weapons' don't count. The total is compared
   unsigned: at or under the third limit the frame + 2, the second + 1, the
   first + 0, above it none.

| qntwarning | items (1.14d's tables) | frame | limits |
|---|---|---|---|
| 1 | arrows, bolts | 0 | 50, 25, 10 |
| 2 | javelins, throwing spears | 3 | 15, 10, 5 |
| 3 | throwing potions | 6 | 5, 4, 2 |
| 4 | throwing knives | 9 | 15, 10, 5 |
| 5 | throwing axes | 12 | 5, 4, 2 |

`FUN_00497c50` draws the frame of `Panel\Invwarn` (`0x6d9f98`, loaded into
`0x7bef24` by `FUN_004967f0`; 24 frames, 40 × 41) by the bottom-left at
x = width − 0x37 less 0x28 for each column taken before it, bottom 0x9b;
with the automap up 0xb9, or 0xe4 when `FUN_0047a560` finds a player
hostile to us (`FUN_004f6480`, colour -1, mode 5). Checked against game.exe
by `tools/emu/ammo_alerts.py` (22000 cases, seeds 1 and 7, all match).

d2d: `rules::ammo_hand` / `ammo_stacks` / `ammo_icons` (ammo_alert.hpp),
built each frame in `ClientSession::draw` and drawn by `draw_ammo_icons`
(panels.cpp) after the durability alerts.

**Stamina** (server). Regen `FUN_00580500` each frame (`FUN_00580810`
event 3, after life `FUN_00580610` and mana `FUN_005806f0`): by mode
(unit+0x10) 1 / 5 shift 8; 2 shift 9 but none below 256; 6 shift 9;
others none unless staminarecoverybonus (stat 28) ≥ 1000 (then 8). Below
max: add = max >> shift, + add × bonus / 100, capped at max. Drain
`FUN_0057f240` from the run frame `FUN_00580c20` (mode 3): none in town
(`FUN_0061ab00`); CharStats RunDrain (+0x42) × 2, × (armor.txt speed
(Items +0xd8) / 10 + 1) with body armor (location 3), − stat 0x9a ×
drain / 100, at least 1; at 0 it returns 0 and `FUN_0057f090` walks
(mode 2, 6 in town): a move runs only with stamina ≠ 0.

d2d: `rules::stamina_drain` / `stamina_regen` (combat.hpp) from
`World::stamina_frame`, each 40 ms frame; `draw_hud` (panels.cpp) with
the poison frame, bars, run button and texts; the button's press /
release in `ClientSession::update`. The potion preview from `View::life_preview` /
`mana_preview` (`World::view`: what `rules::life_update_frame`, run
each 40 ms frame by `World::life_update_frame`, last sent, plus the gear's
regen);
the globe click (`rules::globe_clicked`, hud_globe.hpp) saves d2d.cfg's
`show_hp_text` / `show_mp_text` in place of the registry. The bars' hover
texts go to `Hud::hovers`, drawn after the mini-panel (`draw_hud_hovers`).

## Stat totals and ItemStatCost ops (FUN_00626200)

`FUN_00626200(ECX statlist, EDX stat << 16 | param)` is a stat's total.
It starts from `FUN_00624fe0`, the stat summed over the unit's stat
lists (its own, the items', the states'), with no ops. If the
ItemStatCost record (0x144 bytes, table at `[0x744304] + 0xbcc`;
`op` +0x54, `op param` +0x55, `op base` +0x56, `op stat1..3` +0x58)
has ops onto it (+0x52), it walks the 16 six-byte entries at +0xe0
(the source stat at -2, its op at +2, its param at +3). The two that
matter for the maxima:

- op 8 / 9 (energy → max mana, vitality → max life / stamina): adds
  CharStats' per-point byte (+0x48 mana, +0x46 life, +0x47 stamina) ×
  (the source's total − the unit's own value) × 0x40. Only the
  attribute *above* the character's own counts: the own points' share
  is already in the saved maximum.
- op 11 (item_maxhp_percent 76, item_maxmana_percent 77; players and
  monsters only): adds `FUN_00483360(raw, pct, 100)`, a 64-bit-safe
  raw × pct / 100. Here raw is the no-op sum above, and pct is the % stat's
  total, so the items' % and Battle Orders' state % add up into one
  percentage of one base. The op 8 share is not in raw.
- op 1 (skill_staminapercent 162, skill_passive_staminapercent 163, onto
  maxstamina): the same `d2d_rules_mul_div(raw, pct, 100)` of the no-op
  sum, for a unit that isn't an item (an item's list takes its own value,
  `FUN_006253b0`), each entry on its own. Battle Orders, Vigor and Werewolf
  give 162 by their states, Increased Stamina 163 as a passive. d2d:
  `Fight::update_fighters` (`stamina_share`), the case in
  `tests/game/test_game.cpp`.
- op 2 (the per-level stats, ItemStatCost rows 216..250 but the
  item-local 214, 215, 218, 219 (op 4 / 5), 0x6262bc..0x626328): for a
  list whose unit is a player or monster (+8 type 0 / 1), the op base
  (`level`, `FUN_00624f60` on the unit's own list) >> the base's ValShift
  (+0x18); over 0, with the source's total (the whole unit's, every
  item summed first) not 0, adds (total x base) >> op param (32-bit
  IMUL, SAR). The param is 3 (eighths) but for to-hit, to-hit % and
  the demon / undead to-hit (224, 225, 245, 246: halves). An item's stat
  is << its ValShift in memory: 216 / 217 (8) land in maxhp / maxmana's
  256ths whole, 242 (0) as 256ths (bugs.md #160). `FUN_006266c0` stores
  each total (`FUN_00625150`) and recomputes the targets (+0x58), and
  `FUN_00625480` / `FUN_00625500` read them back (`FUN_00624f60`), so the
  damage's str / dex (`FUN_0057b420`), the attack rating (`FUN_00622560`),
  block (`FUN_00622720`), magic / gold find (`FUN_005585d0`,
  `FUN_005589a0`) see the gear's and the per-level shares. d2d:
  `rules::add_per_level` (per_level.cpp) on `panel_stats`'s sum (the
  maxima's in `PanelStats::per_level_max`, joined to `Fight::item_max`
  outside op 11's base), `player_fighter`'s (again for the kick and the
  panel's base with the weapon's stats off), the merc's gear at its
  level and the killer's finds (`Loot::drop`); `make_fighter` adds the
  sum's str / dex to the saved ones. test_per_level,
  test_per_level_panel, test_gear_attributes.

Checked live 2026-10-19: Miriam (sorceress, 409 own max mana, +466 flat
from charms, rings, belt and boots, +27 energy, +42% from belt and
gloves): (409 + 466) × 42% = 367, + 875 + 54 = 1296, the game.exe
host's figure.

d2d: `panel_stats` (character.hpp) sums the items' 76 / 77 into
`PanelStats::max_percent` and their flat +life / +mana into `max_flat`;
`Fight::update_fighters` takes one % of own + flat, split into the
items' part (`item_max`) and Battle Orders' (`bo_life` / `bo_mana`).

## Inventory and panel chrome (checked live vs a 1.14d host, 2026-10-25)

- **Empty body slots** (`FUN_0048edf0`, art loaded by `FUN_004868b0`, `.\UI\inv.cpp`):
  `PANEL\inv_armor` (torso), `inv_belt`, `inv_boots`, `inv_helm_glove` (1 head, 0 gloves),
  `inv_ring_amulet` (0 neck, 1 rings), `inv_weapons` (hands; none beside a weapon held
  two-handed, `FUN_0063d340` == 2). Each at the slot box's left + dx, bottom + dy from
  0x7220b0 (torso 2,-2; belt 0,-1; feet -1,-4; head 0,-1; gloves -1,-2; neck / rings 0,-1;
  hands 0,-2), +4 / -4 for weapon set II.
- **A body slot's box under the mouse** (`FUN_004873a0` walks the box table at 0x7bcc58,
  stride 0x14, {left, right, top, bottom}, and passes the index to `FUN_00487230`; EAX the
  inventory, EBX the player). With an item on the cursor (`FUN_0063c1e0`): the box index to
  0x7bcc20, the highlight 0x721e4c / 0x721e50 to -1, no hovered item (0x7bcbf4 / 0x7bcbf8 0),
  0x7bcbe8 1. Else the item in that slot (`FUN_0063bde0`), except on box 4 or 5 while the
  hands wield two-handed (`FUN_0063d340` == 2) with an item in either: `first` is the right
  hand's, else the left's. A full box shows `first` unless either is of type xbow
  (`FUN_00629bb0` 0x23) or bow (0x1b), which keep their own; an empty one shows `first` only in
  panel mode 4 (0x7bcbf0: a store's repair button on), else nothing. A hovered item sets
  0x7bcbf4 / 0x7bcbf8 and 0x7bcbe8 1; a new one takes its box's centre x and top / bottom as the
  highlight (0x721e3c..0x721e48). d2d: `rules::arm_box_item` (`wear.hpp`), the inventory hover
  (`draw_inventory`) and the repair click (`update.cpp`); `tools/emu/arm_box.py
  --mutation-check`, `test_arm_box`.
- **Grid colours** (`FUN_00483ff0` -> `FUN_004839d0`): every cell of an item filled with
  draw mode 0 (25 % over what's there): `DAT_007bcad8[kind]` = nearest palette colour of
  (0x80,0,0) red, (0,0x80,0) green, (0,0,0x80) blue, (0x80,0x80,0), (0x80,0x40,0x40)
  (`FUN_00483960`: 0x08, 0x76, 0xea, 0x7e, 0x4d). The item under the cursor
  (`0x7bcbf4`, and `0x7bcbe4` nonzero: `FUN_00487000` sets both when the hand is
  empty) is kind 1, except cursor mode 8 (`DAT_007a6af0`, `FUN_00468830`) with
  Items.txt Transmogrify clear (`FUN_0062a0a0`, `+0x139`), which is kind 0
  (`0x48417a`). Mode 8 never happens: only `FUN_00468040` sets it (EDX
  non-zero gives 8, else 7), its two calls (`0x488c96`, `0x488fda`) both
  clear EDX first, and every other store to `DAT_007a6af0` is 1..6
  (stubs.md). Otherwise kind 0 when `FUN_0062eaf0` fails, item flag 0x4
  (`FUN_006280a0` at `0x48424f`), `FUN_004c2240` at `0x48425a` (ECX is the item:
  `FUN_00625760(item, 2)`, a child stat list whose flags have bit 2, or the
  client player in state 0x36), or `FUN_0062a4e0` returns 0 (flags 0x100 /
  0x4000); kind 4 when flag 0x10 is clear; kind 2 otherwise, but 0 for a spent
  quest consumable (items +0x12a set and `FUN_00483f80`, on the client's quest words,
  `FUN_004b32d0` / `FUN_0065c310`: `ass` the Book of Skill unless word 9 bit 5, `xyz` the
  Potion of Life unless word 0x14 bit 5, `tr2` the Scroll of Resistance unless word 0x25
  has bit 8 and not bit 7).
  Measured: red (42,6,6) / blue (12,6,32) over (8,8,8), i.e. RGB 25 %.
  d2d: `tint_cells` (panels.hpp). Green is the loaded palette's nearest of
  (0, 0x80, 0). The draw passes the cell under the mouse when the list has no
  cursor item. Flag 0x4 and the two `FUN_004c2240` inputs are arguments;
  state 0x36 is `View::uninterruptable`. Cursor mode 8 is not applied.
  The flag-2 child list (`FUN_00625760(item, 2)`) is made by `FUN_004c21f0`
  (ECX the item): unless the item already has a list for state 0x36
  (`FUN_006256b0`), a new one (`FUN_006251f0(0, 2, 0xc, type, id)`: flags 2,
  expiry field 0xc) with state word 0x36 (`FUN_006252d0`) and removal callback
  `0x4c21e0` (clears state 0x36 on the unit); it is not hung on a unit. Its
  callers (`game-calls.tsv`): `0x487740` (the grid's click, at 0x487830 and
  0x4878fb with ECX = the clicked item; it first returns 0 when
  `FUN_004c2240` reports the item), `0x48a730`, `0x48b7c0`, `0x48ffe0`,
  `0x490780`, `0x490ba0`, `0x490fc0`, `0x4912a0`, `0x498870`, `0x498a90`; the
  other handlers were not read for what they do with it. A second click on
  the item in `0x487740` is refused, so it shows red and is inert until the
  list is gone. `FUN_006251f0` puts its third argument in the list's
  `+0x18`, and the client's per-frame unit pass (`FUN_00465aa0` ->
  `FUN_00463cc0` / `FUN_00463c90` -> `FUN_00480810`, whose type switch
  has items, case 4) first calls `FUN_00627460(unit, 0)`, which takes 1
  off `+0x18` of each flag-2 list and frees it below 1 (`0x62749b`): the
  mark is on for the 12 client frames after the use. The grid walk only takes
  nodes with `FUN_0063e020` == 1, so the item on the cursor (`d2s` location 4)
  is never tinted; d2d keeps it in `View::held`, not in the list, and
  `session/draw.cpp` passes no mouse while it is held, so no cell goes green
  (`FUN_00487000` leaves `0x7bcbe4` clear with an item in hand). In
  `FUN_00487740` the mark goes on in two branches: the Cube's right-click
  (`0x487830`, after `FUN_00478680`) and a use sent as C->S 0x20
  (`0x4878fb`, after `FUN_004786d0`); a book (`trs`, `bks`, `bkd`) only
  selects its text. d2d: the session's `use_marks`
  (`rules::use_marks.hpp`, `tests/test_use_marks.cpp`) marks an item on
  `cmd::UseItem`, refuses a second use while marked, and counts down each
  client frame; `draw_inventory` passes it to `tint_cells` as
  `stat_list_flag_2`; the Cube's right-click (session/update.cpp) marks it
  the same way. Not ported: the other callers above (not read).
  The same tint covers the stash and the Cube: in their states
  `FUN_0048edf0` sets `0x7bcc04` (the grid) to 4 and calls `FUN_00483ff0`
  (0x48f2ef..0x48f2fc, the stash) or to 3 (the Cube, while no Transmute
  flash runs: `0x7bcc10` clear or `0x7bcc14` past 0xd), before the
  inventory's grid 0. d2d: `draw_storage` with the Hud (`tint_cells`);
  the Cube's flash wait is a `ponytail:` there.
- **800x600 border** (`FUN_00499450`, mode 2): `PANEL\800BorderFrame` frames 0..4 round a
  left panel (`FUN_00498630`), 5..9 a right one (`FUN_00498700`), before the panels.
- **Close buttons**: `PANEL\buysellbtn` 10 (11 held): the inventory's at W - 80 - 0x12e,
  H - 0x7c; the character panel's at 80 + 0x80, H - 0x78 (bottom-left anchored).
- **"Entering ..." art** (`FUN_00455510`): on a level change (not the game's first), 2000 ms
  of `DATA\LOCAL\UI\<lang>\ACT<n>\<Levels.txt EntryFile>` (EXPANSION past level 108), its
  frames side by side centred at W/2 - 1, bottom H/2 - 0x8c, drawn by `FUN_00502680(y, 1,
  5, 1)` → `FUN_004f64b0` in text colour 1 (red: the PL2's last 13 x 256 bytes are the text
  colours' index shifts, 1 the second; a 1.14d screenshot's red matches it); table 0x70f860 swaps in
  A1Q1 (Den, quest 1) / A1Q5 (Tower, quest 5) while that quest's open in this game
  (`FUN_004b92e0`: S->C 0x5e's bytes). `DAT_007befec` (set to 0x3c on a level change in
  `FUN_00499450`) is never read.

## Retail control restoration after controller UI changes

The added always-visible Character shortcut at the main bar was untraced and
is removed. The original control-panel art, mini-panel Character action and
conditional New Stats notification above remain. The existing New Stats
conditions are supported by the local read of `FUN_004a64c0`: UI 6 is turned
on for nonzero stat 4 when UI 2 is closed and is turned off again at zero.
Its draw and release conditions are the existing traced ones above. No new
pixel-perfect parity claim is made for the whole HUD.

The keyboard integration check verifies no invented Character action at the
old added location with zero points, then verifies the New Stats button opens
Character with points available. Retail skill-tree close placement is separately
oracle-checked in skill-tree.md.

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_00487990`, `FUN_004879d0` | the hover's kept item and box cleared | works the hovered item out again each frame |
| `FUN_004a7aa0` | 0x724826's 15 label widths measured once | measures the character panel's labels as it draws them |
