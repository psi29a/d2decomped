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
