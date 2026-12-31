# Barbarian moves, checked against game.exe

## Whirlwind's pass (FUN_005d9320)

`tools/emu/whirlwind_pass.py`; `tests/game/test_whirlwind_pass_cases.cpp`
replays its cases.

A monster strikes by a coin (its seed's next low bit clear). A player in a
classic game (game +0x70 is 0) strikes once on every do event: no time is
read or written, and two weapons don't double it. In an expansion game the
skill node's next time (+0x24) rules: unset, it is set 4 frames on and the
pass strikes once; before it, nothing; else it moves on by the gap (by the
weapon's attack frames, 10 with none), from now when that lands in the
past, and the pass strikes twice with two melee weapons. d2d ran the timer
in classic games too.
