# OBJECTS\ObjMode.cpp: ported functions checked against game.exe

Functions d2d had ported with no oracle (issue #1271), run in tools/emu on
game.exe 1.14d and diffed with d2d's port. Each section names its oracle and
what the check does not cover. The behaviour itself is in objects.md.

## Trap 8 and the fires (FUN_005822f0, FUN_00582250, FUN_00582380)

FUN_005822f0 (game, chest) steps the object seed once, before it looks for the
family: the count is that step's low bit plus one. FUN_005474c0 picks the
family by the room's level: the first region monster in the act's chance
family (act 2: 96..100, else 5..9) or one of 0, 170, 274, 379, 383, 387
(four ids each), else 234; it is kept in the level's region record (+0x1c).
FUN_00582280 makes each monster, trying radius -1, 1, 3 until one places.
FUN_00582250 (the veto before the chest arms its event) answers 0 only for
family 234 in act 1.

FUN_00582380 (trap 5 / 7) makes object 162 at the chest in mode 2, then object
160 one subtile east, also mode 2, only while that x lies in the chest's room.

Checked: `tools/emu/chest_trap_dispatch.py` (room, level, seed, spawn,
position and object calls hooked, their arguments checked) and
`rules::trap_undead` with `rules::level_act`
(`tests/test_chest_trap_undead.cpp`): 20000 cases agree on family, veto, count
and seed. World's two callers passed act 0 on every level, so act 2's
mummies were never chosen and a region with none of the other families vetoed
the trap; fixed (`tests/game/test_chest_trap_act.cpp`). Not covered: the placement itself (FUN_005b2490), the object's
making (FUN_00555230), trap 8's monster seeds, a chest with no room.

d2d made the small fire even past the room's east edge; fixed
(`tests/game/test_chest_trap_act.cpp`).
