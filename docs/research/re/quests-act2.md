# Act 2 quests — game.exe 1.14d

Started 2026-10-10 with what Lut Gholein itself needs. Conventions, flag
helpers and the record layout are in `quests.md` / `quests-act1.md`.

## The records

The quest init table at `0x731510` (24-byte records `{init fn, act, 0x64,
flag, record id, quest word}`), Act 2's rows:

| record id | quest word | init fn | file |
|---|---|---|---|
| 7 | 8 | `FUN_00598810` | act 2's opening (Jerhyn's greeting) |
| 8 | 9 | `FUN_00599340` | a2q1 Radament's Lair |
| 9 | 10 | `FUN_0059eb00` | a2q2 The Horadric Staff |
| 10 | 11 | `FUN_0059eea0` | a2q3 Tainted Sun |
| 11 | 12 | `FUN_0059f2a0` | a2q4 Arcane Sanctuary |
| 12 | 13 | `FUN_0059c280` | a2q5 The Summoner |
| 13 | 14 | `FUN_0059d5b0` | a2q6 The Seven Tombs |
| 0x1a / 0x1b | 0x1e / 0x1f | `FUN_0059e330` / `FUN_0059e530` | (later) |

`FUN_00543640(game, id)` finds a record by id (the list at game
+0x10f4); `FUN_00544760(game, word, bit)` reads the game's own quest
flags (game +0x10f4 +0xc). Record +9 is open in this game, +0xc its state.

**Log sends.** Each `FUN_00544300` call in these records (its flag 1 sends
the log to each player the record's callback passes) is listed with its
log, flag and d2d function in quests.md (the act 2 call-site table). d2d
raises each record's `news` at the flag-1 ones and `World::act2_update`
sends it (`tests/test_quest_log_sends_act2.cpp`); a2q2 has none (its log
goes out from the item pickup, `FUN_00599a30`, an event too: below). Not ported: Radament's
think's `FUN_00599420` (state 3, log 2, flag 1 only the first time) and
the Tainted Sun's join's darkness send.

## Jerhyn and the palace gate (a2q4.cpp)

Lut Gholein's DS1 holds two invisible objects named "jerhyn" (objects.txt
121 and 122, token `ss`). Their InitFns (table 0x731bc0) run as their
rooms come up; each finds the quest record of type 0xb in the game's list
and calls a2q4's hook:

- **Object 121** (InitFn 18 `FUN_005448b0` → `FUN_0059f380`): unless
  record +0xd (Jerhyn made) is set, when word 8 and word 12 lack bit 13
  and record 13 (the Seven Tombs) is open (+9) with state under 2:
  `FUN_00545340(2, 0x100, spot, 10, 100)` finds room by the object, then
  Jerhyn (MonStats 201) is made there (`FUN_005b2f20(x, y, 0xc9, 1, -1,
  0)`); +0xc = 1, +0x3c his unit id.
- **Object 122** (InitFn 19 → `FUN_0059f440`): unless word 14 has bit 13,
  the palace guard (331, act2guard2, MonAI JarJar) one subtile east
  (`FUN_005b3090(x + 1, y, 0x14b, 1, 0)`); event 7. Then, unless Jerhyn's
  made, he stands in the palace (`FUN_0059ef70`: x − 10 while record 13
  is open and under 2, else x + 15; y − 3) — except while words 8 and 9
  lack bit 13 and record 13 holds (he's outside then).
- `FUN_0059f0c0` (a2q4's level change, +0xac) moves him in on entering
  level 40 once record +0x11 is set (not ported).
- Moving him out of the outside spot (`FUN_0059ef70`, +0xc 1 and his unit
  found; `FUN_0059f0c0`'s case 0x28 the same way) first asks `FUN_00572dc0`:
  with anyone listed, `FUN_00573180(0, 1)` resets them (flag 1: a talker
  whose interaction names him) and the function returns, so he stays and the
  palace's stay unmade till the next call; else `FUN_0052e050` removes him
  and the palace spot is made. d2d: `World::show_palace` leaves the three
  Jerhyns as they are while it finds anyone listed on the outside one (it
  resets every listed talker; they all talk to him). tests/game/test_quest_talkers.cpp.
  Hearing him moves nothing (`FUN_0059af50` doesn't call it): his greeting
  plays out. d2d asks as a player's level changes, on the way in, where
  game.exe does on the way out of 40.
- **The harem blocker**: `BlockHaremRoomForPlayerAccess` (`FUN_0059b710`,
  called from `SetTimerByMonsterId`) spawns an invisible object (classId
  0x13e) 2 west / 1 north of the player — or, if that spot is taken, at
  the player's own spot — once per game (`bPortalJerhynSpawned`), unless
  Drognan's Summoner hint (`bDrognanSummonerHint`) already fired; it
  records the spawned object's GUID. `Objects_InitFn30_HaremBlocker`
  (`FUN_0059b7d0`) ties that object's visual/update flag to
  `nPortalPlacedState` on (re)creation, records the GUID again, and
  removes the object's collision once `nPortalPlacedState == 2` (the
  portal active) — the actual unblocking. Neither writes a
  `QuestRecord` bit. `Q14_CheckDurielProximity` (`FUN_0059b820`) is a
  per-player iterate callback, registered as data in
  `QUEST_JerhynNpcAILogic`: while the Seven Tombs quest isn't
  Completed/RewardAwaits for that player, it checks the player's
  distance to the harem-blocker's own coords (< 0x1f) and, on a hit,
  records `bDurielProximity` and the player's GUID — Jerhyn's AI uses it
  to notice a player waiting at the blocked door before Duriel's dead
  (checked by `tools/emu/quests_act2_jerhyn.py --mutation-check`).
- `Q12_SequenceFilterInlined` (`FUN_0059b4a0`), called from the thin
  `Q12_SequenceFilter` wrapper, is a2q4's real `fpSequenceFilter` body:
  the quest-chain pattern in `quests.md` ("Quest-chain SequenceFilter"),
  chaining into a2q5 the Summoner (`nSequenceQuestId`).

d2d: `rules::palace_spots` (quests.hpp, tests/test_quests.cpp); Lut
Gholein builds every candidate (`Npc::palace` 1..4) and
`World::show_palace` shows them as the quest bits stand.
It reads the game's flags (`World::game_bits`) and record 13's state
(`tombs.state`). The makes themselves are the objects' inits as their room
comes up (`objgroups.cpp` `palace_init`, gated by `Spawning::game_quests`,
`tombs_open`, `tombs_state`). Each spot is tried on the seed of the room
holding it, with that room's units (`FUN_005b2a00`: three steps at radius -1;
Jerhyn in the palace again at radius 2), and the unit is made off the game
seed (`tests/game/test_palace_makes.cpp`). Ponytail: FUN_00545340's spot search is the nearest free
spot.

## Act 2's opening (a2q0.cpp, record 7, quest 8)

`FUN_00598810`: +0xa = 1, state 0, no log (+0xd 0), blocks `0x738fc8`
(block 0: Jerhyn 201 string 253, kind 0; block 1: Cain 244 string 125).

- +0xa0 `FUN_005986b0`: Jerhyn without quest 8 bit 0 → block 0; Cain with
  quest 4 bit 14 (missed the rescue), not yet told → block 1.
- +0xcc `LAB_00598640`: 253 heard from Jerhyn → bit 0 and the game's word 8
  bit 13 (`FUN_00544720`): that's what moves Jerhyn into the palace
  (a2q4's objects read the game's flags). 125 from Cain → told.
- +0xd4 `LAB_005987d0`: a join with bit 0 sets the game's bit 13.
- +0xec `FUN_00598780`: Jerhyn's "!" while bit 0 is clear.

d2d: `rules::ActTwoOpening` (Cain's 125 too: `told` is data+0, and the talk
drops the player from quest 4's missed list as `FUN_005940a0`); the game's
flags are `World::game_bits`.

## Radament's Lair (a2q1.cpp, record 8, quest 9)

`FUN_00599340`: +0xa = 1, **state 1** (given out from the start), +0xd 4,
+0x10 = 13 (the Seven Tombs' record is next on the chain), blocks
`0x739218`, state → block `0x7398fc` (−1, 0, 1, 2, 3, 4). NPCs: Atma 176,
Warriv 175, Drognan 177, Fara 178, Greiz 198, Elzix 199, Geglash 200,
Lysander 202, Meshif 210, Cain 244. Radament is MonStats 229.

Bits: 0 done, 1 reward due, 2 Atma told, 3 / 4 under way (log 1 / 2),
5 the Book of Skill due, 13 took part, 14 killed by someone else, 15 closed.

| field | function | when |
|---|---|---|
| +0xa0 | `FUN_00598c40` | messages: bit 1 → block 3; rewarded → 4; else without bit 0, state ≠ 0 and (state < 4 or bit 13) → state − 1 |
| +0xa8 | `LAB_00598990` | Atma's talk closes after 304: log 1, one shot |
| +0xac | `LAB_00599130` | leaving level 40: off the rewarded list; state 2 (no bit 0 / 1) → 3, mark |
| +0xc0 | `FUN_00599020` | Radament dies (below) |
| +0xcc | `FUN_00598a70` | heard from Atma: 304 → data+8, state 2, mark; 334 with bit 1 → done (below) |
| +0xd4 | `FUN_00599230` | join (below) |
| +0xec | `FUN_00598910` | Atma's "!": no bit 0, and (open, state 1, no bit 15) or bit 1 |
| +0xf0 | `FUN_005991c0` | chain: stops while open and not done, else record 13's +0xf0 |

Mark (`LAB_005989e0`): no bit 0 / 1; state 2 → bit 2, state 3 → bit 3 if
log 1, else bit 4.

**Radament dies** (`FUN_00599020`, open): state 4, the game's word 9 bit 13,
+0xa8 = 0. Per player: `FUN_00598e20` (the player's room is the killer's
or next to it, no bit 0 / 1 → bits 13, 1 and 5; the party too,
`FUN_00598d40`); `LAB_00598dc0` (no bit 0 / 1 → bit 14, the notice);
`LAB_00598fa0` (bit 5 and no "ass" carried → a book to drop; bit 13 →
voice 0x32, the class's act2_complete_radament). A 12-tick timer (once,
data+10) → `LAB_00598f70`: state 4 → log 3. The books drop at him
(`FUN_00559a30`, code "ass" at +0xb8).

**Atma's 334 with bit 1:** bit 13 → (state ≠ 5: log 0xd, state 5, the
chain; closed: the game's bit 13); without it, a closed-with-reward-due
join's data+0x10 runs record 13's chain. Then bit 0 set, bit 1 cleared,
onto the rewarded list. No reward here: the book was it.

**Join** (`FUN_00599230`): bit 0 → if bit 5 and no book carried, bits 0, 1,
15, 5 clear (it's to be done again in a later game); the game's bit 13,
closed, state 0. Bit 15 → data+0x10 = bit 1, closed. Else bit 4 → log 2,
state 3; bit 3 → state 3, log 1; bit 2 → state 2, log 1.

**The Book of Skill** (item use, `0x55cd31` can-use and `0x55e3d0` use):
only with quest 9 bit 5; it clears bit 5, adds a skill point (stat 5,
`FUN_006272b0`) and the book is used up.

**The log** (client, `FUN_004a1950`): Act 2's records are 6..11 of
`0x7237a4` (quests 9..14); only the Seven Tombs (record 11, `0x723a64`)
has its own case.

d2d: `rules::RadamentQuest`, `World::radament_died`, the book in
`World::apply` (UseItem). Checked live (devctl, 2026-10-11): Atma 304 →
state 2 / log 1 / bit 2; out of town → state 3; the kill → bits
1 2 3 5 13, log 3, the book dropped; read → +1 skill point, bit 5 clear;
Atma 334 → state 5, log 0xd; the log's Act 2 tab says "Quest completed".
The kill's credit goes to the players in the Lair by Radament's body (its
room or one next to it, `World::near_room`, FUN_00598e20) and their party
(`World::radament_died`); the rewarded list is a player list; the chain goes
on to record 13 (`tombs.chain()`).

## The Tainted Sun (a2q3.cpp, record 10, quest 11)

`FUN_0059eea0`: +0xa = 1, state 0, +0xd 4, +0x10 = 0xb (the Arcane
Sanctuary next on the chain), blocks `0x73a188`, state → block `0x73a620`
(−1, 0, 1, 2). Bits: 0 done, 1 reward due, 2 the dark seen, 3 Drognan
told, 4 in the temple, 13 took part, 14 done by someone else, 15 closed.

| field | function | when |
|---|---|---|
| +0xa0 | `FUN_0059a270` | bit 1 → block 3; bit 14 → none; rewarded → 4; else open, state 1..3, no bit 0 → state − 1 |
| +0xac | `FUN_0059ee00` | into 44 / 45, state 0: the darkness timer (`FUN_0059edc0`: `FUN_004bc500(seed, 15, 17)`, 15 or 16 ticks on the quest seed, once; `tools/emu/eclipse_period.py`); into 40 with the dark pending: dark; out of 40: off the rewarded list, state 2 → 3 |
| +0xcc | `LAB_0059ebe0` | 348 from Drognan (177): log 1 → 2, state 1 → 2 + mark; 362..372 from anyone: bit 13 and not done → log 0xd, state 5, the chain; bit 1 → bit 0, rewarded (closed: the game's bit 13) |
| +0xd4 | `FUN_0059a5d0` | bit 0 / 1: the game's bit 13; bit 2: dark for them (`FUN_0059a570`), then bit 4 → log 2 state 3, bit 3 → log 2 state 2, else log 1 state 1 |
| +0xec | `FUN_0059a1c0` | the "!": no bit 0, and bit 1 over Atma, Warriv, Greiz, Elzix, Drognan, Lysander, Cain, Meshif, Geglash, Jerhyn; or Drognan in state 1 |
| +0xf0 | `FUN_0059a480` | the chain on to record 11 once done |

Mark (`LAB_0059a4f0`, no bit 0 / 1): state ≥ 1 bit 2, state 2 bit 3,
state 3 bit 4.

**The dark** (`FUN_0059a350`): log 1, state 0 → 1, the act's day into the
eclipse (`FUN_0061c450`) and each player sent S→C **0x53** `{u32 5, u32 0,
u8 1}` (`FUN_0059a100`). The client (`FUN_0061c240`) sets phase, time and
eclipse, its scale untouched: the eclipse phases (0x744480: 300° dawn,
0° day, 60° dusk, 120° / 180° / 240° night), no night's extra frame, and
the light falling 8 a frame to 32 whatever the hour (`FUN_0061bb80`).

**The altar** (objects.txt 149, InitFn 20 at 0x544910 → `FUN_0059a3f0`:
its room up → open and state < 2: dark, state 3; log 0 → 2; its mode
data+8). OperateFn 24, `FUN_0059a7e0`: a player who has it (bit 0 / 1) and
quest 10 done or carrying "vip" / "hst" gets voice 0x13; else once: mode
1, the sun back (`FUN_0061c4d0`, S→C 0x53 `{2, 0, 0}`: sunrise), state 4,
the game's bit 13; the operator bits 1 and 13 (14 off), then every player
on the altar's level without bit 15 (`FUN_0059a680`), the Act 2 parties of
those with bit 13 (`0x59a040`); bit 13 → voice 0x34
(act2_complete_tainted), bit 14 to those neither done nor due
(`LAB_00599fe0`); a Viper Amulet ("vip", item flag 0x10)
for each player without one, the staff or quest 10 done; the act's chest
class with quality forced magic (`FUN_00585b90`, EDX 4); rand(5) + 5 gold
piles on the quest seed (`FUN_00585970`); a 10-tick timer
(`LAB_0059a700`): state 4 → log 3.

**The quest seed** (`FUN_005438b0`, list +0x18): `{a game-seed step, 666}`
at game start (`FUN_00545d80` → `FUN_00650e40`), after sunitproxy:
`Spawning::quests`.

d2d: `rules::TaintedSunQuest`, `Day::set` / the eclipse (light.hpp), the
altar in `World::operate`; a joined game takes 0x53 (`NetGame::sky`).
Checked live (devctl, 2026-10-11): the Lost City darkens (light 32), the
Act 1 sky stays clear, the temple is state 3, the altar gives state 4 →
log 3, bits 1 2 13, the amulet, the chest roll and 8 gold piles, sunrise.
The rewarded list is a player list; the altar walks every player
(`World::sun_altar_walks`). N-player
gap: one day clock for all acts.

## The Horadric Staff (a2q2.cpp, record 9, quest 10)

`FUN_0059eb00`: +0xa = 1, the log its own (+0xe8 `FUN_0059e630`, +0xd 0),
blocks `0x739918` (ten, Cain 244 one line each: 335 scroll, 336 amulet,
337 shaft, 338 Cube, 339 staff; 0..4 kind 0, 5..9 kind 2 for 339, 335,
336, 337, 338). Parts: `tr1`, `msf`, `box`, `vip`, `hst`, each "carried"
by `FUN_00558110` (the cursor's, then every item the player owns; a
questdiffcheck item only from this difficulty on, stat 0x164).

Bits: 0 done (the staff in the orifice, a2q6), 1 reward due, 3 the scroll
read (or any part shown), 4 / 5 / 6 the amulet / shaft / Cube shown,
10 the staff shown, 13 / 14 done here / by others, 15 closed.

- **The pick** (`FUN_00599590`): the staff → 4 (5 once bit 10); else the
  first part not shown in the order Cube (3), scroll (0), amulet (1),
  shaft (2); else the last carried one shown (9, 6, 7, 8).
- **+0xa0** (`FUN_00599910`, Cain only): bit 1 → block 4; a new part → its
  block; else rewarded → 5; bit 0 → none; else the last shown, or with
  nothing carried block 6 if bit 3.
- **+0xec** (`FUN_005996c0`): Cain, bit 1 or a new part.
- **+0xcc** (`FUN_005997f0`): 335 → the scroll goes (`FUN_00544160` →
  `FUN_005440a0`), bit 3; 336 / 337 / 338 → bit 4 / 5 / 6 and 3; 339 →
  bit 1 off, 3, 10, 4, 6, 5, rewarded.
- **+0xe8, the log** (`FUN_0059e630`): 0 without quest 7 bit 0; bit 0 / 1:
  6 (5 with bit 10) till quest 14 bit 0, then 13 / 11 by bit 13. Else
  shaft + Cube + amulet → 3 (bit 6) / 2 (bit 3) / 4; the staff → 6 / 5;
  an unread scroll → 1; bit 3 → 2; any part → 4; a part lost (the Cube or
  shaft after its chest gave one, data+0x29 / +0x28; the amulet after the
  altar, record 10 data+4) → 9. "Lost" reads the record's counts, not the
  player's pack: 9 only while data +0x20 (Cubes), +0x24 (amulets) or +0x18
  (shafts) is 0. A join, a chest's or the altar's drop adds to them
  (`FUN_0059e850`, `FUN_0059e970`, `FUN_00599cf0`, `FUN_00599df0`,
  `FUN_0059a7e0`); the staff made takes one shaft and one amulet away
  (`FUN_0059e5c0`). `tools/emu/quest_staff_steps.py` checks it.
- **+0xd4** (`FUN_0059e850`): counts the parts carried; without bit 0,
  record 13 open and its data+0xb clear (the staff not placed) and no
  staff: unless all three parts are carried, the missing ones' shown bits
  (5 shaft, 6 Cube, 4 amulet) clear. `FUN_00545d80` puts each new record
  at the list's head, so record 13's join has already run: once the Tombs
  are done nothing clears.
- **+0xac** (`LAB_00599a00`): leaving 40, off the rewarded list.
- **Item pickup** (event 4 to record 9, `FUN_00599a30`; Items.txt quest 10
  binds `tr1`, `vip`, `box`, `msf` and `hst`, `FUN_00555d20`; `FUN_005439a0`
  runs it while record +0xa is 1: `FUN_0059eb00` sets it, `FUN_00544410`
  clears it). +0x14 = 0; the scroll with bit 3 clear → +0xb 1; the amulet,
  Cube or shaft → +0xb 2 with bit 3, else 6; then for those four the log
  goes to the picker (`FUN_00544190(game, player, 9)` at 0x599acb, the
  shaft's through `FUN_00599570`) when `FUN_00599510` passes (bits 0 and
  15 clear, or 13 or 14: `rules::quest_log_goes_to`). A read scroll and the
  staff send nothing. The act test is `FUN_00544190`'s (the player's level's
  act against the record's); the `FUN_00599510` call at 0x599a96, under the
  record's act, has its result unused. These are record 9's only
  `FUN_00544190` calls. d2d: `World::item_event` raises `ev::QuestNews{10}`,
  and the client reads no View change for quest 10
  (`ClientSession::take_view`). A corpse has its own newly clear
  player data and quest bits, so these four items pass `FUN_00599510` even
  when the owner is done. Both corpse makers attach the owner's client to it:
  the death path `FUN_0057f700` calls `FUN_005531c0(owner)` at `0x57f7b5`
  then `FUN_00553180(corpse, client)` at `0x57f7c7`; saved-corpse
  `FUN_00533850` (saves before 1.09) does the same at `0x5338ae..0x5338bc`. Thus
  `FUN_00544190` resolves the corpse's player-data `+0x9c` and sends 0x5d
  to its owner's client. d2d raises the same event on the acting owner;
  `tools/emu/staff_corpse_news.py`, `tests/game/test_staff_pickup_news.cpp`.
- **The chests** (objects.txt 355 / 356 / 354; InitFns 32 / 33 / 31 do
  nothing): OperateFns 40 `FUN_00599c10` (Sewers 3), 41 `FUN_00599cf0`
  (Maggot Lair 3), 39 `FUN_00599df0` (Halls of the Dead 3). Once
  (`FUN_00545850`: mode 0 only; mode 1 with a Mode1, else 2): the part for
  each player who wants it (the scroll: no bit 0 / 3; the shaft,
  identified: no bit 0, shaft or staff; the Cube: none carried), the act's
  chest class forced magic (`FUN_00585b90`, EDX 4), rand(5) + 5 gold piles
  on the quest seed.

d2d: `rules::HoradricStaffQuest`, the chests in `World::operate`, the
scroll's removal in the said path, the counts in
`rules::HoradricStaffQuest`. Checked live (devctl, 2026-10-11): the
three chests give their parts; Cain takes the Cube, then the shaft (bits
3, 5, 6); the Cube makes the staff (cube.md; bit 11, `FUN_0059e5c0`); the
orifice is a2q6's. The rewarded list is a player list, and the parts are counted from each
player's own items (`World::staff_items`, as each player).

## The Arcane Sanctuary (a2q4.cpp, record 11, quest 12)

`FUN_0059f2a0`: +0xa = 1, state 0, +0xd 5, +0x10 = 0xd, blocks `0x73a638`,
state → block `0x738d44` (−1, 0, 1, 2, 3, 4). Bits: 0 done, 1 reward due,
2..5 under way, 7 / 8 the palace guard's two lines heard, 13 / 14, 15.

- **Open**: the chain (`LAB_0059b500`: state 0 and open → 1, then on to
  record 13's +0xf0), from the Tainted Sun's done; or the staff made
  (`FUN_0059e5c0` → `FUN_0059b660`: open → state 1, log 1; closed → the
  guard stands aside, `FUN_0059aef0`).
- **+0xa0** (`FUN_0059b1c0`): the guard (331): line 186 (block 7) till he
  stands aside (data+0xe), then rand(3) + 8 on the quest seed (187..189).
  Others: bit 1 → block 4, rewarded → 5, else open, state ≠ 0, no bit 0,
  not past 4 without bit 13 → state − 1 (Drognan's 373; Jerhyn's 377; the
  town's 374..384; 385..395).
- **+0xec** (`FUN_0059aca0`): the guard while his line is news (bit 7
  before he stands aside, bit 8 after: data+0x40 / +0x46); Drognan in
  state 1, Jerhyn in state 2.
- **+0xcc** (`FUN_0059af50`): the guard's 186 → bit 7, 187..189 → bit 8;
  the thanks 397..407 with bit 1 → bit 1 off, rewarded; 396 (the journal):
  open and log < 5 → log 5; once, heard in the journal's room: the way to
  the Canyon (`FUN_00545340` spot, `FUN_0056d130`: object 60 to level 46),
  the game's bit 13; Drognan's 373 → state 2, data+4, the guard stands
  aside (`FUN_0059aef0`: data+0xe, +0x40 = 2, +0x46 if new, mark, the
  palace door); Jerhyn's 377 → state 3, log 3, mark.
- **+0xa8** (`LAB_0059ae60`): Drognan's talk shut after 373 → log 2, mark.
- **+0xac** (`FUN_0059f0c0`): into 74 → state 4 (from ≤ 3), log 4, mark;
  into 50 → bits 8, 7; out of 40 → Jerhyn's moves (palace_spots), off the
  rewarded list, state 3 (no bit 0 / 1) → 4, mark.
- **+0xd4** (`FUN_0059b530`): quest 11 done or quest 10 done or the quest
  under way → the guard stands aside; bit 0 / 1 → the game's bit 13; the
  staff carried → log 1, state 1; bit 5 → 4 / 4, bit 4 → 3 / 4, bit 3 →
  3 / 3, bit 2 → 2 / 2.
- **Mark** (`LAB_0059adb0`): state 2 → bit 2, 3 → bit 3, 4 → bit 4 (log 2
  or 3) / bit 5 (log 4).
- **Horazon's Journal** (objects.txt 357, OperateFn 42, `FUN_0059b970`):
  mode 1 once; every read its 396 (`FUN_005456a0`), its room kept; open
  and not state 5 → state 5, and each player in the Sanctuary without bit
  0 / 1, in order: bits 13, 1 and 0 set, bits 2..11 cleared, bits 8 and 7
  set (`FUN_0059b3f0`); else bit 14 (`LAB_0059b320`).
- **The Sanctuary's portal** (objects.txt 298, OperateFn 34,
  `FUN_005846b0`): shut, it opens (mode 1); open, 54 → 74 and 74 → 54
  (`FUN_0053aec0`). **Teleport pads** (OperateFn 27, `FUN_00581bf0`): the
  other pad of the row in the room, else a near room (the first on the room's
  unit list, +0x74: the newest made); the player beside it.

## The Summoner (a2q5.cpp, record 12, quest 13)

`FUN_0059c280`: state 0, +0xd 2, blocks `0x73af68` (0: the town's 408..418;
1: their thanks 419..429, greeting; 2: the same as topics), state → block
`0x73b278` (−1, 0, 1, 2). The Summoner is MonStats 250.

- **Open** (`FUN_0059c330`, from his AI's first attack think
  `FUN_005f85c0`): data+1; state 0 → 1; log < 2 → log 2, mark (bit 2 in
  state 1).
- **Dead** (+0xc0 `FUN_0059c150`): state 2; a 3-tick timer once
  (`LAB_0059bfd0`, run twice: first, data+9 clear, data+9 set and a player
  with bit 13 in the Sanctuary says voice 0x33, act2_complete_summoner
  (`LAB_0059bf80`), and it returns 0 (0x59bfee), so it's due again 3 ticks
  on; then log 4 (`FUN_00544300`, 0x59c006), data+8 clear, done: the voice
  on the 4th quest step, the log on the 8th); players by him (his room or next to it)
  without bit 0 / 1 → bits 13, 1 (`FUN_0059be70`); then every player with
  bit 13 brings their party's members in Act 2 (`LAB_0059c0a0`,
  `LAB_0059c020`); the rest bit 14 (`LAB_0059c0f0`).
- **+0xcc** (`FUN_0059bd70`): 419..429 with bit 1: bit 13 → log 0xd, the
  game's bit 13, state 3; rewarded, bit 0, bit 1 off.
- **+0xa0** (`FUN_0059bbc0`): bit 1 → block 1; rewarded → 2; open, state ≠
  0, not (bit 0 without 13), not (past 1 without 13) → state − 1.
- **+0xec**: the town's people with bit 1. **+0xd4**: bit 2 → log 2, state
  1. **+0xac**: out of 40 → off the rewarded list.

`tools/emu/quest_act2_balloons.py` runs the Arcane "!" and the Summoner's
+0xa0; d2d agrees.

d2d: `rules::ArcaneQuest`, `rules::SummonerQuest`, the journal / portals /
pads in `World::operate`, `World::canyon_portal` (portal slots 4 / 5).
Checked live (devctl, 2026-10-11): the staff made opens it; Drognan → 2,
Jerhyn → 3, the Sanctuary → 4; the Summoner's death (bits 1, 13, log 4);
the journal (bits 0 1 7 8 13), its 396 opens the Canyon portal, which
leads to the Canyon of the Magi. His first think opens it
(`Act2Thinks::summoner`); his death credits the players by him (his room
or one next to it) and their party (`World::kill_credit`). Gaps: the
portal draws as a town portal, not object 60's red one; the palace door's
mode.

## The Seven Tombs (a2q6.cpp, record 13, quest 14)

`FUN_0059d5b0`: open, state 0, its own log (+0xe8, `FUN_0059ca50`). The
true tomb is the act's boss tomb (act +0x94, `FUN_0061aeb0`; drlg.md
"Act 2's layout"). Bits: 0 done, 2 under way, 3 Tyrael's heard (Act 3
open), 4 Jerhyn's reward heard, 5 at Duriel's death, 6..11 the town's
lines after Tyrael, 13 took part, 14 by others, 15 closed.

- **Open** (`FUN_0059d450`): the chain from Radament's +0xf0, and from
  the Tainted Sun's through the Arcane Sanctuary's: state 0 → 1, then always
  on to the Tainted Sun's +0xf0 (0x59d477). d2d: `rules::act2_chain`.
- **Join** (`LAB_0059d4f0`): quest 10 bit 9 off; quest 10 done → the
  staff was placed in an earlier game (data+0xc, +0xd); bit 0 / 15 →
  data +0x3d (`0x59d5a4`; its only write) and nothing else; bit 2 → log
  1, state 2; bit 3 → 5 / 5; bit 4 → 6 / 5. The game's first player only
  (+0xd4; a later one's +0xd8, `LAB_0059d4d0`, clears word 10 bit 9).
- **A game joined done:** Tyrael is in the Lair and goes at his first
  think: `FUN_0059df50` returns true on +0x3d before its sweep for a
  player within 12, and `FUN_005ddf20` finds nobody, as it takes only a
  player he has a quest message for. A talk still holds him
  (`FUN_005e7350`). He goes as after the portal (`FUN_005ddfc0` mode 0,
  DT then DD), and `FUN_0059c750` sends unit event 0x36 to players with
  bit 13, which the save's load has just cleared (`FUN_0065c4d0`), so in
  an ordinary game nobody hears it. d2d: `SevenTombsQuest::tyrael_done`,
  `World::tyrael_frame`; test_tyrael_leaves.
- **Log** (+0xe8): Act 2 not opened (quest 8 bit 0) or done → 0; bit 3 →
  5; bit 4 → 6; closed → 0; bit 5 or state < 3 → the record's; else 0xc.
- **+0xac** (`FUN_0059d1c0`, levels 40..74): out of 40 → off the rewarded
  list; Duriel alive: into the true tomb → state 2, log 2 (from ≤ 1),
  mark; into the Canyon → state 2 (from 0), log 1 (from 0); into the Lair
  (73) at state ≤ 1 → state 2, log 2, mark.
- **Mark** (`FUN_0059c6c0`): state > 1, not done → bit 2.
- **+0xa0** (`FUN_0059c3c0`): blocks by state − 1: 0 Jerhyn's 430
  (greeting); 1 the town's 431..441 (Drognan quiet with the game's
  quest 12 bit 13, the journal's portal open: EDX 0xc at 0x59c61e); 2 Tyrael's 302; 3 the town's 442..452 with Jerhyn's
  442 and Tyrael's 302 as greetings; 4 the same, Jerhyn's not; 5 Meshif's
  450; 6 the six town lines (444..449, 452) as greetings. Nothing when
  done or past state 3 without bit 13.
- **+0xec** (`FUN_0059d300`): Jerhyn in state 1 (no bit 3 / 4) or with
  bit 3; Meshif with bit 4; Tyrael from Duriel's death till his portal;
  with bit 13, the town's six till their bit.
- **+0xcc** (`FUN_0059cb20`): Tyrael's 302 (once) → a town portal by the
  player (`FUN_0056d130`: object 59 to level 40), state 4; heard in the
  Lair without bits 13 / 3 / 4 → bits 13, 3 and Act 3 open
  (`FUN_0059c860` → `FUN_0059c810` → `FUN_00538680`), every player there; the
  party in Act 2 of each with bit 13 the same (0x59c9a0, 0x59c920: no bit 0,
  3, 4); not done and no bit 3 / 4 → bit 14 (`LAB_0059c9f0`). d2d:
  `tyrael_credit` (act2.cpp). Jerhyn's 430 → state 2, then the Tainted
  Sun's +0xf0 (0x59cc72); his 442 with bit 3 → state 5
  (bit 13), bit 4 on, bit 3 off. Meshif's 450 with bit 4 → the staff and
  its parts taken if quest 10 is done; bit 13: the game's bit 13, state
  5, log 0xd; done, bit 4 off, rewarded. The town's 444..449, 452 → bits
  9, 6, 7, 11, 8, 10.
- **+0xa8** (`LAB_0059c760`): talk shut: Tyrael's → log 4; Jerhyn's 430 →
  log 1, his 442 → log 6; mark.
- **Duriel's death** (+0xc0, `FUN_0059d050`): open → state 3, an
  8-tick timer once (`LAB_0059cee0`: log 3 unless 3..5); the killer,
  then (open or not) each player in the Lair (`FUN_0059cfb0`), without bit
  0 / 3 / 4 / 5 → bit 5, each bringing their party's members in Act 2
  (`LAB_0059cf20`); Tyrael talks (data+0x18 2).
- **The orifice** (objects.txt 152, token HA, 3 x 3, one frame a mode;
  InitFn 21 at `0x59db50`, an entry of the InitFn table `0x731bc0` that
  Ghidra has no function for; OperateFn 25 `FUN_0059dc70`). In order:
  1. **The click** (`FUN_0059dc70`), orifice in mode 0: with the staff
     carried (`FUN_00558110('hst ')`) the player turns busy on it
     (`FUN_00554120(player, 2, orifice id)`: player +0x64 the id, +0x68
     2, +0x6c 1), the orifice goes to mode 1, and S->C **0x58 {orifice id,
     UI 0}** (7 bytes, built at 0x59dd54) opens the panel. Without the
     staff: `FUN_00553380`, "I can't use this yet"; a busy player
     (`FUN_00535060`, an item in the hand among others) gets neither. In mode 1, a click by
     the player busy on it releases them (`FUN_00554190`) and sets mode 2.
  2. **The panel** is the item panel (`.\UI\UseItem.cpp`, act1-end.md
     "The item panel"): 0x58 UI 0 (`FUN_0045e490` -> `FUN_004c0550`) sets
     its kind `0x7c5470` = 0 and the object `0x7c547c`, and opens it
     beside the inventory (`FUN_004c0380`: panel 8). The staff is dragged
     into the slot, then the button (`FUN_004bfaf0`) sends **C->S 0x44
     {player, orifice, item id, 3}** (`FUN_00478700`, opcode in CL); the
     close box or button 1 (`0x4c02f0`) sends 0x44 {player, orifice, 0, 2}.
  3. **The server's 0x44** (`FUN_005852e0`): action 2 sends 0x58, sets
     the orifice back to mode 0 and releases the player. Action 3 with
     the orifice (class 0x98) and an `hst ` item: release, 0x58 (UI 1:
     the panel closes), mode 1, then mode 2, then `FUN_0059dd80(game,
     player, orifice)`.
  4. **Placed** (`FUN_0059dd80`): quest 10 bits 0 and 13, the staff and
     its parts gone (`FUN_00544160` 'hst ', 'vip ', 'msf '), the party's
     in Act 2 the same (`FUN_0059dbd0`; one trading keeps the parts); `FUN_00545760` (S->C 0x89); data +0xd and
     +0xe = 1; once (+3), the quest timer `FUN_0059d870` at
     **(Range - 75) / 20** of Missiles.txt row 338 `horadricstaff`
     (+0x96, Range 440, loader `FUN_00661b20` at 0x66250f): **18 ticks**;
     the orifice ends in mode 1; its room and the room 3 below are kept
     up (`FUN_0061aed0(room, 0)`).
  5. **The way down** (`FUN_0059d870`, data +0xd): object 100 ("Portal to
     Duriel's Lair", token SJ, 1 x 3, OperateFn 43) made 13 subtiles left
     of the orifice and 3 down (`FUN_00555230(x - 13, y + 3, game, room,
     1, 1, 0)`) in **mode 1**: its 16-frame opening (FrameDelta 200), then
     mode 2 held; placed in an earlier game (data +0xc), straight in mode
     2. Then data +0xb (open) = 1, +0xd = 0. The same function first
     looks at an object kept at data +0x28 by InitFn 37 (`FUN_0059da50`:
     mode 1 and a quest event after its frames); no objects.txt row has
     InitFn 37 in 1.14d, so that branch never runs.
  - **The quest clock**: a timer (`FUN_00543f10`) fires when the quest
    list's counter (game +0x10f4, +0x14) passes its due count
    (`FUN_00543e10`), and that counter steps once every **20 game
    frames** (`FUN_0052d870`: game +0xa8 % 0x14). So 18 ticks is 19
    steps, 361..380 frames (about 15 s), the hole opening about 75
    frames before the 440-frame `horadricstaff` missile is done.
  - **What the clients see** (S->C **0x89 {3}**, sent by `FUN_00545760`
    from `FUN_0059dd80` at 0x59de02; the client's quest event table
    0x7129d8, entry 3 at `0x46b100`, which Ghidra has no function for):
    the orifice found in the player's room (`FUN_0065a620(room, 2,
    0x98)`); `FUN_004dcd40(0x1252, 0, 0x2d5, 1, 0, 0, 0)` (not
    identified); client missile 338 `horadricstaff` at the orifice's spot
    (`FUN_004cdb40(player, 0x152, x, y, 0, 1)`), its motion set by
    `FUN_004da1d0` (0, 0, 0x28), `FUN_004da200` (0, 0, 0x200, 0),
    `FUN_004da2a0` (0, 0, 0x46, 0) and flag 0x20 (`FUN_004da6e0`); the
    overlay `light_jet` (Overlay.txt 0xb5, 13 frames) played once on the
    orifice (`FUN_00470390` kind 2); Duriel's (class 0xd3) graphics
    loaded ahead (`FUN_0046f870(0xd3, 1)`).
  - **The staff's light show** (missile 338: Range 440, `HoradricStaff`
    8 frames looped, one direction, additive, TravelSound
    `quest_horadric_staff_spin`). Every client missile gets a motion
    record (`FUN_004cd540`: `FUN_004da000`, then `FUN_004da690`), and the
    client's unit frame (`FUN_00480810`) steps it (`FUN_004da350`, gfx.md
    "The motion record") before the missile's own step (`FUN_004d2c70`).
    So the staff starts 40 up (0x28 << 11), rises 0x200 raw (a quarter)
    a frame, and stops at 70 (the limit, flag 0x20: at or above): 120
    frames. Its client function 31 (`FUN_004d6820`, table 0x72a398) then
    works on its remaining frames r (`FUN_0064a380`), x, y its spot:
    - r 0x145, 0x12c, ... 0xaf (325 down to 175, every 0x19): one of
      seven missile 340 `horadriclight` (`HoradricLightBeamstreaks`,
      Light 2, TravelSound `quest_horadric_staff_light`) at its offset
      from the staff, in its direction (the table at 0x6db7f0, 12 bytes a
      row {dx, dy, direction}: (3, -2, 4), (1, -3, 58), (3, 1, 13), (-2,
      -3, 49), (1, 3, 22), (-3, 0, 40), (-2, 2, 31)), its life r
      (`FUN_0064a2b0`, `FUN_0064a330`), so all seven end with the staff;
    - r 0x96 (150): the screen shake, strength r - 0x7d = 25, no ramp,
      hold 4000 ms, no fade (`FUN_00476a80`, rules/shake.hpp);
    - r under 0xa5 (165), r even: missile 339 `horadriclightning`
      (`LightningStrike`, Vel 20, 32 directions, Light 3, TravelSound
      `monster_lightning_1`) from (x, y) at (x - 13, y + 3), the way
      down's spot (block flags 0x21), 70 up (`FUN_004da1d0` 0, 0, 0x46),
      falling one a frame (`FUN_004da200` 0, 0, -1, shifted), direction
      0x15 (`FUN_006488a0`);
    - r under 0x96 (150): missile 150 `dust` (`FireSmoke`, Vel 4, Range
      100) from (x - 13, y + 3) at (x - 13 + 1 + rand(5), y + 3 - 5 +
      rand(10)) on the staff's seed (unit +0x20), `FUN_00621780(it,
      0x40)`;
    - then the missile step (`FUN_004d30c0`).
    On the staff's clock: the beams from frame 115 to 265, the lightning
    from 276, the shake at 290, the dust from 291; the way down comes 361
    to 380 frames after the staff went in (the quest clock), the staff
    goes at 440.
  - The orifice's ClientFn 8 (table 0x7277f0, at `0x4bdca0`): out of
    mode 0, the same load of class 0xd3 once (`FUN_004a30a0`, flag
    0x7c025d).
  - Its room coming up (InitFn 21): data +4, +0x20 the orifice's id;
    placed in an earlier game (+0xc) and not yet open: the 1-tick timer
    and mode 2; already open (+0xb): mode 2.
- **Tyrael** is the Lair's DS1 preset (`1:251`, NpcStationary) by
  objects 352 / 353; he stands there from the start, and leaves once his
  portal is open and no player is under 12 off him by `FUN_006416d0`
  (13 subtiles off on one axis still keeps him: each gap less 1 + 1;
  monster-ai.md, `tools/emu/tyrael_holds.py`).
- **Tyrael's door object** (153, InitFn 38, `FUN_0059dad0`): registers
  the door and initializes it in mode 0 while Duriel is alive. Duriel's
  death (`FUN_0059d050`, at `0x59d15c`) starts mode 1 on a loaded door
  and schedules the end of its animation 12 frames later. A door first
  loaded after the kill or with the quest completed starts in mode 2.
- When the staff was placed in an earlier game, the orifice can load
  after the player enters the true tomb. InitFn 21 (`0x59db50`)
  schedules `FUN_0059d870` when the object appears. The callback creates
  object 100 already open. See `tools/emu/duriel_prison.py` and
  `tests/game/test_duriel_way_down.cpp`.
- **The tomb map marker**: `Q14_SendTombLevelInfo` (`FUN_0059d6a0`)
  sends S->C **0x50** QuestSpecial type 0xd carrying (true tomb's level
  id − 0x42), from `Dungeon::GetHoradricStaffTombLevelId(act)`, so the
  client can mark the correct one of the 7 Tal Rasha tombs (the quest
  itself, `QUEST_TheSevenTombs`, names the count); it also
  caches the chosen level id into this quest's data. Read-only, no
  state transition.
- **The stairs down to the tombs** (an object's OperateFn, not
  identified in this batch): `Q14_OperateStairsToTombs`
  (`FUN_0059da10`) only lets the warp run (`TakeStairs`) when the
  warping unit is in a Walk animation and either the quest isn't
  introduced yet or `bPortalCreated` (the Duriel portal) is already up —
  gating the early stairs the same way the orifice gates Duriel's Lair.
  Two predicates read the same state elsewhere:
  `Q14_IsSevenTombsNotStarted` (`FUN_0059d7c0`, returns 0 while introduced
  and `nStateFlag < 2`, 1 otherwise; checked by
  `tools/emu/quests_act2_jerhyn.py --mutation-check`) and
  `Q14_IsSevenTombsAtState1`
  (`FUN_0059d7e0`, true only at `nStateFlag == 1`). None write state.

d2d: `rules::SevenTombsQuest`, the orifice in `World::operate`, its item
panel (the client's `use_item` kind 0, C->S 0x44 as `cmd::ObjectItem`:
`World::object_item`; a joined game's host gets game.exe's 0x44,
`c2s::object_item`, its 0x58 UI 0 opening the panel on d2d's nearest
object, `ClientSession::open_object_item`), its light show (S->C 0x89 {3}
as `ev::UniqueEvent`: `rules::staff_show`, the client's
`ClientSession::staff_show_tick`, light_jet through `ObjectFlash`),
`World::durielportal_open`, portal slot 6. Checked headless (devctl,
2026-10-11, quests 8..13 done by `debug quest`): into the Lair → state
2, log 2 (bit 2); Duriel's death → 3 / 3 (bit 5); Tyrael → 4 / 4, bits
3 and 13, his portal; Jerhyn → 5 / 6 (bit 4); Meshif → done (bits 0, 2,
5, 13). The way down is drawn as object 100 (SJ): OP for 20 ticks (the
client's counter, `object_op_ticks`), then ON; from an earlier game ON at
once (0x59d976). Gaps:
The log override (data+0x10 /
+0x14) isn't traced. Meshif's Sail East is below; the rewarded list is a
player list.

## Meshif's boat to Act 3

Client: table 0x7253e0's row {0xd2, quest 14, bit 0, set, FUN_004b6620}
gives Meshif (210) 3 entries, [1] 0xd38 "sail east" (handler 0x4b51a0,
C->S 0x38 kind 0). Server FUN_00579d60, hcIdx 0xd2: quest 14 bit 0 ->
FUN_0054b830(0x4b, 0) (Kurast Docks, tile 0), FUN_005467e0: unless quest
15 bit 0, quest 10's bits 0 / 13 when unset (and FUN_00544160 takes "msf "
and "vip " off the player), then quest 15's bits 0 / 13; the town's
waypoint. hcIdx 0x108 (Kurast's Meshif) sails back to 0x28.
d2d: `World` cmd::Caravan; Kurast Docks (DockTown3.ds1, LvlPrest 529)
builds, `diff_drlg.py 1-5 75 tiles units seeds` 5/5 (FUN_00665950's act 3
monster-to-object remaps: 0x129 -> 0x17e, 0x16e -> 0x194; act 5's too).
Checked headless both ways. Gap: FUN_00544160's item removal.

## The guards' act-progression gossip (not journal quests)

Two more pseudo-quest slots drive flavor chatter as the act's main
quests move along; neither shows in the quest log or touches a player's
`QuestRecord` beyond reading it.

- **Slot "Act2Guard4Gossip"** (`QUEST_Act2Guard4Gossip`):
  `Q15_Callback00_NpcActivate` (`FUN_0059e140`) only fires for
  Act2Guard4 (NPC 0x179, not Jerhyn — 0x179 is Act2Guard4's own
  class, distinct from Jerhyn's 0xc9). Once the Act2Guard4Gossip record
  itself is marked
  Completed, it picks one of 2 seeded lines; before that, once
  Radament's Lair is done, in progress or just-completed
  (`QUEST_RadamentsLair` Completed / JustCompleted / RewardAwaits, or
  the game-wide JustCompleted flag), it picks one of 3 seeded
  "post-Radament" lines (or, failing that gate, falls back to the
  2-line set). The RNG draw perturbs the player's own seed each time
  (same LCG step as elsewhere in quests.md). `Q15_ActiveFilter`
  (`FUN_0059e2c0`) mirrors the same gate to decide whether the option
  shows at all: active while Act2Guard4Gossip is neither
  Completed nor JustCompleted, or (once it is) still active for one
  more turn right after Radament's Lair just completed.
- **Slot "Act2Guard8Gossip"** (implied by namespace `A2Q8`; NPC 0x17a):
  `Q16_Callback00_NpcActivate` (`FUN_0059e3f0`) queues a single gossip
  line (index 0) only in the window where the Seven Tombs is open and
  `nStateFlag < 2`, the Tainted Sun is finished or never started
  (`nStateFlag` absent or > 3), and the Seven Tombs is neither
  RewardAwaits nor Completed for that player — i.e. after the Tainted
  Sun closes but before Duriel falls. `Q16_ActiveFilter`
  (`FUN_0059e4b0`) is the matching eligibility check, requiring the
  Tainted Sun's game-wide JustCompleted flag instead of the looser
  "finished or never started" read `Q16_Callback00_NpcActivate` uses on
  its own quest-data pointer.

Nothing to port: neither guard is in a DS1 that LvlPrest or LvlSub names,
and no code spawns one, so nobody can be asked (stubs.md).
