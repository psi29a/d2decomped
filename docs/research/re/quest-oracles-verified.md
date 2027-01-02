# Quest functions checked against game.exe

Quest functions d2d had ported with no oracle (issue #1271), run in tools/emu
on game.exe 1.14d and diffed with d2d's port. In address order; each section
names its oracle, its test, what d2d does otherwise and what the check does
not cover. The behaviour itself is in the quests-act*.md files.

The oracles share `tools/emu/_quest_world.py`: three players in the game's own
player hash and party list, quest records set up by game.exe's own functions.
The tests put the same three in a World (`tests/quest_party.hpp`). A difference
an oracle knows of is named by its `differs()`; those cases are left out of the
test's frozen ones, and no other of the 24000 or so differs.

## Prison of Ice (Quests/a5q3.cpp)

FUN_0058a410 sets record 0x21 up, FUN_0058a110 joins, FUN_00589160 chains,
FUN_00589b00 is the talk, FUN_00589f10 the balloon, FUN_0058a300 the log,
FUN_00589580 what hearing a line does, FUN_00589d80 the level changes.
FUN_0058a500 makes object 558 at the frozen river's marker once, FUN_0058a6c0
superunique 60 in the Halls of Vaught, FUN_005891d0 Anya at her marker in
Harrogath and runs the chain.

Checked: `tools/emu/quest_anya_steps.py` and `tests/game/test_quest_anya_steps.cpp`,
24020 cases.

Anya's item: with game +0x6a not 3 (not a single player game), Nightmare's
table needs a player past level 45 and Hell's one past 65 (0x5898d9 ..
0x5898ff), else normal's serves (0x5898c4). d2d takes a game it hosts
(`World::split_levels`) for one.

Hearing Malah's 20116 (FUN_00589580) and a level change that moves the quest
on (FUN_00589d80) mark every player in the game: bit 2 or 3 by the state
through 0x588f10, and bit 14 through 0x589aa0 when Nihlathak's levels shut it.
d2d marked only the player who heard or moved; fixed.

From Harrogath into Nihlathak's levels at state 2, a player with bit 0 or 1
returns first (0x589e57, 0x589e6f): the quest stays open. d2d shut it for
everyone; fixed.

The log asks the party for the potion under the wrong record: 0x58a270 looks up
record 3, not 0x21, so a member's potion never shows. d2d matches.

Not covered: an item that can't be made, the packets, the mode the river's
object starts in, what the chain does past the one call FUN_005891d0 makes.

## The Search for Cain (Quests/a1q4.cpp)

FUN_005971b0 sets record 4 up, FUN_00597030 joins, FUN_00593d70 chains,
FUN_00592fb0 is the balloon (0x593064 reads list A, +0xb4, first, then list B,
+0x138), FUN_00592e90 shuffles the stones on the quest seed. FUN_00593480 is the
Gibbet's operate; as the cage opens FUN_00593130 credits those in Tristram
without bit 0 or 1, each one's party through FUN_005930b0 (Act 1, not done:
bits 13 and 1). FUN_00597310 is the Rogues' rescue, FUN_00592b10 each player's
part of it: bit 14 and list A.

Checked: `tools/emu/quest_cain_steps.py` and `tests/game/test_quest_cain_steps.cpp`,
24012 cases. Only a player newly credited passes the rescue on to their party;
one in Tristram who was done already brings no one.

Marks (0x592130) go to every player in the game: as the talk with Akara closes
(FUN_005921b0) and as someone goes into Tristram with Cain not freed
(FUN_00596de0). d2d marked only the one who did it; fixed.

Not covered: a game without the record, a player with no room, the objects'
modes and event times, the packets, how many scrolls are out (data +0x7c).

## The Tainted Sun (Quests/a2q3.cpp)

FUN_0059eea0 sets record 0xa up, FUN_0059a5d0 joins (FUN_0059a570 darkens the
act), FUN_0059a270 is the talk, FUN_0059a1c0 the balloon, FUN_0059ee00 the level
changes, FUN_0059a100 / FUN_0059a170 the sky sent to a player in Act 2, dark or
not. FUN_0059a7e0 is the altar: FUN_0059a680 credits those on the altar's level
without bit 0 or 15 (bits 13 and 1), 0x59a040 each credited player's party in
Act 2 without bit 0 or 1, 0x599fe0 gives the rest bit 14; then an amulet for
each player who wants one, the chest and the gold.

Checked: `tools/emu/quest_sun_steps.py` and `tests/game/test_quest_sun_steps.cpp`,
24016 cases, the gold and the quest seed after it too. d2d agrees. At the
altar it once credited only those near it or in the user's party, gave no
bit 14, counted amulets on the level only, cleared bit 14 with a share and
let a closed quest (bit 15) have one; `World::sun_altar_walks` does as
game.exe does.

Drognan's 348 (0x59ed05) and the darkness's timer (0x59ed80) mark every player in
the game (0x59a4f0). d2d marked one; fixed.

Not covered: the voices of those credited, the chest's own drops, and which
players the walk passes by (`FUN_005537d0` skips units with flag 7).

## The Seven Tombs (Quests/a2q6.cpp)

FUN_0059d5b0 sets record 0xd up, FUN_0059d450 chains to record 0xa,
FUN_0059d300 is the balloon, FUN_0059ca50 the log (nothing before Radament's
done). FUN_0059cb20 is what a line does: Tyrael's 302 opens the portal, then
FUN_0059c860 credits every player in the Lair without bit 13, 3 or 4 (bits 13
and 3, Act 3 opened), 0x59c9a0 the party of each player with bit 13 in Act 2
(0x59c920), and 0x59c9f0 gives the rest bit 14. FUN_0059dc70 is the orifice's
click, FUN_0059dd80 the staff placed, FUN_0059dbd0 the same for the party in
Act 2 without quest 10's bit 0. FUN_0059d9d0 sends a stairs' user through
each warp unit of its room, newest first.

Checked: `tools/emu/quest_tombs_steps.py` and `tests/game/test_quest_tombs_steps.cpp`,
24027 cases, the talk (FUN_0059c3c0) and the join (0x59d4f0) too. Differences:

- A party member trading with a player keeps the staff's parts (0x59dc28,
  FUN_005678a0), in d2d too (`World::object_item`, test_trade_world); this
  oracle's cases have no trade.
- With several warps in the stairs' room d2d goes through the newest;
  game.exe goes through each, so the oldest is the last.

Act 2's chain runs on: Radament's (FUN_005991c0) to FUN_0059d450, always on to the
Tainted Sun's (FUN_0059a480), which done or shut opens the Arcane Sanctuary
(LAB_0059b500: state 0 -> 1). FUN_00546270 runs it at the game's first join
(0x546455), Jerhyn's 430 from the Tainted Sun's on (0x59cc72). d2d stopped at the
Seven Tombs, so in a game loaded with Radament and the Tainted Sun done Drognan had nothing
to say of the Sanctuary; fixed.

A join by a player done with the quest sets data +0x3d (0x59d5a4), on which
Tyrael leaves the Lair at his first think (FUN_0059df50). d2d left him standing
there; fixed: he is there and goes at that think (quests-act2.md "A game
joined done").

Jerhyn's talk closed (0x59c760) marks every player in the game (FUN_0059c6c0); a
level change marks only who made it (0x59d27a, 0x59d2ed). d2d marked only the
talker as well; fixed.

Not covered: a portal that finds no room (d2d ends the quest all the same), the
log state data +0x10 forces, the rooms the staff wakes (FUN_0061aed0), a click on
an orifice its user has open, whether a room with two warps comes up in play.
