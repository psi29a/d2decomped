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
