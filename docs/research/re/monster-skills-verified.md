# Monster skills: ported functions checked against game.exe

Functions d2d had ported with no oracle (issue #1271), from SKILLS\SkillMonst.cpp,
SKILLS\SkillBar.cpp and SKILLS\SkillDruid.cpp, run in tools/emu on game.exe
1.14d and diffed with d2d's port. Each section names its oracle and what the
check does not cover. Background: [skills.md](skills.md),
[skill-functions.md](skill-functions.md), [monster-ai.md](monster-ai.md).

## Where a Nest's young come out (FUN_005cbd10, FUN_005cbe00)

The start never reads the point Nest was cast at. FUN_0056e620 sends a monster
to FUN_0063ea70, which gives the MonStats spawn class (+0x20), the caster's
spot plus spawnx / spawny (+0x22 / +0x23, signed) and spawnmode (+0x24). They
go into the skill's record, the spot is stamped (mask 0x100) with no
free-spot search, and the do spawns within 1 of the stored spot.

Difference found and fixed: d2d raised Blood Raven's zombies off her target
(her think casts at a point) and a vile mother's young at the point her think
picked. Both now come out round the caster.

Checked: `tools/emu/monsk_nest.py` (600 casts: random spots, aimed points and
offsets, with and without a young made; every hooked call's arguments);
`tests/game/test_nest_birth_spot.cpp` runs `monster_update` on 40 of game.exe's
answers for Blood Raven's and a vile mother's cast. The start takes no seed
draw. The host runs the cast, whoever it fights; a joined game shows the
host's monsters. Not covered: FUN_005b2f20's free-spot search
(tools/emu/monsters.py), the overlay, the thinks that choose to cast.

## Quick Strike's missile (FUN_005cbf90)

The do takes the unit's target (FUN_00553540), drops the pair's combat record
and fires the skill row's srvmissilea (+0x48) at the skill's level
(FUN_0056ecb0), or for a monster with a negative one the mode's missile.

d2d fires the monster's MissA1 at its MissA level. For the only user, Blood
Raven, both are raven1 at level 1. No change.

Checked: `tools/emu/srvdo_quick_strike.py --mutation-check` (runs the parent;
callees hooked). No C++ test: d2d takes another route to the same missile.

## Diablo's run (FUN_005cd380)

On frame Param3 the do puts max(calc1 << 8, 0x100) x velocitypercent (stat
0x43) / 100 on the path (FUN_00483360) and runs it; Diablo's stat 0x43 is 75
as made (FUN_00573cb0). On an event-1 row with the target in reach
(FUN_00622c40) it builds the record itself and applies it (FUN_0057c6c0).

Differences found and fixed: the strike drew Diablo's critical hit (MonStats
Crit 5: one more draw on his seed, and sometimes double damage), which the do
never does (FUN_005a5560 is reached from the record builders FUN_0056b9c0,
FUN_0057b7d0 and FUN_005ad730, none of which it calls). And d2d summed the run's percent from 100, so Diablo
ran about a third too fast (100 for 75).

Checked: `tools/emu/monsk_diab_run.py` (3000 calls over every branch; every
hooked call's arguments; the row's Param2..6 and flags written by the oracle);
`tests/game/test_diab_run.cpp` moves `monster_update` at 40 of game.exe's
velocities and checks the strike's draws. The do takes no seed draw outside the strike's rolls. The run is
the host's, whoever he runs at (the lead or a co-op partner); a joined game
shows the host's Diablo. Not covered: the path finding and the run's end, the
sequence's event column, the strike's rolls and reductions. A whirl's step
(FUN_005d8f50) still sums from 100 in d2d: not traced.

## Spider and the firestorm wall (FUN_005ccfa0, FUN_005cd1c0, FUN_005cd110)

The Finger Mages' do makes one srvmissilea at its target, or at its path's
point without one, at the skill's level (record flags 3). It evaluates calc1
into the record's +0x34, which FUN_0059fa30 reads only under flag 8, so calc1
has no effect. DiabWall's do makes calc1 makers (flags 0x21) at the spot
FUN_0056d2c0 gives, each with its index and the callback FUN_005cd110: 77
frames at most, a seed {path target x + index, 666}, and on a draw of 20 or
more of 100 path type 10 (the wiggle). d2d matches. No change.

Checked: `tools/emu/monsk_missile_casts.py` (400 Spider casts, 200 wall casts,
3000 callbacks); `tests/game/test_diab_wall_wiggle.cpp` runs `missile_fly` on
60 of game.exe's callbacks, `tests/game/test_monster_missile_casts.cpp` runs
`monster_update` for both casts. Not covered: FUN_0059fa30's making of the
missile, the wiggle's points, the Spider bolt's homing (missile do 11, whose
target d2d keeps from the cast while game.exe reads the owner's when the path
has none: not traced further).

## Fire Claws (FUN_005c7e00)

The start takes the target (FUN_00553540), rolls to-hit (FUN_0056e680, which
ORs the row's ResultFlags into a hit's), and on a hit adds flags 2 and the
row's, its hit class, calc1 as the record's damage %, the physical at the row's
SrcDam (FUN_0057b7d0), the element (FUN_0056e0c0), and applies it
(FUN_0057dbf0, 0x80). d2d matches. No change.

Checked: `tools/emu/monsk_druid_strikes.py` (hits, misses, no target; every
hooked call's arguments); `tests/game/test_fire_claws_swing.cpp` runs
`Fight::swing` on 40 of game.exe's answers. The swing is the acting player's,
lead or co-op partner; no monster casts it, and a joined game sends it to the
host. Not covered: the to-hit, the physical and element rolls.

## Hunger (FUN_005c7f10): d2d differs, not fixed

The do takes the target, rolls to-hit, builds the finished physical damage
(FUN_0057b7d0: enhanced damage, strength, a critical hit, conversion) and the
element, then adds muldiv(physical, calc1, 100) to the record's physical
(+0x8). calc2 and calc3 are added to its life and mana steal (+0x38 / +0x3c).
calc1 is -75 at every level (Param5), so Hunger does a quarter of the finished
physical.

d2d adds calc1 to the enhanced damage % instead (`Fight::build_blow`,
components/game/fight/strike.cpp), so a Druid with damage bonuses loses far
less: at +200 % (weapon and strength together) Hunger does 225/300 = 75 % of
a plain hit, against game.exe's 25 %.

The change needed, in files another pull request holds: a `phys_more` percent
on `rules::Swing`; `rules::player_blow`'s record applying
`phys += muldiv(phys, phys_more, 100)` once the physical is finished (after
the critical hit and the conversion); and `build_blow` setting it to calc1 in
place of `ed_pct +=`. The life and mana steal stay.

Checked: `tools/emu/monsk_druid_strikes.py` (the same run). No C++ test: it
would fail until the change.

## Berserk (FUN_005d97f0)

The start takes the target, rolls to-hit (FUN_0057ec10 with FUN_006449f0's
rating), and on a hit sets calc1 as the record's damage %, and with an EType
writes calc4 as the converted % (+0x68), the type (+0x65) only when calc4 is
over 0. It applies the record at the row's SrcDam, 0x80 when 0. Hit or miss it
then puts the aurastate on for calc2 frames, 10 when calc2 is 0 or less, or
renews the one already there. d2d's swing and state length match.

One difference, not fixed: game.exe puts the state on at the skill's start,
d2d on the swing's action frame (`components/game/fight/strike.cpp`, a file
another pull request holds; the change is to call `Fight::self_state` where
the swing starts). In play the defense penalty starts a few frames later in
d2d.

Checked: `tools/emu/monsk_bar_skills.py`; `tests/game/test_berserk_swing.cpp`
runs `Fight::swing` and `Fight::self_state` on 40 of game.exe's answers. No
monster casts it. Not covered: the to-hit, the apply, the state's aurastats,
the moment the state starts.

## A leap's hit (FUN_005d9c80)

The Leap start (FUN_005d9d50) calls it for a monster with a target: the A1
swing's stats (FUN_005a4f50 mode 4), the swing (FUN_005a5490), its reactions
(FUN_0057d4f0), and the target's type and id into the skill's record. d2d
strikes once at the Leap's first event row with the monster's A1 swing. No
change.

Checked: `tools/emu/monsk_bar_skills.py`; `tests/game/test_leap_hit.cpp` runs
`monster_update` through seq_leaperleap and counts one hit. Not covered: the
swing's to-hit and reach (FUN_005a5490), where d2d uses its one melee reach
for every monster.

## The Whirlwind's end (FUN_005d9460)

It clears the skill's flags and state 0x36, stops the move (FUN_00571b70),
unmarks the point when given one, restores the path's collision (0x100 and
mask 0x3c01 for a monster, 0x80 and 0x1c09 for a player), and takes off the
row's aurastate and its stat list. It files no think. d2d ends a whirl by
clearing `whirl` and setting NU: it keeps no collision mask, state or mark for
a whirl, so there is nothing to diff.

Checked: `tools/emu/monsk_bar_skills.py`. No C++ test. Not covered: its caller
FUN_005d9580, and so the think that follows.

## Jump's do (FUN_005cb940): not ported

Skills.txt row 165 (Jump, srvdofunc 89) is in no MonStats row's Skill1..8
(1.14d data), and d2d has no port of the do: its sources only name the address
where they list which do-funcs set the skill's flags. Nothing to diff; no
oracle.
