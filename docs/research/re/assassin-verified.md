# SKILLS\SkillAss.cpp and the charge-ups: ported functions checked against game.exe

Functions d2d had ported with no oracle (issue #1271), run in tools/emu on
game.exe 1.14d and diffed with d2d's port. Each section names its oracle and
what the check does not cover. Background: [skills.md](skills.md) "Charge-ups".

## The release's order (FUN_005d5220)

On a hit record with flag 1, a target (FUN_00553540) in range (FUN_00622c40),
it sets unit flag +0xc4 0x40 and walks the progressive states at the data
tables' +0x16c, which are in state-id order: 122 Tiger Strike, 123 Cobra
Strike, 124 Royal Strike, 125 Fists of Fire, 126 Blades of Ice, 127 Claws of
Thunder. For each one the unit has, the level is the higher of the list's stat
0x15f and the unit's level now (FUN_006442a0), and the count clamped to 1..3
picks `srvprgfunc{count}`; a row with prgstack runs 1..count, setting the
count stat to each in turn. Slots are called (game, unit, skill, level). The
overlay's value (FUN_0045c370) is drawn on a saved copy of the unit's seed, so
the release itself takes no draw. The state comes off whether or not the level
was over 0.

Difference found and fixed: d2d released in the order the charges were gained.
With two or more charge-ups held, their missiles came out in another order and
their seed draws in another sequence. Now `rules::charge_releases`.

Checked: `tools/emu/charge_release.py` (2000 cases over all six states, counts
1 to 3, levels 0, 1, 20 and 25, a missed hit, no target, out of range; every
hooked call's arguments) against `tests/test_charge_release.cpp`;
`tests/game/test_charge_release_order.cpp` runs `Fight::release` itself. The
lead player, a co-op partner, a Shadow and a hostile player's release all go
through `Fight::release`; a joined game shows the host's missiles.

Not covered: the target and range tests, what each srvprgfunc does, the
overlay. d2d queues a `launch`ed missile (Royal Strike's meteor) apart from
the ones it puts straight in the list, so between those two kinds the order in
the list still is not the call order; not traced further.

## What the charges add to the hit (FUN_005d3ac0, FUN_005d3ba0)

Both walk the same states in the same order, and do nothing on a record
without flag 1. Level: the higher of the state's and the unit's now.
FUN_005d3ac0, before the weapon's roll, takes prgdam 1 (FUN_005d3680: ED +=
calc1 x count). FUN_005d3ba0, after it, takes:

- prgdam 2 (FUN_005d3790): FUN_004e6ca0 (Param1 + Param2 x (level - 1)) to
  life leech at 1 charge, life and mana at 2, both doubled at 3.
- prgdam 4 (FUN_005d3970): the element roll FUN_0056e0c0 (minimum plus a draw
  on the unit's seed below maximum minus minimum, no draw when they are
  equal) into the record with its length; cold (EType 4) with 3 charges adds
  length / Param5 to the freeze; record flag |= 0x4000; calc1 over 0, capped
  at 100, moves that share of the physical (FUN_00483360, truncating) into the
  element.

Checked: `tools/emu/charge_damage.py` (2000 records; the element roll, the
division and the element write run for real) against
`tests/test_charge_damage.cpp` (`rules::charge_bonus` summed as
`Fight::add_charges` sums it). They agree on ED, leech, freeze, the converted
share and each element's range.

**Difference, not fixed** (combat.cpp is held by an open PR, #1264): game.exe
rolls each charge's element on its own, in the record, after the gear's
elements are there. d2d's `Fight::add_charges` adds the range, cut to whole
points, to `Fighter::elem`, and `player_blow` rolls gear and charge as one
range. The change it needs:

- `rules::Swing` takes a list of the charges' rolls, each {element, minimum,
  maximum, length}, minimum and maximum in **256ths** (`elem_damage`'s value,
  without `charge_bonus`'s `>> 8`), in the states' id order (122..127, as
  `charge_releases` sorts), not the order gained.
- `Fight::add_charges` (`fight/states.cpp`; the Shadow's calls in
  `fight/pets.cpp` go through it) fills that list instead of adding to
  `fighter.elem`. ED, leech, freeze length, conversion and `cold_len` stay.
- `player_blow` (`rules/combat/combat.cpp`), on a hit, after the
  `fighter.elem` loop, for each entry in order: value = minimum, plus
  `physical_rng(maximum - minimum)` when maximum > minimum (below the
  difference, so the maximum itself never comes; **not** `Rng::range`, which
  is inclusive; no draw when equal). Add it in 256ths to that element's field
  before resistances. A cold one chills as the gear's cold does.

The check: `tools/emu/charge_damage.py`'s draws count (one per range with
maximum > minimum) and `tests/test_charge_damage.cpp`.

Not covered: the calc and element values themselves (hooked), the overlays,
the live blow. prgdam 3 (FUN_005d3880) is never reached: the oracle stops if
any Skills.txt row of 1.14d's has 3 in prgdam (+0x44).

## The releases at the target (FUN_005d4e70, FUN_005d4f40, FUN_005d5010)

Do 37 (Claws of Thunder's third) and 143 (Fists of Fire's first, Royal
Strike's second) step the unit's seed once before they look at anything (LAB_005d4e7a, LAB_005d4f4a);
do 40 (Royal Strike's first) does not. Then each takes the missile for the
charges held (FUN_005d3cf0: `srvmissile` a, b or c; none ends it) and the
target's spot (FUN_0056d2c0). 37 and 143 step the ring by the count's
`prgcalc` (FUN_005d3da0), else `aurarangecalc`; 40 wants a level over 0 and
stands one missile there (FUN_0056ede0). Fists of Fire has no `srvmissilea`,
so its first charge's release is only the seed step.

Difference found and fixed: d2d's 37 and 143 took no step, so every later draw
on the unit's seed (Fists of Fire's own area damage, do 38, comes next) was one
behind.

Checked: `tools/emu/release_ring.py` (2000 cases: the six rows, counts 1 to 3,
levels 0, 1, 20 and 25, no target, missing missiles, every hooked call's
arguments) and `tests/game/test_release_ring_seed.cpp`
(`Fight::release`). The same `Fight::prg` serves the lead player, a co-op
partner and a Shadow.

Not covered: what FUN_0056ede0 makes; the ring loops and path callbacks have
their own sections below. d2d falls back to `prgcalc1` before
`aurarangecalc` when the count's calc is 0; no 1.14d charge-up row has a
`prgcalc1`, so nothing differs.

## Adding a charge (FUN_005d3320)

The end is the game's frame (+0xa8) plus `auralencalc`. With no list for
`aurastate` yet, one is made (FUN_006251f0, kind 2) and only then are stats
0x15e and 0x15f written: skill and level. Every hit moves the end
(FUN_006260b0) and files event 12 there; below 3 charges the count
(`aurastat1`) goes up one, `aurastat2` (progressive_tohit) gains
`aurastatcalc2` (FUN_00627030, added, not set) and the state is set.

Difference found and fixed: d2d kept the highest level of any charge. It showed
only when a later charge was made at a higher level than the first (gear
swapped between hits) and lost again before the finisher.

Checked: `tools/emu/charge_add.py` (1000 runs of one to six hits on the six
rows, levels 1, 20 and 25) and `tests/game/test_charge_level.cpp`
(`Fight::charge`, which serves the player and a Shadow).

Not covered: the calcs' values, the list's end callback, the state code. d2d
computes `aurastatcalc2` once at the release's level instead of summing it at
each charge's; the 1.14d rows' calcs are constants (`par4`).

## The charge-up's do (FUN_005d3490 do 34, FUN_005d35d0 do 35)

No target (FUN_00553540): 0, nothing. Else a record: the roll (FUN_0057ec10)
at the skill's to-hit alone (FUN_006449f0; no stat 0x145), stored
(FUN_0057dbf0) with the row's SrcDam, 0x80 when 0 (128 on all six rows). If
the stored record has its hit flag the charge is added (FUN_005d3320), then
the blow resolves (FUN_0057d4f0). Do 35 is do 34 after setting unit flag +0xc4
0x40, or clearing it when the unit has no inventory or holds two claws (both
ItemTypes 0x2d, distinct) and the sequence event (+0x38 >> 8) is even.

Checked: `tools/emu/charge_hit.py` (2000 dos on the six rows) and, for d2d's
swing, `tests/game/test_charge_level.cpp` (`Fight::skill_swing`: no ED, no
flat damage, SrcDam 128, no kick). d2d adds a charge on a landed blow
(`strike.cpp`, `pets.cpp`), read there and not run by this check.

Not covered: the to-hit's value, the roll, the blow; what reads flag 0x40 and
d2d's choice of hand were not compared.

## Dragon Claw (FUN_005d6340, FUN_005d6200)

Each of the two sequence events: no target, nothing. FUN_005d6200 rolls at the
skill's to-hit plus stat 0x145; on a hit it flags the record |= 2, adds the
charges (FUN_005d3ac0), ED += calc1, the row's element (EType 0 on row 260, so
none), the weapon's share (FUN_0057b7d0, SrcDam 128) and the charges' rest
(FUN_005d3ba0), and stores the record with 0x80. FUN_005d6340 then releases
the charges (FUN_005d5220) **before** it resolves the blow (FUN_0057d4f0), and
clears unit flag +0xc4 0x40 on an even event, sets it on an odd one.

**Difference, not fixed** (strike.cpp and pets.cpp are held by open PRs): d2d
releases after the blow lands for every skill but Attack. The change:

- `fight/strike.cpp`, both `const bool released = finishing && blow.hit &&
  actor->swing_skill == 0;` lines (the blow at a monster and at a hostile
  player): also true when the swing's skill has `srvdofunc ==
  ServerDoFunction::kDragonClaw`, so `release` runs before `land` /
  `land_on_player`. The `!released` release after them then skips it.
- `fight/pets.cpp`, `shadow_cast`'s two hit paths (at a player and at a
  monster) release after `pet_hits_player` / `pet_strike`: for Dragon Claw,
  release first when the blow hit.

Keep it a hit's release only (FUN_005d5220 wants the record's flag 1). It
shows when the release's own damage (Fists of Fire's area hit, Blades of
Ice's) and the claw's blow meet on one target: which of the two gets the kill
and in what order the seeds are drawn. A test: one monster the release alone
kills, a finisher hit that would also kill it; game.exe's kill is the
release's.

Checked: `tools/emu/dragon_claw.py` (1000 dos). d2d was compared by reading.
Not covered: the values of the to-hit, calcs and weapon roll; the other
finishers' order.

## The count's missile (FUN_005d3cf0)

`srvmissile` a, b or c by the state's count, clamped to 1..3 (a row that is
not progressive: a). It runs for real in `tools/emu/release_ring.py`; d2d's
`Fight::prg` picks the same by the release's count (read, and the ring test
for Fists of Fire's missing first missile). Not covered: a non-progressive
row.

## The releases' missiles (FUN_005d4db0, FUN_005d4150, FUN_005d4870, FUN_005d3f90, FUN_005d5080)

`tools/emu/release_missiles.py` runs do 36, 37, 39, 41, 143 and, for the
velocity it shares with 36, do 22 (FUN_005c9b50) on 1.14d's rows, with the
missile's make (FUN_0059fa30) hooked and its params noted; the answers are
replayed against `Fight::prg` and `Fight::fire`
(`tests/game/test_release_missiles.cpp`).

- 37 and 143 walk the same 64 offsets, a circle of 30 (`rules::kReleaseRing`),
  by the step, from the target's spot; 37 writes skill 280's Param2 + 1 to
  every missile's data +0x28, 143 only when its missile is row 568.
- 39 makes radius squared tries and keeps those within the radius; 41 makes
  the count's prgcalc missiles at the spot, each aimed -20..19 an axis.
- **Difference found and fixed:** the argument do 36 and do 22 hand
  FUN_0056d400 is a velocity, FUN_00663270 (Vel + VelLev x level / 8) + calc1,
  not a life. d2d added calc1 to the missiles' frames. Of 1.14d's nova rows
  only Howl has a calc1 (its "velocity adder"), so Howl's ring went out at its
  row's speed for longer instead of faster; the distance covered was the same.
  No charge-up's do 36 row has a calc1.

Not covered: what FUN_0059fa30 makes of its params, points off the map (39's
room find, FUN_00463740, is hooked; d2d drops a missile on a subtile with
collision bit 0x04), and the path callbacks (above).

## Release 37's path callback (FUN_005d40f0)

No missile: nothing. Else the missile's total frames (FUN_0064a300); over 77
they are written back as 77 (FUN_0064a2b0, FUN_0064a330). Its path then takes
type 10 (FUN_00648cf0), those frames (FUN_00648e70) and is built
(FUN_00649970).

Checked: `tools/emu/ring_range.py` (1000 calls, every hooked call's arguments)
and `tests/game/test_release_ring_range.cpp`: `Fight::release`'s
ring missiles die after game.exe's frames. No difference.

Not covered: the path itself, and the frames the missile starts with
(FUN_0056ede0).

## A Dragon Talon kick's record (FUN_005d5880)

To-hit: the skill's (FUN_006449f0) plus stat 0x145; the roll (FUN_0057ec10).
On a hit, the last kick's flag adds result flags 0xc, the record's ED is
Param1 + Param2 x (level - 1), 0 below level 1, and FUN_005d54b0 computes the
damage. Hit or miss, record +0x60 is set to 1 and the record is stored
(FUN_0057dbf0) with the row's SrcDam, 0x80 when 0 (row 255's is 0).

Checked: `tools/emu/talon_kick.py` (1000 kicks, every hooked call's arguments)
and `tests/game/test_talon_kick.cpp` (`Fight::skill_swing`: a kick, ED and
SrcDam at levels 1, 2, 20, 25 and 60). No difference in those.

Not covered: the roll, FUN_005d54b0 (below), the stat 0x145 to-hit in d2d (added with
the charges), the knockback roll (FUN_005d5a30). What FUN_0057dbf0 makes of
record +0x60 is not traced; d2d's swing carries the row's HitClass.

## A kick's damage and Dragon Talon's start (FUN_005d54b0, FUN_005d5970)

The damage: with the record's ED and the kick's percent added to it
(FUN_00646280), each end is the skill's own physical (FUN_00647bc0 /
FUN_00647d00, 256ths) plus that times ED / 100, plus the kick's points x 256
plus that times the percent / 100, each division toward zero. One draw on the
unit's seed below maximum minus minimum, none when that isn't above 0.

The start: no target (FUN_00553540) writes 0 to the skill node's count; out of
reach (FUN_00622c40) does nothing; else the count is calc1 - 1 and the first
kick's record is made (FUN_005d5880), the last one when the count is 0.

Difference found and fixed: `rules::player_blow` scaled a kick's points by
100 + percent in one division, which rounds a percent below 0 the other way: a
256th of a point at times.

Checked: `tools/emu/kick_damage.py` against `tests/test_kick_damage.cpp`
(`player_blow`) and `tests/game/test_talon_start.cpp` (`Fight::start_swing`).

Not covered: a unit with an inventory (the weapon's share and FUN_005d3ba0,
above), what FUN_00646280 sums. d2d's client never starts Dragon Talon without
a target; that case is the oracle's alone.

## The traps' do (FUN_005d6170, FUN_005d5e10)

Unit flag +0xc4 |= 0x40. The point (FUN_0056d2c0), the summon's class
(FUN_0056e620) inside MonStats, petmax (the row's +0xc0). A monster caster is
replaced by its owner (FUN_0058f0d0) until the unit isn't a monster, and with
none nothing is made. The point must be in a room near the owner's
(FUN_00463740) which, unless the row is InTown, isn't a town. FUN_0056d940
makes the unit (owner, class, mode, point, pet type, petmax), FUN_005c49e0
levels it (bonus 0, the skill level), FUN_005c4470 adds the skill's stats.

Checked: `tools/emu/trap_do.py` (1000 dos, every hooked call's arguments) and
`tests/game/test_trap_do.cpp` (`Fight::summon`: one trap at the point, its
level, none without a class). No difference in those. The town and room
refusals sit in d2d's command and cast gates, not in `summon`, and were not
compared.

Not covered: a point of 0 (the unit's own spot), petmax in d2d, the unit flag.

## Blade Shield's start (FUN_005d7a00)

Refused (0, nothing changed) when FUN_006439f0 says no, the count's missile
(FUN_005d3cf0: row 277's `srvmissilea`, 553) is not over 0, `auralencalc` is
not over 0, or `aurastate` (158) is not a state. Else the state's group comes
off (FUN_0056c740), the state goes on (FUN_0056e970: the skill, the level, the
length), and its list takes the aurastats (FUN_005c6cc0), stat 0x15e the skill
and 0x15f the level (FUN_00639e30 sets the state).

Checked: `tools/emu/blade_shield_start.py` (1000 starts, every hooked call's
arguments and the put's record) and `tests/game/test_blade_shield_start.cpp`
(`Fight::start_state`: one state, its level and end, over recasts). Same for
every length over 0; `start_state` would keep an endless state for a length
not over 0, which row 277's (500 + 125 a level) can't give, so it stays.

Not covered: the gate, the group and state code, the aurastats' values; the
Shadow's cast (`shadow_cast`, the same length formula, read only).

## A Mind Blast cast (FUN_005d76e0, FUN_005d7680, FUN_005d7430, FUN_005d72b0)

The point (FUN_0056d2c0), the radius prgcalc (FUN_005d3da0) else
aurarangecalc, then one record on the caster's seed: the physical
(FUN_0056e170) and the element (FUN_0056e0c0: EType stun has no damage, so no
draw), ResultFlags and HitFlags ORed in. The walk (FUN_0056b7e0) runs
FUN_005d7680 per unit: FUN_005d7430 takes it when FUN_005d72b0 does (a
monster, no hireling, evil, swaps its AI, rand(100) on the caster's seed at
most dm(Param5, Param6)), its state 0x35 ending Param3 + rand(Param4) frames on,
a state already there included; else a copy of the record lands
(FUN_0057c6c0, FUN_0057cee0).

Differences found and fixed: d2d rolled the damage once per unit, after its
conversion draw, not once before the walk, so the caster's seed and the damage
differed; and it dropped ResultFlags 9's knockback.

Checked: `tools/emu/mind_blast_cast.py` against
`tests/game/test_mind_blast_cast.cpp` (`Fight::spot`, which serves the player
and a Shadow).

Not covered: the walk's filter and order, the level and life a turned monster
comes down to (turn_good), the blow's own resolve. game.exe holds that life to
1/256 of a point at the least, d2d to a whole point (turn_good's note).

## The end of Mind Blast's conversion (FUN_005d7310)

FUN_005d7430 files this callback on state 0x35; Conversion's own is
FUN_005d01a0. The state comes off (FUN_00639db0). With list 0x6d, the old
level is stat 0xb0 and the old max life >> 8 stat 0xb1: the new life is
FUN_00483360(old max, life >> 8, converted max >> 8), a 32-bit product when it
fits neither large branch ([bugs.md](bugs.md) 61), at least 1, and **no more
than the converted max**. Stats 0xc, 6 and 7 are written and list 0x6d
removed. Then every list with flag 8 goes.

Checked: `tools/emu/mind_blast_end.py` (1000 ends, every hooked call's
arguments, FUN_00483360 for real) against `tests/game/test_mind_blast_end.cpp`
(`end_state`).

Difference found and fixed: d2d did the proportion in 64 bits and from the
life rounded up, keeping the fraction. game.exe takes life >> 8, drops the
fraction, and its product wraps: old max x life over 2^31 (both about 46000,
Hell's bigger monsters) ends the monster at 1 life. `end_state` now calls
`rules::mul_div`; FUN_005d01a0 (read) takes the same call, so Conversion's end
changes with it. It runs on the monster, whoever turned it (lead, partner,
Shadow); a joined game has the host's.

**Difference, not fixed** (strike.cpp and ai/units.hpp are held by open PRs):
the clamp. A full-life monster out-levelling the caster ends at the converted
max (old max x caster level / its level), not its old max; FUN_005d01a0 has no
clamp. d2d files Mind Blast's state as the Conversion skill's
(`strike.cpp`, `spot`'s `kMindBlast` branch), so `end_state` can't tell them
apart. The change: a `bool clamp_life` in `Monster::SkillState`
(`ai/units.hpp`), set on the state Mind Blast pushes (not on one already
there: game.exe keeps the first list's callback), and in `end_state`
(`states.cpp`), before the max is restored, hold the new life to
`monster.stats.hit_points`. It shows on any monster Mind Blast turns that is
above the caster's level.

FUN_005d01a0 (run by the same oracle, with no clamp; its flag 8 lists go only
with list 0x6d) differs from it twice more, neither in d2d:
- It holds the new life to no minimum (0x5d022f..0x5d0245): life under one
  point ends at 0 and a wrapped product can end below 0. d2d keeps at least 1.
- It writes stat 7 as stat 0xb1 with no `<< 8` (0x5d0251..0x5d025a), where
  FUN_005d7310 shifts it: read alone, a max life 256 times too small. What the
  game then does with such a monster isn't traced.

Not covered: what the hooked calls do.

## Not checked yet

FUN_005d3880 (prgdam 3): no Skills.txt row of 1.14d's has it.
