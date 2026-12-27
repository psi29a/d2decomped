# SKILLS\Skills.cpp: ported functions checked against game.exe

Functions d2d had ported with no oracle (issue #1271), run in tools/emu on
game.exe 1.14d and diffed with d2d's port. Each section names its oracle and
what the check does not cover.

## An aura's next pulse (FUN_0056cda0, FUN_0056ce70)

Both arm the unit's next pulse, from a Skills.txt row whose flag byte +4 has
bit 5 or 6 (the masks at 0x6ce280 / 0x6ce27c); an id outside the table or a
row without either bit returns 0 and touches no event. The period is perdelay
(+0x128, FUN_00646ca0 at the skill's level), 5 or less taken as 5, and the
frame filed is `(frame + period - 1) / period * period + 1` with the game's
frame at +0xa8. FUN_0056cda0 drops and files unit event 8; FUN_0056ce70 (the
item auras) event 9, or 8 when its last argument is set. With the last
argument set, FUN_0056cda0 drops every event 8 (skill -1) and files event 8
with skill -1, level 0.

Checked: `tools/emu/aura_arm.py` (both functions on planted rows, the calc
and the event calls hooked, every call's arguments compared) and
`rules::aura_next_frame` on the same frames and periods
(`tests/test_aura_next_frame.cpp`): they agree on 20000 cases. Not covered:
frames or periods past 2^30 (the sum would overflow), the event list itself
(FUN_00540e60, FUN_005417d0) and which rows d2d treats as auras.

## Leap Attack's landing (FUN_00645ca0, FUN_00645c60, FUN_00645910)

FUN_00645ca0 (unit, target, out x, out y):

1. A target in the unit's melee reach (FUN_00622c40): no landing.
2. The target's point (with no target, the unit's path point, FUN_00648a00 /
   FUN_00648a10) and its distance from the unit (FUN_006417f0: larger delta
   plus half the smaller). Distance 0: no landing.
3. The spot `(target - unit) * 2 / distance + target`, C division per axis.
4. That spot blocked (FUN_0064d910, mask 0x1c09): the free spot nearest the
   target's point instead (FUN_0064e7b0, mask 0x1c09); none: no landing.
5. A clear line from the unit to the spot (FUN_00645910: FUN_0064e260, mask
   0x804, nonzero is blocked).
6. It writes the spot, then answers FUN_00645c60: a room of the unit's at the
   spot (FUN_00463740) whose level isn't a town (FUN_0061ab00).

Checked: `tools/emu/leap_attack_spot.py` (collision, reach, room and town
hooked, their arguments checked) and `rules::leap_attack_landing`
(`tests/test_leap_attack_landing.cpp`): on 20000 cases the two ask about the
same blocked spot, free-spot point and line end and land in the same place.
Not covered by that diff: the gates of steps 1 and 6, which are d2d's
callers' (checked on game.exe alone), the free-spot search and the line
themselves, and the target-less call.

Two differences seen reading d2d's callers, not fixed here (`ai.cpp`):

- The monster's Leap Attack (`ai.cpp`, `leap_attack_spot`) has no step 1: a
  target already in reach gets a landing, where game.exe refuses it and
  FUN_005da540 swings a plain attack. The player's (`Fight::move_start`) has
  the gate.
- `leap_attack_spot` tests the spot with the unit's own mask; game.exe uses
  0x1c09 for every unit. A monster's 0x3c01 lacks the grid's bit 0x8.

## A calc's sklvl (FUN_00646c60)

`sklvl(id, at, operand)` is two calls of FUN_00646460 (the operand reader):
first operand `at` of the calling skill at its level, then operand `operand` of
skill `id` at that result. The context is `{unit, calling skill, level}`.

Checked: `tools/emu/calc_skill_level.py` (both functions on two planted rows,
nothing hooked) against `rules::eval_calc` and `rules::calc_operand`
(`tests/test_calc_skill_level.cpp`): 20000 cases agree over the operands that
read the row and the level alone (ln12..ln78, dm12..dm56, par1..par8, lvl,
mana, mps, usmc) and, as `at`, dm78 from level 1. Not covered: every operand
that reads the unit, a missile row, the element or another calc.

Two differences under data no shipped calc has, not fixed here
(`components/rules/combat/skills.cpp`):

- `dm78` (operand 7) has no level test in FUN_00646460, which calls
  FUN_00645b20 directly: at level 0 it gives the smaller of Param7 and Param8,
  where `calc_dm` gives 0, and a level of -6 divides by zero. The other three
  `dm` operands test the level first.
- `mana` (operand 21) is `((mana + lvlmana x (lvl - 1)) << manashift) >> 8`
  with no minmana floor; d2d's operand takes `rules::mana_cost`, which has it.

## The row getters and walk velocity (FUN_00644710, FUN_00645040, FUN_006459f0, FUN_00646140, FUN_006460f0, FUN_0056e5b0)

| Function | Answer |
|---|---|
| FUN_0056e5b0(unit) | a player's CharStats WalkVelocity, a monster's MonStats Velocity, each << 8; 0x600 with no row |
| FUN_00644710(skill) | reqlevel (+0x174); 0x7fffffff outside the table |
| FUN_00645040(skill) | class (+0xc); 7 for none or outside the table |
| FUN_006459f0(skill, level) | `((mana + lvlmana x (level - 1)) << manashift) >> 8`, at least 0 (+0x18a, +0x18c, +0x188); no level test, no minmana; fatal outside the table |
| FUN_00646140(class), FUN_006460f0(class, n) | the class's skill count and its n-th skill id; -1 outside |

Checked: `tools/emu/skill_rows.py` runs them on the tables game.exe itself
loads from the MPQs, and `test_skill_rows --dump` prints what d2d loaded: the
two outputs are identical for every skill (reqlevel, class, the AI mana cost
at levels 1, 2, 10 and 40 through `rules::ai_mana_cost`), every class list
(with `rules.class_first_skill` at its head), every class's and every
MonStats row's walk velocity. It needs the game data, so CI checks only
`ai_mana_cost`.

## A skill point and the reset (FUN_00570080, FUN_00570360)

FUN_00570080 (unit, skill) costs 1 point (stat 5), or the row's skpoints calc
(+0x170, FUN_00646ca0 at the skill's level) when it has one. With fewer points
it does nothing; else it takes them, grants a level (FUN_00647110) and gives
the points back when the grant returns nothing. It tests no character level,
prerequisite or maximum (FUN_00549490 does, before it).

FUN_00570360 (game, player) walks the class's skills (FUN_00646140,
FUN_006460f0): each one the player holds gives its base level (FUN_006442a0
without bonuses) to the refund and is removed (FUN_0056deb0). The sum is added
to stat 5, then FUN_0055f500 and FUN_0055fde0 run.

Checked: `tools/emu/skill_points.py` (the stats, grant, skill list and message
calls hooked) against `rules::learn_skill` and `rules::respec`
(`tests/test_skill_points.cpp`): 20000 cases agree on the points left and the
base levels. Not covered: the skpoints calc (d2d has none; no shipped row sets
the column), the level gate, the attribute half of d2d's `respec`, and what
removal and the two follow-ups do.
