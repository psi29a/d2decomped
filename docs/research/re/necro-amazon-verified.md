# Necromancer and Amazon skill functions checked (SKILLS/SkillNec.cpp, SKILLS/SkillAma.cpp, issue #1271)

Functions d2d had ported that no oracle ran. Each section names its oracle
(`tools/emu`) and test, and says what they don't cover. All addresses are
game.exe 1.14d.

## Curse lengths: FUN_005c37a0

FUN_005c37a0 takes the difficulty in AL and a length in ESI. It asks
FUN_00611d30(difficulty) for the DifficultyLevels record and returns the
length over its +0x1c (AiCurseDivisor; signed, towards zero). A missing record
or a divisor of 0 gives the length as it is. It takes no random number.

d2d divides `auralen` by `curse_divisor` for Confuse, Attract, Dim Vision and
Terror. `tools/emu/necro_curse_length.py` runs the function (FUN_00611d30
hooked with a made-up record) and freezes `tests/necro_curse_length_cases.inc`;
`test_necro_curse_length` casts those four through `Fight::spot` on the three
difficulties and reads the state's end. They agree. Amplify Damage keeps
`auralen` (the choice of divided curses is skills.md "Curse lengths", not run
here).

Not covered: d2d raises a length under 25 frames to 25 and this function
doesn't; no Necromancer curse in 1.14d gets that low (the shortest here is Dim
Vision's 175 / 4 = 43 at level 1 on Hell). The other two places d2d divides
(deaths.cpp's Dim Vision from a death, tick.cpp) aren't run.
