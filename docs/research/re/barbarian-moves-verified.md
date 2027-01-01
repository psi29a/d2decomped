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

## Leap's landing (FUN_005d9a10)

`tools/emu/leap_landing.py`; `tests/game/test_leap_landing_cases.cpp` replays
its cases: the points asked for a free spot, in order, and the landing.
`rules::leap_landing` agrees.

After FUN_0064e7b0 finds a spot, game.exe asks FUN_0064d910 about it again
(the path's collision pattern, mask 0x1c09) and skips the try if it
collides. The replay counts that as no spot; whether the two can disagree
on a real map is not traced.
