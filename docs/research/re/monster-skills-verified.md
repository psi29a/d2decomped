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
