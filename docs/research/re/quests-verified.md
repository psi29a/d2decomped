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

## Act 4's heard lines, join and marks (a4q1.cpp, a4q2.cpp)

FUN_005b39a0 (The Fallen Angel): Tyrael's 670 sets data +0x11, state 2 and
runs the mark callback LAB_005b3860 over every player (FUN_005537d0); 676
with bit 1 pays 2 skill points, with bit 13 also state 5, the chain (+0xf0)
and game flag 13; Izual's ghost's 675 sets data +0x12 and +0xf, bit 5 and log
4. FUN_005b4670 (Terror's End): 681 sets data +0, state 2 and runs
LAB_005b4560 over every player; 684 / 685 clear bits 7 / 6; 20000 (LoD) sets
bit 9 and, once (data +0x45), makes the portal; 20001 sets bit 8. The join
FUN_005b5080 writes state and log from bits 2..4 and clears bit 9 (LoD,
without word 0x1c bit 0); it leaves +9, which FUN_00546270 has set.

Checked: `tools/emu/act4_quest_heard.py` (those functions and both mark
callbacks on records built by their inits) against `rules::IzualQuest` and
`rules::TerrorQuest` (`tests/test_act4_quest_heard.cpp`): 3000 cases agree
once two things were fixed. d2d never set the flag the ghost's leave reads
(`tests/test_izual_ghost_heard.cpp`), and only the speaker was marked
(`tests/game/test_act4_quest_marks.cpp`). Not covered: the chain, sound and
portal placement behind their hooks, and game flag 13 on 676, which d2d's
act 4 records don't keep.

## Act 4's death credit (a4q1.cpp, a4q2.cpp)

FUN_005b4020 (Izual) and FUN_005b52e0 (Diablo, class 0xf3) run their player
callbacks only with the record open (+9, shut at the first join when that
player had done the quest: FUN_00544410). Izual: the killer's bits 13 and 1
with 2..11 cleared; FUN_005b3f20 the same bits, steps kept, for each player
in his room or a neighbour; LAB_005b3de0 the party of each with bit 13
(LAB_005b3d70: act 4, steps cleared); LAB_005b3cd0 bit 14 for the rest.
Diablo: FUN_005b5140 (near, without bits 0 and 1: FUN_005b4d20), LAB_005b4df0
(FUN_005b4da0: the party's members in act 4 without bit 0), LAB_005b4970 (bit
14 without bit 0), FUN_005b49c0.

Checked: `tools/emu/act4_quest_deaths.py` (both death callbacks and every
player callback; rooms, levels, parties and the next difficulty hooked)
against `World::act4_kill` (`tests/game/test_act4_quest_deaths.cpp`): 3000
cases with three players agree on each player's bits, the record's state,
the ghost due / Diablo dead and who gets the next difficulty. Before, d2d
credited players in a shut record, had no party share for Izual, cleared the
steps of players near him, left bit 14 off players on other levels and played
a voice line at his death that the server doesn't send. Not covered: what a
room next door is (d2d's near_room), the timers, sounds and client messages,
and the log each player is sent.
