# Quest functions checked against game.exe

Functions d2d had ported with no oracle (issue #1271), run in tools/emu on
game.exe 1.14d and diffed with d2d's port. Each section names its oracle and
what the check does not cover.

## Act 4's lines and "!" (a4q1.cpp, a4q2.cpp)

The records are built by their inits, which set the state byte (+0xc): 1 for
The Fallen Angel (FUN_005b42b0, quest word 0x19), 0 for Terror's End
(FUN_005b54c0, word 0x1a) and the opening (FUN_005b3780, word 0x18). A talk
(FUN_005b3bb0, FUN_005b4790) adds one message block through FUN_00543790:
block `n` of the record's table (+0xdc, 0xc4 bytes each, count at +0xc0), the
entries of the NPC only, as `(string, kind)` with kind 1 passed as 0 (played
as the NPC is clicked). The Fallen Angel's table is 0x73d708 with the state
table 0x73dba0 (`-1 0 1 2 3 4`), Terror's End's 0x73dbb8 with 0x73d56c
(`-1 0 1 -1 -1`). FUN_005452c0 asks the record's list at +0x1c (count +0x9c)
whether the player has been rewarded in this game.

Checked: `tools/emu/act4_quest_offers.py` (the inits, both talk callbacks and
both "!" callbacks, FUN_005b37f0 and FUN_005b4450, on the game's own tables;
only the line add FUN_006612f0 and the player's data are hooked) against
`rules::IzualQuest`, `rules::TerrorQuest` and the records' defaults
(`tests/test_act4_quest_offers.cpp`): 3000 cases agree, lines in order. Not
covered: the client's use of the lines, an NPC unit of 0 (the talk passes -1),
and states above 5.
