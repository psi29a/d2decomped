# Necromancer and Amazon skill functions checked (SKILLS/SkillNec.cpp, SKILLS/SkillAma.cpp, issue #1271)

Functions d2d had ported that no oracle ran. Each section names its oracle
(`tools/emu`) and test, and says what they don't cover. All addresses are
game.exe 1.14d.

## Curse lengths: FUN_005c37a0

FUN_005c37a0 takes the difficulty in AL and a length in ESI. It asks
FUN_00611d30(difficulty) for the DifficultyLevels record and returns the
length over its +0x1c (AiCurseDivisor; signed, towards zero). A missing record
or a divisor of 0 gives the length as it is. It takes no random number.

d2d divides `auralen` by `curse_divisor` for Confuse, Attract, Dim Vision and
Terror. `tools/emu/necro_curse_length.py` runs the function (FUN_00611d30
hooked with a made-up record) and freezes `tests/necro_curse_length_cases.inc`;
`test_necro_curse_length` casts those four through `Fight::spot` on the three
difficulties and reads the state's end. They agree. Amplify Damage keeps
`auralen` (the choice of divided curses is skills.md "Curse lengths", not run
here).

Not covered: d2d raises a length under 25 frames to 25 and this function
doesn't; no Necromancer curse in 1.14d gets that low (the shortest here is Dim
Vision's 175 / 4 = 43 at level 1 on Hell). The other two places d2d divides
(deaths.cpp's Dim Vision from a death, tick.cpp) aren't run.

## Confuse: FUN_005c3f20, FUN_005c3de0, FUN_005c3d50, FUN_005c3db0

- **FUN_005c3f20** (do 61) returns 0, having done nothing, for a skill id past
  Skills.txt, an `aurastat1` below -1 or past ItemStatCost, or an
  `auratargetstate` below 0 or past States. Else it sets the caster's +0xc4
  bit 0x40 and walks FUN_0056e780 (round the caster's target point, radius
  `aurarange`, filter `aurafilter`) with FUN_005c3de0, handing it the length
  `auralen` / AiCurseDivisor and the five passive stats at +0x56.
- **FUN_005c3d50** takes a unit that is a monster, evil (FUN_006259b0 0), an
  enemy of the caster (FUN_00554200), alive (FUN_005541b0) and one
  FUN_0056e2f0(unit, 0xb) lets swap AI, in that order.
- **FUN_005c3de0** puts the state (FUN_0056e970, end callback FUN_005c3db0);
  only if that succeeds does it set the passive stats, alignment 1, unit list
  9, the think's kind 3 (FUN_00573090) and event 10 at frame + length.
- **FUN_005c3db0**, the state's end: alignment 0 (FUN_005543b0), the state off
  (FUN_00639db0), off the list (FUN_005b1a90).

No seed function is called. d2d (`Fight::spot`) agrees on whom it takes, the
radius, the alignment, the kind, the length and the empty seed draws:
`tools/emu/necro_confuse.py` runs the four functions and freezes
`tests/necro_confuse_cases.inc`; `test_necro_confuse` casts the same kinds of
monster at three skill levels and difficulties, on the radius and a subtile
past it.

Not covered: the walk's rooms and aurafilter (`area_walk.py`,
`aura_filter.py` run those); d2d's walk takes only targetable monsters, which
filter 2 doesn't ask for; the state's end and curse resistance; the passive
stats (none on Confuse's row).

## Attract: FUN_005c3b90 (0x5c3bcc), FUN_005c3b30, FUN_005c3b00

- **FUN_005c3b90** (do 59) reads the unit cast at (FUN_00553540) and returns
  0 unless FUN_005c31f0 takes it and the row's `aurastat1` and
  `auratargetstate` are in range. FUN_005c31f0, in order: evil (FUN_006259b0
  0), FUN_0056e2f0(unit, 0x13), alive, its room out of town, an enemy of the
  caster. Then the **caster's** +0xc4 |= 0x40, the target's alignment 1, unit
  list 9, FUN_0056e580, the walk FUN_0056e780 (round the caster's target,
  radius `aurarange`, filter `aurafilter`) with FUN_005c3b30, and the state for
  `auralen` / AiCurseDivisor with end callback FUN_005c3b00.
- **FUN_005c3b30** asks **FUN_005c31f0 again** of each unit walked. One it
  takes gets the think's kind 2 (1 for a player cast at) with the target's id
  (FUN_00573090) and event 10 at the state's end.
- **FUN_005c3b00**, the state's end: alignment 0, the state off, off the list.

No seed function is called. `tools/emu/necro_attract.py` runs the three and
freezes `tests/necro_attract_cases.inc`; `test_necro_attract` compares
`Fight::spot` at three levels and difficulties.

d2d's walk asks the same of each monster: alignment 0 (which also makes it the
caster's enemy, FUN_00554200), `swaps_ai` (FUN_0056e2f0), alive, and MonStats
`switchai` (FUN_00573040, the `set` lambda). The town test can't differ: the
monsters walked are the level's, and Attract can't be cast in a town. It asked
alignment 0 and `switchai` only until this check, so a champion, unique,
Possessed or uninterruptable monster went for the lure. A co-op partner casts
through the same `spot`; no merc, pet or Shadow casts Attract; the host runs it
for a joined game (the last three by reading, not a test).

A player can't be cast at: FUN_0056e2f0 passes monsters only (FUN_005dd480
asks unit type 1), so FUN_005c31f0 refuses one and the callback's kind 1 isn't
reached. d2d casts it at monsters only too.

Not covered: the walk's rooms and aurafilter, the state's end.

## Inner Sight and Slow Missiles: FUN_005db1c0, FUN_005db150

- **FUN_005db1c0** (do 6) returns 0 for a skill id past Skills.txt, an
  `auratargetstate` outside States or an `aurastat1` outside ItemStatCost
  (below 0 too). It runs the calcs `auralen`, `aurastatcalc1`, `aurarange` in
  that order and walks FUN_0056b7e0 round the caster (radius `aurarange`,
  filter `aurafilter`, its last-but-two word 1: units with MonStats `noAura`
  are passed by) with FUN_005db150. No AiCurseDivisor.
- **FUN_005db150** puts the state (FUN_0056e970) on the unit: the skill and
  level, `auralen` frames, `aurastat1` with its value, no end callback.

- **The walk** (FUN_0056b7e0, FUN_0056b3e0) takes a monster within the radius
  that the row's filter lets and, with that word 1, has no MonStats `noAura`
  (FUN_00457490 0x1b). The filters are 0x8583 (Inner Sight: living, selectable,
  out of town, enemies) and 0xc583 (Slow Missiles: the same and no bosses,
  0x4000). A converted monster is on the caster's side and passed by.

No seed function is called. `tools/emu/ama_inner_sight.py` runs all four and
freezes `tests/ama_inner_sight_cases.inc` and
`tests/ama_inner_sight_walk_cases.inc`; `test_ama_inner_sight` compares
`Fight::spot`, cast by the player and by the merc (Hireling.txt's Rogue casts
Inner Sight through it). d2d's walk asked only `targetable` and the radius
until this check: Slow Missiles landed on act bosses, and both on converted
and `noAura` monsters. A co-op partner casts through the same `spot` as the
lead player, and the host runs it for a joined game.

**Hostile players aren't taken** (both filters have 0x1). d2d has no place for
this state on another player: `Hero::curses` holds a monster's curse,
`Hero::marks` a missile hit's state, and neither a player's state. It needs a
slot there (fight.hpp), its `armorclass` read into the struck player's defence,
Slow Missiles' effect on that player's missiles, and the state in its view. The
Necromancer's curses (do 30, `aurafilter` 0x3 for Amplify Damage and the rest
of that kind) reach no player in d2d either.

Also not covered: the walk's rooms, the stat's effect on the monster (its
defence, its missiles' speed).

## Impale's price: FUN_005daa40

Impale's start (FUN_005dab40) calls it when its to-hit roll hits, with the
game, `calc2` and `calc3`, the weapon (FUN_00535bc0) in EBX and the player in
ESI. It does nothing for an item that isn't a weapon (FUN_00629bb0 type 45).
A throwing weapon (FUN_006289f0) with quantity (stat 70) above 0 draws once on
the player's seed; under `calc2` %, one is thrown (FUN_0056c3f0). Another with
durability (FUN_00629930) draws once; under `calc2` %, stat 72 loses `calc3`:
above 0 it is set and sent to the client, else the weapon breaks
(FUN_0055f850) with the stat left alone. No other case draws.

d2d's `Fight::impale_wear` agrees: `tools/emu/ama_impale_wear.py` runs the
function (the item tests, stats, throw and break hooked; the draw real) and
freezes `tests/ama_impale_wear_cases.inc`; `test_ama_impale_wear` compares the
seed, the quantity, the durability and the break.

Not covered: which weapon (d2d takes the equipped one in either hand, not
FUN_00535bc0), an indestructible or socketed one (FUN_00629930 is hooked), a
replenishing stack, the start's own roll (FUN_005dab40).

## Fend's start: FUN_005dae30

Start 9. It returns 0 for a skill id past Skills.txt or a caster with no skill
in use (FUN_00620250). The reach is FUN_00622870's weapon range + 4
(FUN_0056e510). With a unit cast at, FUN_0056bc80 counts the units in reach
(filter 0x20003, and FUN_0056bc80's own 0xa783 bits); without one, FUN_0056bd10
picks one and counts them, and with none the count is set to 0 and nothing
else. The count is held to `calc1`, stored on the skill in use (FUN_00644560)
with the target's type and id. No seed function is called.

The walk (FUN_0056b7e0, FUN_0056b3e0, all 0x2a783) counts players too: one
that's an enemy (0x8000), living, in melee (0x20000), over a clear line, out of
town. No merc, pet or Shadow has Fend.

`tools/emu/ama_fend_start.py` runs the function (the walks, the calc and the
setters hooked) and, apart, FUN_0056bc80 with its walk and filter on a player
or a monster; it freezes `tests/ama_fend_start_cases.inc` and
`tests/ama_fend_start_walk_cases.inc`. `test_ama_fend_start` compares
`Fight::start_swing` with monsters and hostile players, cast by the lead player
and by a co-op partner. d2d counted monsters only until this check. In a joined
game the host's swing counts; the joiner's own (shown) is its look.

Not covered: the reach itself (skills.md "the melee skills"), the hits (do 13).
**The hits after the first don't go round players**: d2d's ring is the
monsters' (`Fight::repeat_hit`, `other_target`; players carry no unit id to
order among them), so with a monster and a hostile player in reach a Fend at
the monster hits it twice where game.exe hits each once, and one at a player
keeps to that player. Zeal does the same (`repeat_hit_player`).

## The golems' do: FUN_005c5100

Do 56. It sets the caster's +0xc4 bit 0x40, then does nothing (returns 0) for
skill 0 or a `summon` (+0xbc) that is no MonStats row. A `pettype` (+0xbe) at
or past PetType's row count is taken as 0 and a `summode` (+0xbf) of 16 or
more as 1. The spawn request to FUN_0056d940 carries the caster, the class,
the mode, the pettype and `petmax` (+0xc0, FUN_00646ca0). With no pet made it
returns 0; else FUN_005c50c0 makes its stats, the client is told
(FUN_005531c0, FUN_0053cdf0) and FUN_005b1900 files it. A skill id past
Skills.txt would be read through a null row. No seed function is called here.

d2d's `Fight::summon` agrees on the class guard and `petmax`:
`tools/emu/necro_golem.py` runs the function (every callee hooked) and freezes
`tests/necro_golem_cases.inc`; `test_necro_golem` casts past `petmax`.

Not covered: FUN_0056d940 (d2d places the golem at the cast point; a spawn
that finds no spot fails in game.exe and costs nothing there), the stats
(`summon_stats.py`), Iron Golem's do 57.

## The vines' do: FUN_005c6a80

Do 115 (in SKILLS/SkillNec.cpp's file, the Druid's vines). It returns 0 for a
skill id past Skills.txt, a class from FUN_0056e620 below 0, or a `pettype`
outside PetType. Else the caster's +0xc4 |= 0x40 and FUN_0056d940 is asked for
the pet (mode 8, `petmax` +0xc0). On one made: FUN_005b1900 files it, state
150 (vine_beast) goes on, stat 12 (level) is set to `calc2` (+0x13c) and no
lower than 1, and FUN_005c4470 puts the skill's passives on. It sets no
defence or attack rating. No seed function is called here.

d2d's `Fight::summon` agrees on the level and the untouched defence:
`tools/emu/necro_vine.py` runs the function (every callee hooked) and freezes
`tests/necro_vine_cases.inc`; `test_necro_vine` compares.

Not covered: the spawn (FUN_0056d940), the vine_beast state (States.txt
`setfunc` 11, the client's; d2d puts none), the passives (FUN_005c4470).

## A Blood Golem struck: FUN_005c6690

Aura event function 26 (Skills.txt BloodGolem `auraeventfunc2` and `3`;
pet-ai.md has the rest). For a monster struck by a hit of total above 0 whose
owner lives with at least 1 life: share = total · `Param5` % (FUN_004e6c70,
FUN_00483360), the owner's life becomes max(life − share, 1) and the hit's
total max(total − share, 0). No seed function is called.

`Param5` is 0 in 1.14d, so it changes nothing; d2d has no code for it, so
there is nothing to compare and no C++ test. `tools/emu/necro_blood_golem_struck.py`
runs the function over `Param5` 0 to 150 against a Python reading.

Not covered: the event's dispatch, a `Param5` above 0 in d2d.

## Corpse Explosion's other entry: FUN_005c50b0

A frame and a jump to FUN_005c4df0, the do `corpse_explosion.py` already runs.
`corpse_explosion.py entry` runs its cases through FUN_005c50b0; on 5,288
cases (`gen 5000 1`) its blow, element, walk radius and reach are the do's own
and d2d's (`test_corpse_explosion --corpse-explosion`, game data needed).

Not covered: the walk itself (FUN_0056b7e0) and who calls which entry.
