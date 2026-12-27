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

## The killer a death event names

FUN_0057ccb0 (the death; ECX game, EDX the dead unit, stack the killer unit)
calls FUN_00543a30 for a unit with quests, which builds the event and runs
each record's +0xc0 (FUN_005439a0). Its +0xc, in call order:

- No unit, in a single-player game (+0x6a = 3): the first client's player
  (FUN_00539070, FUN_00537860). Otherwise no unit stays none.
- A player: that player.
- A monster: its data's owner record (+0x14, then +0x28; FUN_0058f090).
  Flagged (+0x28) with owner type 0 (+0x30), the player of that id
  (+0x2c, FUN_00552f60); any other monster, none.
- Anything else: none.

So a pet's or mercenary's kill, a hostile player's pet's too, names the
player who owns it, and an unowned monster names nobody. The killer
FUN_0057ccb0 gets: a blow's attacker (FUN_0057cee0, 0x57d00f); for flat thorns
the thorned unit (FUN_005bf670 calls FUN_0057cee0 with it at 0x5bf700); for a
death by poison or bleeding the owner of that state list (FUN_005a6920,
0x5a6adb).

Without a killer unit, a boss's callback skips only what is the killer's:
Andariel's first-kill drops (FUN_005965a0), Duriel's bit 5 and party
(FUN_0059d050), Izual's killer bits (FUN_005b4020), Mephisto's killer bits
(FUN_005bc8b0), the Ancients' killer pay (FUN_0058c9a0). Their player loops
still run. Diablo (FUN_005b52e0) runs its loops too, without the killer's
message. Baal (FUN_0058df20) runs no loop at all.

Checked: `tools/emu/quest_death_killer.py` runs FUN_00543a30 on each kind of
killer. Not run: the callers of FUN_0057ccb0.

d2d's `Fight::Kill::killer` is the hero acting when `Fight::killed` runs
(deaths.cpp), 0 without credit. A mercenary's or pet's blow runs with its
owner acting (`merc_turn`, `pets_turn`), and poison and bleeding act as the
state's owner (strike.cpp), so those match. A thorns kill inside
`monster_update` does not: tick.cpp calls `killed` with the first hero acting,
whoever's thorns it was. The fix is in `components/game/fight/tick.cpp` with
`monster_update` (ai.cpp) saying which foe struck back. Whether every pet's
and mercenary's missile carries its caster was not checked.

## Acts 1's and 2's death credit

Each record's +0xc0 gets an event whose +8 is the dead monster and +0xc the
killer, and passes its callbacks every player in the game (FUN_005537d0);
a party callback (FUN_00540510) reaches each member. Nothing is credited
with the record shut (+9), except where noted.

| Boss | Credit | Party share (member's test) | Everyone else | Events |
|---|---|---|---|---|
| Blood Raven (FUN_00590ec0, state 4) | FUN_00590c40: in the *dead monster's* room or next to it (its id at data+8), without bits 0, 1: 13, 1 | each player with bit 13 (LAB_00590e70): Act 1, without 0, 1: 13, 1 (LAB_00590d60) | LAB_00590dd0: 14 without 0, 1 | 0x22 to each with bit 13, wherever (LAB_00590e30) |
| The Countess (FUN_00595710, state 5) | FUN_00594f10, every player without bit 0: in level 25: 13, 0, bit 1 cleared; elsewhere 14 | each with bit 13 (LAB_005953d0): Act 1, without 0: 13, 0 (LAB_00595370) | LAB_00595320: 14 without 0 | 0x25 to each credited in the cellar |
| Andariel (FUN_005965a0, state 4) | the killer without 0, 1: 13, 1, Act 2, the gems (FUN_00596210); **then every player in level 37 without 0, 15: the same** and her news lists (FUN_00596260) | each with bit 13 (LAB_00596440): Act 1, without 0, 1 (FUN_00596320) | LAB_005963e0: 14 without 0, 1 | 0x21 to each with 1 and 13 (LAB_00596170) |
| Radament (FUN_00599020, state 4) | FUN_00598e20: in the *dead monster's* room or next to it, without 0, 1: 13, 1, 5 | from each player just credited: Act 2, without 0, 1: 13, 1, 5 (FUN_00598d40) | LAB_00598dc0: 14 | 0x32 to each with 13; a book for each with 5 and none carried (LAB_00598fa0) |
| The Summoner (FUN_0059c150, state 2) | FUN_0059be70: by the dead monster, without 0, 1: 13, 1 | each with bit 13 (LAB_0059c0a0): Act 2, without 0, 1 (LAB_0059c020) | LAB_0059c0f0: 14 | at the timer, not here |
| Duriel (FUN_0059d050, state 3) | the killer (record open), then, **open or not**, each player in level 73 (FUN_0059cfb0), without 0, 3, 4, 5: bit 5 | from each just credited: Act 2, the same test (LAB_0059cf20) | nothing | none (FUN_00545990 is a bare return) |

Checked: `tools/emu/act12_quest_deaths.py` (the six death callbacks and every
player and party callback) against `World::act1_kill` / `act2_kill`
(`tests/game/test_act12_quest_deaths.cpp`), three players, record open and
shut: 6000 cases agree. Before, d2d measured "near" for Blood Raven and
Radament from the killer, credited Andariel's killer with the record shut and
left out the others in her lair, shared most party credit only from players
this death had credited or the killer (none for Duriel), and left bit 14 and
Blood Raven's line off players on other levels. Not covered: the timers, quest
log sends, client messages (0xd82), the Countess's treasure and sounds, states
a record already holds, and what a room next door is (d2d's near_room).

## Act 3's death credit (a3q5.cpp, a3q6.cpp)

| Boss | Credit | Party share | Everyone else | Events |
|---|---|---|---|---|
| The last Councillor (FUN_005bbc00, state 6 / 7) | record open: FUN_005bae20, every player without bits 0, 4, in act 3, by the dead Councillor (its id at data+0): 13, and 0 with word 0x12 bit 0, else 4 | each with bit 13 (LAB_005bb6c0): act 3, without 0, 4, the same (LAB_005bb640) | LAB_005bb710: 14 without 0, 4 | 0x40 to each with bit 13 (LAB_005bb770) |
| Mephisto (FUN_005bc8b0, state 6 open or not) | record open: the killer without bit 0, then each in level 102 without 0, 0xb (FUN_005bc190): 13, 0, 0xb, act 4; a stone for each who lacked 0xb | each with bit 13 (LAB_005bc7c0): act 3, without 0, the same and a stone (FUN_005bc750) | LAB_005bc810: 14 without 0, 0xb | 0x42 to each with bit 13 (LAB_005bc870) |

Checked: `tools/emu/act3_quest_deaths.py` against `World::act3_kill`, three
players, 6000 cases. All 3079 Council cases agree
(`tests/game/test_act3_quest_deaths.cpp`). Before, 982 differed: d2d measured
"near" from the killer, had no party share, and left bit 14 and the line off
players on other levels. Not covered: the flail and Cube rounds (their own
test), the log send, the hellgate and its timers, and what a room next door is.

d2d still differs for Mephisto (`World::mephisto_died`, held by other work):
2757 of 2921. `--cases` shows them. With these changes, tried locally and not
committed, all 2921 agreed: the killer is `kill.killer`, not the acting player
(a monster's kill credits no killer); the credit, party share and bit 14 run
only with `guardian.open`; the first pass is `each_in_game` with `level_of`;
the line goes to each player with bit 13 after the bits, not to the killer
before them.

## Act 5's death credit (a5q1.cpp, a5q4.cpp, a5q5.cpp, a5q6.cpp)

| Boss | Credit (record open) | Party share | Everyone else | Events |
|---|---|---|---|---|
| Shenk (FUN_00587330) | FUN_00587100, every player without 0x23.0, by his body: bits 1, 13 | each with 13 (LAB_00587240, 0x5871c0): act 5, without 0, 1, 13 | LAB_00587290: 14 without 0, 1, 13 | 0x50 to each with 13 (LAB_005872f0) |
| Nihlathak (FUN_0058b7a0, state 4) | FUN_0058b4a0: by his body, with 0x25.0 or .1, without 0, 1, 14: 1, 13 | each with 13 (LAB_0058b680, 0x58b5b0): act 5, the same conditions and without 13 | LAB_0058b6d0: 14 without 0, 1, 13 | 0x52 to each with 13 (LAB_0058b730) |
| The last Ancient (FUN_0058c9a0, state 5) | first the killer, wherever they are (0x58ca51): without 0, level 20 x (difficulty + 1): 0, 13, experience. Then FUN_0058c7e0, the same on level 120 | only from a player FUN_0058c7e0 just paid, so not from the killer (FUN_0058c6d0): act 5, without 0, of the level | LAB_0058c780: 14 without 0, 13 | none |
| Baal (FUN_0058df20) | only with a killer unit: FUN_0058dea0, level 132, without 0, 1: 13, 0, the next difficulty | each with 13 (LAB_0058dd90): act 5, without 0, 1, the same (FUN_0058dc60) | LAB_0058dde0: 14 without 0 | 0x53 to each with 13 (FUN_0058de30) |

A killer of Baal's without bit 0 before gets a gold pile per player
FUN_0058dea0 credited (party members not counted).

Checked: `tools/emu/act5_quest_deaths.py` (FUN_0058c5c0's experience, the
missiles, the gold and the save hooked). d2d's `World::act5_kill` is held by
other work and differs; of 6000 cases, events left out: Shenk 399 of 1464,
Nihlathak 314 of 1524, the Ancients 89 of 1506, Baal 801 of 1506. With these
changes to `components/game/world/quests/act5.cpp`, tried locally and not
committed, all 6000 agreed:

- Shenk and Nihlathak: every player in the game, not this level's; then the
  party share; then bit 14.
- The Ancients: the killer is paid before the Summit's players.
- Baal: no credit without a killer or with the record shut; party members get
  the next difficulty (`party_bits_all` doesn't give it); bit 14 for everyone
  without bit 0; the killer's gold looked up in the whole game.

d2d sends no unit events 0x50, 0x52 or 0x53 (`act5.cpp` has no `class_cue`).
Which lines they play is not traced.
