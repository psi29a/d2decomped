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
24020 cases. Differences:

- Hearing Malah's 20116 (FUN_00589580) and a level change that moves the quest
  on (FUN_00589d80) mark every player in the game: bit 2 or 3 by the state
  through 0x588f10, and bit 14 through 0x589aa0 when Nihlathak's levels shut it.
  d2d marks only the player who heard or moved.
- Anya's item: with game +0x6a not 3 (TCP/IP), Nightmare's table needs a
  player past level 45 and Hell's one past 65 (0x5898d9 .. 0x5898ff), else
  the table below serves. d2d goes by the difficulty alone.
- From Harrogath into Nihlathak's levels at state 2, a player with bit 0 or 1
  returns first (0x589e57, 0x589e6f): the quest stays open. d2d shuts it.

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
24011 cases. Differences:

- A player with bit 0 or 1 who uses the Gibbet while it's shut and the quest
  open says "impossible" (0x5935c9, unit event 0x13). d2d is silent.
- Only a player newly credited passes the rescue on to their party. d2d passes
  it on from anyone in Tristram with bit 13, one done already too: their
  member elsewhere in Act 1 gets bits 13 and 1 where game.exe gives bit 14.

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
24016 cases, the gold and the quest seed after it too. Differences, all at the
altar:

- game.exe credits the whole level, then the party anywhere in Act 2, and
  gives everyone else without bit 0 or 1 bit 14. d2d looks only at the players on
  the level, those near the altar or in the user's party, and gives no bit 14.
- The amulets are counted over every player in the game; d2d counts those on
  the level.
- Bit 14 stays when bits 13 and 1 come; d2d clears it. Bit 15 shuts a player
  out of the level's credit; d2d doesn't look at it.

Not covered: the voices of those credited, the chest's own drops, d2d's near
rooms against a level of several rooms (the test's level is one room).
