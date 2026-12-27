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
