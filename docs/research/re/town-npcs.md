# Town NPCs walking — game.exe 1.14d

The Rogue Encampment's vendors (Akara 148, Charsi 154, Gheed 147, Kashya
150, Warriv 155) have MonStats AI `Npc` (MonAI 32). Its row in the AI
table (0x73ca18 + 32 × 16) is `{targetMode 0, no init, think
FUN_005e7130}`: no target search, so the driver FUN_005b1740 goes straight
to the think. They're the only Act 1 units the camp's DS1 gives a path:
every other camp monster (the guard rogues, cows) is AI Idle and has none.
aidel is 15 for all of them.

## The path

FUN_00555910 makes a preset monster and hands the preset's path (preset
+0x10) to AI control +0x38 (FUN_0058f000 / FUN_00666120): `{count,
entries}`, each entry 12 bytes `{action, x, y}`, x and y absolute subtiles.
The action is the DS1 path point's (v15+).

## The unit seed before the first think

The unit seed (+0x20) is `{game seed step, 666}` (FUN_00552df0,
town-start.md). Monster init then takes two draws: the look (FUN_005739d0,
inline) and the life (FUN_00573cb0 → FUN_0045c3e0). So an NPC's first think
sees its seed two steps on. (A guard rogue takes up to 11; nothing reads
them.)

## The first think

The spawn files it. A preset monster (DS1 mode 1, NU: drlg.md "Preset
units") comes through FUN_0054e600 → FUN_0054e490 → FUN_005b2f20 →
FUN_005b2a00, which calls FUN_00555230 with flags 1 (3 with spawn flag
0x20). Its type 1 case (0x555393) sets the mode (+0x10) and runs the
monster init (FUN_00574250). Setting NU files the think aidel (15)
frames on (FUN_005a73e0, 0x5a7482). Flag 1 then puts the unit in its room
(FUN_00554850, 0x55545d). A room with a client (FUN_00553160: room +0x78,
its client count, non-zero) goes to FUN_00573780; one without goes to
FUN_00553220 and keeps the aidel. FUN_00573780 drops the unit's event 2s
(FUN_00540e60) and, in mode NU, files event 2 at game frame (+0xa8) + 2
(FUN_005417d0, 0x5737c0). Modes 0 and 12 (DT, DD) file nothing. Other
modes file only in levels 0x6e, 0x76, 0x88 and 0xf7 (also + 2). Nothing
later in the spawn (FUN_00547d90, FUN_00552d60, FUN_005543b0,
FUN_005b21b0, FUN_005b1cf0, FUN_005b2830) files another.

A room's first client (FUN_0053a8e0: FUN_0061a660 adds it, +0x78 counted
up at 0x61a6ef) then sends every monster in its unit list (+0x74, next
+0xe8) to FUN_00573780 when +0x78 is under 2 (0x53a93c). So the first
think, the Npc think's home and stand 20 (FUN_005e6800), runs 2 frames
after the NPC's room comes into play, whether the NPC was made before
then (aidel replaced) or in a room already in play. d2d:
`file_first_think` files it 2 frames on (`UnitState::filed`). `World::tick`
files the states its rooms grow in a frame (`rooms_up`, then
`grow_states`) from that frame. `npc_patrol` files any other state the
first time it meets it, which is when its level comes into play. Checked:
`tools/emu/npc_first_think.py` (the camp, seeds 1 and 7: every pathed
NPC made 15, in play 2), `tests/game/test_npc_first_think.cpp`.

## The AI's commands

AI control +0x20 is a circular list of commands, found by type
(FUN_0058eef0) or made (FUN_0058efa0). The Npc think uses three:

| type | fields (+0xc ..) | made by |
|---|---|---|
| 10 | home x, y | the first think (FUN_005e6800) |
| 4 | x, y, thinks left, stand frames | the path actions (FUN_005e6de0 ...) |
| 7 | mode, x, y, walks left | path actions 4 and 5 |

## The think — FUN_005e7130 (ECX game, EDX unit, stack the driver's block)

1. FUN_005e6800: command 10 with no home yet: home = the unit's spot,
   stand 20 (FUN_005de080: the next think 20 frames on).
2. Classes 0x109, 0x200, 0xff, 0xc9, 0xfe have their own steps first
   (Cain in Act 5, Anya, Ormus, Jerhyn, Alkor): none in Act 1.
   - 0x109 (Cain, A1Q4): `Q04_GetCainPortalCoordinates`; over 2 off, walk
     there; else `Q04_SetTristramActiveFlag`.
   - 0x200 (A5Q4): `Q34_NpcSpawnPortalInAct5`, then falls through to the
     commands below either way.
   - 0xff (Ormus, the A3Q3 serpent cage): `Q20_GetSerpentLocation`; over 3
     off, walk there; else Skill1 (8) at it and `Q20_ActivateSerpentObject`,
     then returns (no commands this think). No location: falls through.
   - 0xc9 (Jerhyn, A2Q4/A2Q7): `QUEST_ShouldBlockJerhyn` (`FUN_0059f570`, a
     15-byte `BOOL` wrapper over `QUEST_CheckJerhynShouldBlock`) gates it:
     clear → stand 0x28 (40), return. Set → `QUEST_JerhynNpcAILogic`
     (`FUN_0059f580`, 668 bytes): bails (`*pbRunDefaultAi = 1,
     *pbDelayNextMove = 0`) unless the Arcane Sanctuary quest has started
     and its A2Q4 data's `bShouldSpawnJerhyn` is set, and both Arcane
     Sanctuary and Seven Tombs are short of state 0xd with Seven Tombs
     actually under way (`Q14_IsSevenTombsNotStarted` false). With all of
     that and `bJerhynRelocated` still 0: once `Q14_IsSevenTombsAtState1`
     fires `bJerhynWalkPending`, it scans every player and monster for
     Duriel proximity (`IteratePlayerOrMonsterUnits` +
     `Q14_CheckDurielProximity`) and walks Jerhyn to the harem-blocker spot
     (`WalkToCoords`) once seen, else just delays (`*pbDelayNextMove = 1`,
     no walk); once the walk's been issued and he's within 2 of the
     blocker spot, it finds a free spot by the Duriel-portal object
     (`GetFreeCoordinates_WithNeighboorRooms`, shapes 1 then 2 then 3) and
     relocates him there (`SUNIT_RelocateUnit`), setting
     `bJerhynInitial`/`bJerhynRelocated`. Back in the think: a nonzero
     `*pbDelayNextMove` reschedules at 0x14 (20) frames regardless; a zero
     `*pbRunDefaultAi` (the walk/relocate still in progress) returns right
     there. Otherwise (nothing pending) it checks `Q12_CheckJerhynGateOpen`:
     open, with the Jerhyn-gateway command (kind 10) already up, sets its
     `nCmdArg[1]`/`[2]` to the unit's own X + 9 / Y and reschedules at 0x32
     (50); closed, or no such command, falls through to the commands below.
   - 0xfe (Alkor, the A3Q5 golden bird): while `Q22_IsGoldenBirdQuestActive`,
     Skill1 (8) at it, then `Q22_ClearGoldenBirdQuestFlag`, and returns;
     else falls through.
3. FUN_005e68f0, the visitor (below): returns 0 with no player to heed
   and nobody talking, so the NPC goes on with its commands.
4. FUN_005e6ae0, the commands:
   - Command 4 with thinks left: one off; over 3 from its spot
     (FUN_005dc5c0: the larger axis gap plus half the smaller) walk there
     (FUN_005def30), else stand its frames (10).
   - Command 5 (none of the Npc AI's actions make it): odd count a wander
     (FUN_005de200), even a stand.
   - Command 7 with a mode: not 8..11 (S1..S4) → cleared, stand 50. Away
     from its spot: walks left → one off, walk there (stand 25 if it can't
     set off); none left and over 1 off → cleared. Then the facing
     (FUN_00648820, 64 directions): Charsi 0x38, Warriv 0x34, Fara 4,
     Jamella 0x34 / 0x30; Larzuk rand(100) > 4 clears it. A mode left:
     the NPC in it already → stand 50, else set it (FUN_005ddf90) and
     clear. Fara with none: rand(100) < 66 sets S1.
5. FUN_005e7080, the wander: with a path, one step of the unit seed;
   `low % 100 < 66` → an entry by rand(count) (FUN_0045c3e0 on the unit
   seed), its action through the table at 0x741d74:

   | action | fn | does |
   |---|---|---|
   | 1, 3 | FUN_005e6de0 / FUN_005e6ef0 | not there: walk to it, command 4 = {x, y, 12, 10} |
   | 2 | FUN_005e6e80 | the same, then command 4's thinks 20 (there or not) |
   | 4, 5 | FUN_005e6f00 / FUN_005e6fc0 | the same, command 7 = {S1 / S2 if the type has it (FUN_0046c140, MonStats2 mode bits) else 1, x, y, 4}, command 4 = {x, y, 12, 10} |
   | 0, 6 | none | |

   It returns what the action did: 0 when already there.
6. Nothing done: stand 8.

`tools/emu/ai_town_path_actions.py` compares these five path actions with
`npc_think` over 170 cases, holding point selection fixed and hooking movement,
mode availability and command allocation. It compares movement and command
fields, not pathfinding or the action return value. From the worktree root,
with `GAME_EXE` pointing to stock 1.14d:

```sh
mkdir -p build/ai-town-path
uv run --no-sync --project tools/emu python tools/emu/ai_town_path_actions.py --cpp > build/ai-town-path/cases.cpp
c++ -std=c++20 -Icomponents -Icomponents/d2s -Icomponents/txt build/ai-town-path/cases.cpp build/components/rules/librules.a -o build/ai-town-path/cases
build/ai-town-path/cases > build/ai-town-path/cases.txt
uv run --no-sync --project tools/emu python tools/emu/ai_town_path_actions.py --cases build/ai-town-path/cases.txt --exe "$GAME_EXE"
```

`tools/emu/ai_town_path_dispatch.py` uses the same cases to run FUN_005e7080
and its selected actions. The cases have one path point and use the same
seed, which selects that point; paths with no point and the no-selection
branch are not checked. After generating the cases above:

```sh
uv run --no-sync --project tools/emu python tools/emu/ai_town_path_dispatch.py --cases build/ai-town-path/cases.txt --exe "$GAME_EXE"
```

`tools/emu/ai_town_return_home.py` compares the existing-home branch of
FUN_005e6860 with `npc_heed` at 65 horizontal distances, including the
16-subtile boundary. The no-home branch and two-dimensional distances are
not checked; distance and command allocation are hooked.

```sh
mkdir -p build/ai-town-home
uv run --no-sync --project tools/emu python tools/emu/ai_town_return_home.py --cpp > build/ai-town-home/cases.cpp
c++ -std=c++20 -Icomponents -Icomponents/d2s -Icomponents/txt build/ai-town-home/cases.cpp build/components/rules/librules.a -o build/ai-town-home/cases
build/ai-town-home/cases > build/ai-town-home/cases.txt
uv run --no-sync --project tools/emu python tools/emu/ai_town_return_home.py --cases build/ai-town-home/cases.txt --exe "$GAME_EXE"
```

`tools/emu/ai_town_linger.py` compares the active-linger branch of
FUN_005e6ae0 with `npc_think` over 85 horizontal distances and remaining
counts, and each walk's path type: game.exe's count of linger walks
(0x88cadc, read at 0x5e6b24, one for every NPC, from 0) a multiple of 4
gives the side walk (FUN_005de190(5) at 0x5e6b42), else a player's path (1
as 7, 0x5e6b56); it goes up after each walk (0x5e6b6c). d2d keeps the count
in `World::npc_linger_walks`. Command lookup, distance and movement are
hooked; later branches of the function are not checked. The NPCs' other
walks (the visitor's, FUN_005e68f0 at 0x5e69bf; a special mode's, 0x5e6c9f;
a path point's, FUN_005e6de0 at 0x5e6e1c) are all a player's path.

```sh
mkdir -p build/ai-town-linger
uv run --no-sync --project tools/emu python tools/emu/ai_town_linger.py --cpp > build/ai-town-linger/cases.cpp
c++ -std=c++23 $(for d in components/rules components/rules/*/ components/d2s components/txt; do printf -- "-I%s " "${d%/}"; done) build/ai-town-linger/cases.cpp build/components/rules/librules.a -o build/ai-town-linger/cases
build/ai-town-linger/cases > build/ai-town-linger/cases.txt
uv run --no-sync --project tools/emu python tools/emu/ai_town_linger.py --cases build/ai-town-linger/cases.txt --exe "$GAME_EXE"
```

So an NPC picks a random point of its path two thinks in three, walks
there and lingers 12 (or 20) thinks of 10 frames, walking back when pushed
over 3 off; a point with action 4 / 5 ends with S1 / S2 there, facing its
way (Warriv's turn, Charsi at the anvil). A walk ends with a think at once
(WL's mode end), a special mode at its end goes NU and thinks aidel (15)
frames on (monster-ai.md "When it thinks").

## The visitor — FUN_005e68f0 (ECX game, EDX unit, stack the block)

Checked: `tools/emu/npc_visitor.py` runs it and the first think
(FUN_005e6800) natively; `tests/monsters/test_npc_visitor.cpp` runs d2d on
its cases.

Only for an NPC with an interact holder (monster data +0x30, whose first
word heads the list FUN_00572c10 adds a talking player to).

- **Who.** FUN_005ddf20 → FUN_005dd0b0 with callback FUN_005dde80: a
  player (type 0) under 16 off by FUN_005dc380 (each axis gap less the
  NPC's size, FUN_00620510: MonStats2 +8, 2 for the camp's; then the larger
  plus half the smaller) and, for an NPC with the interact flags, only one
  FUN_00544590 says yes to: the NPC has a quest message for them (the "!"
  balloon, quests.md). None: the NPC itself. Among several players
  (FUN_005dde80, ECX/EDX the NPC, the candidate, the best so far
  {unit, distance}): for an NPC with the interact flags (class record
  +0xd & `DAT_006ce26c`) a candidate replaces the best only when it has
  the "!" and is strictly nearer, so the nearest such player wins, the
  first met on a tie; for one without the flags every player under 16
  replaces it, so the last met wins.
- **Talking** when the list has a player (FUN_00572dc0), the visitor is in
  it (FUN_00572de0), or the visitor is busy (FUN_00535060: in an
  interaction), or AI control +0x14 > 0. Then: with +0x14 over 36 and the
  NPC over 2 off (+0x18, +0x1c), a walk there (FUN_005ded90; bugs.md 16:
  no path, the think comes aidel on); else with +0x14 > 0 its path stopped
  (FUN_00648730) and stand 8. +0x14 then counts down (below 0: reset to 0).
  With +0x14 at 0 nothing is scheduled (it returns 1 with no FUN_005de080).
  NU has no end event (mode table 0x6e2260, monster-ai.md) and the talk's
  end (FUN_0054b9f0 -> FUN_00572f20) schedules no think, so the NPC stands
  till a talk with it starts (FUN_00548b00 case 1 thinks next frame).
- **Else**, with a visitor that isn't the NPC:
  - under 3 off (or over 23): path stopped; AI control +0x18 at 0 → 60
    and the player gets unit sound 0x12 (FUN_00553380: the client's
    FUN_004cbde0 → FUN_004e0590, a greeting), else it counts down; stand 20.
  - else FUN_005e6860(16): over 16 from home (command 10) → command 4 =
    {home, 12, 10}, stand 10. Otherwise pace type 1 (FUN_005de190) and a
    walk toward the player (FUN_005de6d0 → FUN_005de4e0, mode 2): at most
    3 subtiles (distance − 2 under 5), ending 2 off, the step split between
    the axes by their gaps and both raised by one until they sum to it.
- **A talk's start** (FUN_00548b00 case 1, within 0x33, NPC MonStats +0xd
  with both interact bits): the NPC's path stopped, AI control +0x14 = 40
  (FUN_0058ec00), its pending think dropped and one next frame; then the
  player, within 6 and not busy, is added to the list (FUN_00573020 →
  FUN_00572c10).

So an NPC with a "!" for you walks up to you inside 16 subtiles, greets
you 2 off and every 60 thinks after, and doesn't stray past 16 from
home; talked to, it stands. Nothing on the server turns it: it faces you
because it walked to you. (Read from the code; npcs.py has no player.)

## The talker list

The list behind monster data +0x30 (the visitor above reads it) is a chain
of 12-byte nodes {talker, state, next}, the newest at the head (monsters.md
has each function's registers). Run for real by `tools/emu/npc_talkers.py`
on one stream of operations; `rules::NpcTalkers`
(components/rules/ai/npc_talkers.hpp) replays it (test_npc_talkers).

- **Join** (FUN_00572c10, from a talk's start, FUN_00548b00 case 1 through
  FUN_00573020): no one is added while the talker is with a unit already
  (FUN_00554d00: its +0x6c set and the unit at +100 found), to an NPC in
  mode 0 or 0xc, or for a talker FUN_00535060 calls busy (exactly 1: an
  interaction by FUN_00554100, FUN_0063c1e0 of its inventory, or player
  data +0x4c, whose other non-zero values don't refuse). An NPC whose class
  lacks MonStats' interact bit (FUN_00457490(class, 9)) answers 1 and adds
  no one; Tristram's Cain (class 0x92) adds no one once a1q4's +0x93 is
  set (FUN_00594610); a talker listed already answers 1. Else {talker,
  state 0} goes on the head, then the hire list's roll (FUN_00576770), the
  quest hook FUN_00543d10 and the NPC's info message (0x27). +0x93 is set
  when a talk with Tristram Cain closes (FUN_005921b0). d2d: the item in
  the hand and +0x93 are asked (`TalkGate::busy` / `cain_done`); its World
  keeps no interaction or +0x4c.
- **Chat** (FUN_00572e60, C->S 0x2f through FUN_0054b930): the talker's
  node goes from state 0 to 1.
- **End** (FUN_00572f20, C->S 0x30 through FUN_0054b9f0): after the quests'
  "talk closed" (FUN_00543d50), the talker's first node in state 1 or more
  is unlinked and its interaction reset (FUN_00554190, when FUN_00554100
  calls it one); with the list then empty the vendor's gamble list for
  that player goes (FUN_00537190, store.md "Gambling"). A node in state 0
  is unlinked and reset, no gamble list touched.
- **Gone** (FUN_00573180, from the quests that take an NPC away; flag byte 0,
  Jerhyn's callers 1): every talker told (FUN_0053d6d0, DL 0x62:
  S->C 0x62, 7 bytes {0x62, unit type 1, unit id}, client LAB_004b5320:
  unit flag +0xc4 |= 2, selectable, then the NPC window shut by the dialog
  state 0x7c0c6b) and reset (FUN_00554190: unit +0x64 = -1, +0x68 = 6, +0x6c = 0),
  the callback (if any) run with each talker, the list emptied. Callers:
  - Nihlathak's leave of Harrogath (+0x88; FUN_005893e0's block on +0x93 ->
    FUN_00589340, also FUN_00589540): clears when FUN_00572dc0 says anyone is
    listed, no callback, then the unit goes (flag +0xc4 |= 1) regardless.
    d2d: `World::nihlathak_leaves`, `World::clear_talkers`.
  - Anya's return (FUN_005890b0, over the monsters of class 0x20f, the frozen
    Anya) and Tristram's Cain (FUN_005928c0, class 0x92): with anyone listed
    they clear with a callback (FUN_00589070 / FUN_00592880: S->C 0x5d
    `{0x21, 0x20}` / `{0x04, 0x01}` to each talker) and return 1 without
    removing the unit; with no one listed the unit is removed. Those 0x5d
    are not log news: the client's FUN_004a2cb0 runs LAB_004a2c90 (quest
    0x21, flags 0x20) or LAB_004a2c70 (quest 4, flags 1) over its monsters
    (FUN_00464990), which takes +0xc4 bit 1 (selectable) off class 0x20f /
    0x92: the talker's client can't click her / him.
  - Jerhyn (FUN_0059ef70 / FUN_0059f0c0, +0xc == 1 and his unit found): clear
    (flag 1: only a talker whose interaction names him is reset), and the
    move is skipped (FUN_0059ef70 returns; FUN_0059f0c0's case 0x28 goes on).
- d2d: `World::clear_talkers` sends each talker `ev::OpenUI::shut`, and
  `ev::OpenUI::unclickable` with a callback; the session shuts that NPC's
  windows (`ClientSession::shut_npc_windows`) and passes the NPC over till
  the level changes. ponytail: the client's unit is made anew when its room
  comes back, not only on a level change. A game joined to game.exe doesn't
  handle 0x62 or these 0x5d. tests/game/test_quest_talkers.cpp; the packets
  and the client's handlers: `tools/emu/quest_talker_gone.py`.
- FUN_00579130 resets a talker, then unlinks its node (FUN_00572e00);
  what its callers FUN_005350f0 / FUN_005351c0 are isn't traced.

## A busy player — FUN_00535060

`FUN_00535060(ECX unit)`: 0 for a null unit or one whose first word isn't 0
(not a player). Else 1 when the interaction byte (+0x6c; `FUN_00554100` also
yields +0x68 the kind and +0x64 the id) is set, or when the inventory at +0x60
holds a cursor item (`FUN_0063c1e0`); else the player data's +0x4c
(`FUN_006221a0`), the movie flag, as it is (0 or 1 in play). Oracle
`tools/emu/player_busy.py` (the real code, `FUN_006221a0` and `FUN_0063c1e0`
hooked; `--mutation-check` 6 ways).

- **The interaction is set** by `FUN_00554120(unit, kind, id)` (a no-op while
  set) and reset by `FUN_00554190`. Setters read: `FUN_00572c10` (an NPC's
  talk, as it lists the talker), `FUN_00564cd0` (the stash, object class
  0x10b: kind 2), `FUN_005bf0c0` (kind 4), `FUN_00584e30` (the waypoint),
  `FUN_00582610`, `FUN_0059dc70` (the orifice), `FUN_00566e60` (kind 0, two
  players). Resetters: `FUN_00572f20` (C->S 0x30), `FUN_00564d50` (the stash's
  close, 0x12), `FUN_00566ae0` (the Cube's close, 0x17), `FUN_005350f0` /
  `FUN_005351c0` and others, not traced past their calls. Which function opens
  "a trade" (kind 0 was read in `FUN_00566e60`'s player-to-player pairing) and
  the Cube's open isn't traced.
- **The movie flag is set to 1** (and S->C 0x61 {n} sent, only when it wasn't
  1 already, `cmp [+0x4c], 1; je skip`) by `FUN_005467e0` (Warriv {2},
  Meshif {3}, Tyrael's branch {5}), `FUN_00546ac0` ({4}, the hellgate) and
  `FUN_005b4a80` (the classic Diablo end); `FUN_0058e740` (the last portal,
  {7}) sets it after its own `FUN_00535060` answered 0 and
  `FUN_00554190`. So does `FUN_005b5880` (Tyrael's portal, OperateFn 73), the
  first time (word 0x1c bit 0 clear), with a client (`FUN_005531c0`) not busy:
  0x5b5941..0x5b5980, +0x4c = 1, S->C 0x5d {0x17, 2} and 0x61 {5}.
- **It is cleared** by C->S 0x48 (`FUN_0054c590`, names.tsv): an answer 2 when
  already 0, else `FUN_005350b0` (+0x4c = 0, fatal "line 0x1c7" if it was 0).
- **Callers** (game-calls.tsv): the NPC talk (`FUN_00548b00` case 1 and
  `FUN_00572c10`), ground and stored items to the cursor (`FUN_0055cf50`,
  `FUN_00560420`), `FUN_00566e60`, the waypoint (`FUN_00584e30`), the orifice
  (`FUN_0054c380`, `FUN_0059dc70`), the merc's items (`FUN_0054d430`), the
  last portal, `FUN_005bf0c0`, the NPC visitor (this file, "The visitor") and
  others.
- **d2d** (`World::player_busy`, components/game/world/busy.cpp): the hand,
  the player listed among an NPC's talkers on its level (the talk's
  interaction), `Player::storage_open` (the stash, off at cmd::CloseStorage),
  `Player::waypoint_open` (set as the panel opens, never for a busy player;
  off at cmd::Waypoint, level 0 the panel shut with no travel),
  `Player::cube_open` (cmd::UseItem on the Cube, which ends the stash's and
  does nothing for a player busy otherwise; off at cmd::CloseStorage of the
  Cube) and `Player::cutscene` (`tests/game/test_panel_interactions.cpp`).
  Used at the NPC talk's gate (`TalkGate::busy`:
  with the player already listed even the same NPC's second click is refused,
  as the original's) and the visitor's busy test. `World::start_movie` sets
  that player's flag and `movie` unless the flag is set already, at Warriv's and
  Meshif's caravans and the hellgate. The flag goes off in `World::tick` once
  their `movie` was taken: d2d's screen plays the video between two ticks, so
  that tick is its C->S 0x48. The last portal (act5.cpp) sets both for its
  taker. **Not ported:** the classic end's (the game closes), a LAN joiner's
  movie (d2d's view carries none), the other interactions (orifice,
  trade) and the pickup callers' busy tests.

## Checked

`tools/emu/npcs.py <seed>` runs game.exe's FUN_005e7130 on the camp's
NPCs (the game made, the camp populated), its effects hooked; `drlg-dump
... npcs` runs `rules::npc_think` the same way. `THINKS=150 uv run python
diff_drlg.py 1-40 0 npcs`: 40/40.
npcs.py's game has no quest records (objgroups.py `QUEST_STUBS` answers
0x5448b0 and 0x5448e0 with 0), so Lut Gholein's palace InitFns 18
and 19 make no Jerhyn and no guard there; `drlg-dump ... npcs` turns
`Spawning::quest_records` off to match. `diff_drlg.py 1-20 40 npcs`: 20/20
(2026-12-17).

## In d2d

`rules::npc_think` (components/rules/ai/town_npcs.hpp) is the think;
`npc_patrol` (components/game/ai.cpp) drives it: stands as frames, walks
along its path (`follow_path`) at Velocity, the special modes as S1 / S2 for their
animation's length. The visitor: `NpcVisitor` (`npc_patrol` fills it
from the player and the NPC's `alert`). Not here (ponytails): the greeting
sound, game.exe's pathers for the walk. The talker list is `World::npc_talkers`
(by level and NPC): joined at the talk start (World::tick), chatting and ended
by cmd::Chat, dropped on a trip or a leave (World::drop_talker); `npc_patrol`
reads each NPC's own (`NpcHeed`), and a closed store keeps a gamble list while
someone else is still listed.

## Act 2's town AIs — Towner and Vendor

Lut Gholein's named NPCs are AI Npc too; its townsfolk and guards
(act2male 195, act2female 196, act2guard1 203) are MonAI 41 Towner, its
market traders (act2vendor1 204, act2vendor2 205) MonAI 42 Vendor. The
AI table (0x73ca18 + 16 × row, `{targetMode, init, think, -}`): 1 Idle
FUN_005b0cd0, 32 Npc FUN_005e7130, 41 Towner FUN_005e7540, 42 Vendor
FUN_005e9e00, 81 JarJar FUN_005e7590 (act2guard2).

- **Towner** (FUN_005e7540): FUN_005e6800 (home), FUN_005e6ae0 (the
  commands), FUN_005e7080 (the wander), else stand 12 — the Npc think
  without the classes' steps and the visitor. A towner with no DS1 path
  stands.
- **Vendor** (FUN_005e9e00): one step of the unit seed; `low % 100 < 20`
  → mode 8 (S1, FUN_005ddfc0(8, 0, 0)), else stand 30. No path, no walk.
- JarJar (FUN_005e7590, the palace guard): its home is AI control
  command 10 (FUN_0058eef0(unit, 10): +0xc, +0x10; +0x18 the frame it last
  moved or heeded). Till he stands aside (FUN_0059b8b0: record 0xb with
  data+0x18 / +0x19 clear and data+0x40 2; no record counts as aside): no
  more than once 200 frames, home from over 1 off (FUN_005ded90), else the
  Npc's visitor (FUN_005e68f0); stand 20. FUN_0059b8f0 swaps the spot for
  data+0x30 / +0x34 (4 up for +0x19) and drops the heeding while +0x18 /
  +0x19 are set, but nothing sets them (stubs.md FUN_0059b8f0): dead. Aside: to 3 north of home
  when over 7 off (over 2 once data+0x40 is 2, FUN_0059aec0); else the
  visitor, then stand 120 in any case: that stand sets NU at once
  (FUN_005de080 → FUN_005a7c20), so a heed's walk is cut and only its
  greet and facing stay. The code after a heed that didn't act (a heeded
  player within 12: rand(1000) < 100 a spot 2 about it, FUN_005df530,
  stand 200; else rand(1000) < 50 a wander 3, FUN_005de200) never runs:
  the guard's interact holder makes FUN_005e68f0 act on any player by, and
  with no player FUN_005ddf20 hands back the guard himself, which skips
  it. d2d: `rules::jarjar_think`, aside from `ArcaneQuest::guard_state`.
  Checked: `tools/emu/jarjar.py` runs FUN_005e7590 natively on 3000
  random scenes (helpers hooked; npcs.py can't, object 122's InitFn makes
  him) and `--dump tests/jarjar_cases.inc` is replayed by test_monsters.

d2d: `Npc::town_ai` (MonStats AI), `rules::npc_think(..., towner)` and
`rules::vendor_think`. A built level's NPCs (Lut Gholein) take their DS1
path, the spot they were made on (the free one nearest their preset spot)
and their unit seed after the init's draws (made(): the look, which for a
townsfolk composite rolls its pieces, then the stat).
Checked: `THINKS=30 diff_drlg.py 1-20 40 npcs` (npcs.py with level 40:
act 2 made for it, the Jerhyn markers stubbed, each unit's MonAI think):
20/20.

## Flavie — MonAI Navi (58), FUN_005e7e20

Flavie (navi, MonStats 266; made by FUN_006664a0 at the Blood Moor's way
to the Cold Plains, MonPreset Act 1 row 20) is an NPC (MonStats `npc`), so
d2d keeps her out of the fight and runs her think with the town NPCs'
(`npc_patrol`). ECX game, EDX unit, the driver's block on the stack; AI
control is block [0].

1. Monster data +0x30 holds a talking player (FUN_00572dc0): stand 10.
2. FUN_005ddf20(&flag) picks the player she heeds (the visitor search
   above, FUN_005dde80; none hands back Flavie herself). That a player
   (type 0), not busy (FUN_00535060), rand(3) on her unit seed not 0
   (drawn only here, after the busy test) and the flag set: her greeting
   timer (AI control +0x18) at 0 becomes 60 and she greets
   (FUN_00553380(unit, 0x12, player): the unit sound the town NPCs'
   heeding plays); a negative timer goes to 0, a positive one counts down
   by 1. Stand 20.
3. Else `FUN_005ddc30` asks the ordinary target search (`FUN_005dd610`,
   then `d2d_unit_search` and `FUN_005dd510`) for her second hostile target.
   It writes the target's unit distance through `FUN_00622c40`; below 25,
   `FUN_005ddf90(4, target)` builds a mode context (`FUN_005a7e60`) and
   starts A1 (`FUN_005a7c20`). With no target, or one at least 25 away, she
   stands 50 frames (`FUN_005de080`). The think has no direct global write;
   its effects are Flavie's AI-control greeting timer and unit seed, the
   unit sound call, or the mode/event state changed by those callees. The
   search callees read the game's unit lists and target state.

- **The flag word is not set before the search** (0x5e7e62..0x5e7e66: `lea eax, [ebp-4]`,
  `push eax`, with no store to [ebp-4] before). FUN_005ddf20 writes it only
  when the player is under 4 off, so past 4 the gate reads whatever the
  stack held there. Which value that usually is was not traced (the
  driver's earlier calls at that depth). A bug, confidence high for the
  read, the effect unknown; not yet in bugs.md. d2d takes the evident
  intent: the flag only under 4.
- **Her A1** (`FUN_005a7670`, the A1 mode's server function): with no skill
  set, `FUN_005a6d50` fires her MonStats MissA1 (`rogue1`) at the mode's
  target through `FUN_0056ecb0`, skill 0 at MonsterSkillBonus + 1, as any
  monster's MissA1; nothing there tests for an NPC. The arrow is hers
  (alignment 2, MonStats Align 1), so it strikes the monsters hostile to her,
  and a kill by it is no player's (`FUN_0057e7b0`): no experience. Its blow is
  rogue1's own 1 plus her A1 damage (0) at SrcDamage 128 / 128.
- **d2d:** `rules::navi_think`, `TownAi::navi`. `npc_patrol` asks
  `second_target` (`ai/search.cpp`, the merc's `FUN_005ddc30` search) for her
  pick and starts A1 when its unit distance is below 25. A nearer secondary
  doesn't stand in for a primary out of reach. At A1's action frame the
  arrow is due (`NpcShot`), and `World::tick` fires it before the fight's
  frame (`Fight::npc_shot`).
- **Checked:** `tools/emu/navi.py` runs FUN_005e7e20 natively on 3000
  random scenes, the stale flag word a scene input written at [ebp-4]
  before the call; `--dump tests/navi_cases.inc` is replayed by
  test_monster_thinks. `tools/emu/ai_good_npc.py` checks eight hand-made
  cases of the same think.

## The Kurast Docks (level 75)

The docks' DS1 holds Cain, Asheara, Alkor, Ormus and Meshif with paths
(MonAI Npc), act3male / act3female (294 / 296, Towner) and three act3hire
(359, MonAI Hireable: Fight monsters, the merc's think). Natalya (0x129)
loads as object 0x17e (FUN_00665950). Three marker objects (token `ss`)
make NPCs as their rooms come up, each through FUN_005b2f20 (no DS1
path), on the game's quest words (FUN_00544760 → FUN_0065c310: word ·16 +
bit of game +0x10f4 +0xc):

| object | InitFn | makes |
|---|---|---|
| 378 | 49, FUN_005b70b0 | Hratli (0xfd) at it, while word 0x10 lacks bit 13 |
| 379 | 50, FUN_005b7160 | Hratli at it (his shop) once word 0x10 has bit 13; its unit +0xc4 \|= 0x3000000 |
| 382 | 52, FUN_005bce80 | Natalya at it, else within 3, while word 0x16 lacks bit 13 |

Each keeps its unit in a quest record (types 0xe, 0x14: +0 / +1 made, +0xc
the unit id) so a room coming up again doesn't make a second one.

Checked: `diff_drlg.py 1-20 75 npcs` 20/20 and `LEVELS=75 diff_drlg.py
1-20 0 game` 20/20 (the oracle stubs the quest-word read as clear:
objgroups.QUEST_STUBS).

## The other wanderer — FUN_0054ef50

Unrelated to the town: when a room's seed step (FUN_0054f060) has its low
15 bits clear in a room not in town (room1 +0x78) of a level with MonWndr
(Levels.txt +0x2e), FUN_0054eff0 rolls rand(100) < 3 on it and, with fewer
than 3 made in the game's region (+0x2c4), FUN_0054ef50 makes one of the
act's wandering monsters (table 0x731b2c by act, 0x731b30 {first, count})
at a free spot (FUN_0054dc40, FUN_005b2f20) and adds it to list 8
(FUN_005b1990). About 1 room in 1.1 million. The table: 0x731b2c holds one id, 270 (rogue2, RogueScout,
GoodNpcRanged), and only act 0 has a non-zero count ({0, 1} at 0x731b30;
acts 1..4 {0, 0}): the wanderer is always that rogue scout, only in Act 1
(emu dump). FUN_0054ef50 draws rand(count) on the room's seed (`ECX` room
+0x6c at 0x54ef7e), one step for a count of 1, then FUN_0054dc40 with no
unit and no entrance test, FUN_005b2f20 radius -1 mode 1.

Its think, GoodNpcRanged (MonAI 60, 0x73ca18 + 60 x 16: search type 0, no
init, think FUN_005e7ac0; ai-control.md): no target is looked for; out of
NU it stands 5; out of town with the second target (FUN_005ddc30) under 20,
30 % A1 at it (class 0x10f would cast Skill1: roguehire, whose AI is
Hireable), 30 % circles 4 round it (FUN_005df7d0), else stands 10; else 20 %
wanders 5, else stands 10. Evil monsters find it in list 8.

d2d: `rules::wanderer_due`, `ObjectRooms::wanderer` (objgroups.cpp),
`Act1Thinks::good_npc_ranged`, the `GoodNpcRanged` row (game/ai/act1.cpp,
`no_search`); `tests/test_wanderer.cpp`, `tests/game/test_wanderer_fight.cpp`.
Its arrows strike the monsters hostile to it and pass the players' side by: FUN_005a8730
strikes only a unit hostile to the missile's owner (FUN_00554200) unless CollideFriend
(missiles.md). Its A1 at the second target goes at that unit though it searched for none
(ai.cpp's `at_second` makes the act targeted, so `ThinkCtx::use` chases it).

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_00572ea0`, `FUN_00572ee0` | state 1 (talking) to 2 (trading) as a deal opens, and its test, for the C->S trade handlers' refusal | keeps who talks to an NPC in World::npc_talkers and the open deal in Hero::store / hire list: no trading state on the talker's node |
| `FUN_00661390`, `FUN_006613c0`, `FUN_00661400`, `FUN_00661440` | the nth message of kind 2, 0 or 1 and the count of kind 2 | an NPC's messages are a vector of QuestMsg, walked by kind (apps/d2d/ui.cpp, apps/d2d/session/net.cpp) |
