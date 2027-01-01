# Quests — game.exe 1.14d

The quest scripts are D2Game's `Quests/aNqM.cpp`, linked into game.exe.
The asserts name the files: a1q1.cpp, the Den of Evil, is at
`0x58fd20..0x590830`. d2d's port is `components/rules/quests/quests.hpp`
(`DenQuest`, test_quests).

## Flags

Each difficulty has 96 bytes of quest flags in the save (d2s +0x159), 16
bits per quest. `FUN_0065c310` tests bit `q*16 + b`, `FUN_0065c360` sets
it and `FUN_0065c3a0` clears it. `FUN_0065c3e0` clears bits 2..11.

The save loader (`FUN_00532be0`, after "Woo!" version 6) copies each
difficulty's block with `FUN_0065c4d0(dst, src, 0x60, 1)`: quest words
0..41 (bit k = 14, 30, .. while k < 0x2ae) lose bits 13 and 14 and take
bit 15 where bit 1 is set, so a game starts with no word's bit 13 or 14
(`rules::quest_bits_loaded`, at `World::take_character`;
`tools/emu/quest_load.py`). The client's copy of the packet (0x28, 0x29)
passes 0 and takes the bytes as sent.

Bit use in a1q1:

| bit | meaning |
|---|---|
| 0 | done (rewarded) |
| 1 | reward due |
| 2 | given (Akara spoke) |
| 3 / 4 | in the Den (4 when the log state is past 1) |
| 13 | cleared in this game (the player took part) |
| 14 | cleared by someone else (`FUN_00590080`) |
| 15 | closed |

Akara's reward also sets quest 41's bits 13 and 1. Quest 41 is her
stat/skill reset, which the reward opens.

### Flag buffer lifetime

`FUN_0065c430(pool)` takes its pool on the stack and returns a newly
allocated bit-buffer header. It allocates 0x14 bytes for the header and
0x60 bytes for the flags through `FUN_0040b430`, forwarding the pool to
both calls. It clears all 96 flag bytes, then `FUN_00410e40` initializes
the header: +0 the flag pointer, +4 the bit capacity (768), and +8, +0xc,
+0x10 zero. The oracle supplies successful allocations; behavior inside
the pool allocator is outside this trace.

`FUN_0065c490(pool, header)` also takes its arguments on the stack. A
null header does nothing. Otherwise it calls `FUN_0040b480` first on the
header's +0 flag pointer, then on the header, with the supplied pool for
both. It does not check the flag pointer for null before forwarding it
to the free helper.

`tools/emu/quest_buffer.py` runs both helpers, the clear, and the header
initialization from stock 1.14d (game.exe SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`).
Only pool allocation/free are hooked. Its 29 cases check allocation
sizes and pool forwarding, initialization from three nonzero storage
patterns, guard bytes, independent simultaneous buffers, release order,
and null header/payload paths. Every call is bounded and must return.
Run `uv run python quest_buffer.py` from the oracle's directory.

d2d's `rules::QuestBits` (`components/rules/quests/quests.hpp`) owns 96 bytes by
value; the save's three blocks (`components/d2s/d2s.hpp`) are initialized
with `{}`. It has no separately allocated bit-buffer header or pool
release calls. These helpers are verified stock behavior, rather than
equivalent d2d allocation functions.

### Akara's Den-of-Evil gossip (not a journal quest)

A pseudo-quest slot (namespace `A1Q7`) gives Akara (NPC 0x10a) extra
chatter while the Den of Evil is still open. `Q07_ActiveFilter`
(`FUN_00596bc0`) is true only when: the target is Akara; the Den of
Evil quest is past intro; the game-wide "just completed in this game"
flag (`QUEST_GetQuestRecordState(QUEST_DenOfEvil, 0xd)`) is clear; and
for this player the Den of Evil is none of Completed, JustCompleted or
RewardAwaits — i.e. while the player still has the Den open. All reads,
no `QuestRecord` writes. Not ported — d2d has no equivalent Akara
gossip line; `rules::DenQuest` itself is unaffected.

## The quest record

`FUN_00590720` sets up the record. Each quest has one record per game.

- **Fields:**
  - +0xc: state, set by `FUN_00544350` (ECX the record, EDX the state, the
    source file and line pushed; `ret 8`): it keeps EDX's low byte, read back
    unsigned (`jc` at `0x590041`, `movzx` at `0x59004f`). Its "changing state to %d" chat
    (`FUN_0054a930`) needs `0x8846dc`, which nothing writes. Not every write
    goes through it (150 call sites): some moves store the byte directly
    (`0x5b763b` Lam Esen into Lower Kurast, `FUN_005bc3c0`'s Durance
    0 → 1, `FUN_00589d80`'s Plateau 1 and temple 6, `FUN_0059a3f0`'s 3, the Cairn
    Stone's 5 in `FUN_00593710`). d2d's `rules::quest::state_to` stands for the
    call, at the sites that make it; tools/emu/quest_state.py.
  - +0xb: the quest log's state.
  - +0xe0: the quest number (1); +0xe4: the respec quest (0x29).
  - +0xdc: the message table (`0x7366b0`); +0x18: 0x8c bytes of the quest's own data.
- **Callbacks:**

  | field | function | when |
  |---|---|---|
  | +0xa0 | `FUN_0058ff90` | which messages an NPC has |
  | +0xa8 | `LAB_0058fc40` | a talk closes |
  | +0xac | `FUN_00590470` | entering a level |
  | +0xc0 | `FUN_00590260` | a monster dies |
  | +0xc8 | `LAB_005901f0` | a player leaves |
  | +0xcc | `FUN_0058fdd0` | a message was heard (C→S 0x31) |
  | +0xd4 | `LAB_00590690` | a player joins |
  | +0xec | `FUN_005905b0` | the NPC has a quest ("!") |

## Leaves: +0xc8 (`FUN_00543bd0`)

A player leaving runs `FUN_00543bd0` (from `FUN_00539da0`, the client's
removal, at 0x53a088): each quest item they carry goes to its record's
+0xc4, then `FUN_005438e0(1, 0)` with event 10 (0x543c9b: 0xa0 + 10 * 4)
calls every record's +0xc8.
With its first argument 1 the record's +0xa (open) isn't tested; with the
second 0 neither is its act. ECX is the record, EDX an event whose +0xc
is the leaving unit (its id at +0xc, -1 for none). Most hooks drop that
id from a list (`FUN_00545240`). "If done" is `FUN_00545530`: the record's
+0x1c list, only when the player's word (record +0xe0) has bits 1 and 0
both set (`FUN_0065c310` answers 0 or 1) and the list isn't empty.

Each init in the table at `0x731510` stores its hook as an immediate
(`mov [reg+0xc8], imm`, found by searching every such store). In init-table
order:

| record | init | hook | does |
|---|---|---|---|
| 1 Den of Evil | `FUN_00590720` | `LAB_005901f0` | +0x1c, data +0 |
| 2 Burial Grounds | `FUN_00591210` | `LAB_00590c10` | +0x1c |
| 3 Tools of the Trade | `FUN_00591f70` | `LAB_00591a60` | data +0x14 |
| 4 Search for Cain | `FUN_005971b0` | `LAB_00592cf0` | if done; data +0xb4, +0x138 |
| 5 Forgotten Tower | `FUN_00595920` | `LAB_00594bb0` | data +0x8c; data +0x34 (count +0x64) and data +0 (count +0x30), the same swap-in code inline |
| 6 Andariel | `FUN_005965a0` (her death, 0x5967d1) | `LAB_005961c0` | if done; data +0, +0x84, +0x108 |
| 7 Act 2 opening | `FUN_00598810` | `LAB_005987b0` | data +0 |
| 8 Radament | `FUN_00599340` | `LAB_00598980` | if done |
| 9 Horadric Staff | `FUN_0059eb00` | `LAB_00599a10` | if done |
| 0xa Tainted Sun | `FUN_0059eea0` | `LAB_00599fb0` | if done; data +0x14 |
| 0xb Arcane Sanctuary | `FUN_0059f2a0` | `LAB_0059ad40` | if done |
| 0xc Summoner | `FUN_0059c280` | `LAB_0059bf70` | if done |
| 0xd Seven Tombs | `FUN_0059d5b0` | `LAB_0059c6b0` | if done |
| 0xf Lam Esen | `FUN_005b7e90` | `LAB_005b7610` | if done (not data +0x1c) |
| 0x10 Khalim's Will | `FUN_005bda30` | `LAB_005b7fe0` | nothing (`ret`) |
| 0x12 Golden Bird | `FUN_005baa70` | `LAB_005ba990` | if done |
| 0x13 Blackened Temple | `FUN_005bbeb0` | `LAB_005bb400` | if done |
| 0x14 Guardian | `FUN_005bcdc0` (again at Mephisto's death, `FUN_005bc8b0`) | `LAB_005bc710` | if done |
| 0x16 Izual | `FUN_005b42b0` | `LAB_005b3e30` | +0x1c |
| 0x18 Hellforge | `FUN_005b6610` | `LAB_005b6050` | +0x1c |
| 0x1f Siege | `FUN_005876e0` | `LAB_005870d0` | +0x1c |
| 0x20 Rescue | `FUN_00588510` | `LAB_00587f20` | +0x1c, data +0 |
| 0x21 Prison of Ice | `FUN_0058a410` | `LAB_00589d20` | +0x1c, data +0; data +0xd8 (potions out) minus 1 when they carry `ice ` (`FUN_00558110`) |
| 0x22 Betrayal | `FUN_0058bb20` | `LAB_0058b460` | +0x1c, data +0 |
| 0x23 Rite of Passage | `FUN_0058ce30` | `LAB_0058c750` | +0x1c |
| 0x24 Eve of Destruction | `FUN_0058e500` | `LAB_0058dcf0` | +0x1c, data +0 |

The other inits (the openings but Act 2's, Blade `FUN_005b9850`, Terror's
End `FUN_005b54c0`, rows 7, 15, 16, 24, 29, 30) write no +0xc8. Andariel's
record has no hook until she dies. d2d: `World::quests_left` (setup.cpp's
`World::leave` calls it), `rules::quest::left_rewarded`; the lists d2d
doesn't keep (Tools' and Tainted Sun's data +0x14, Tower's data +0x8c, Act
5's but the potions) are its ponytail. `tools/emu/quest_leave.py` runs
each hook on game.exe, one list filled at a time, for every pair of bits 0
and 1, with and without the potion; `tests/game/test_quest_leave.cpp` plays
each row whose list d2d keeps through `World::leave`.

## Joins: +0xd4 and +0xd8 (`FUN_00546270`)

`FUN_00546270(game, player, fresh)` runs as a player comes into the game:
from `FUN_00534520` (join act with an uploaded save, net-join.md step 5;
`fresh` 0, push at 0x53458b) and from `FUN_00532590` / `FUN_00569f80`
(a character made new; `fresh` 1, 0x53266d / 0x56a06c); `FUN_005344b0`'s
call (0x5344e9, 0) is an unreachable block. The game's quest list
(game +0x10f4) keeps a started flag at +8:

- **The first player** (+8 clear, then set): unless `fresh`, every quest
  the player has done or closed (bit 0 or 15; init-table rows with flag 0)
  is shut for the game (`FUN_00544410`, the game's bit 15), then every
  record's **+0xd4** runs (0x546382: ECX the record, EDX an event
  {game, 13, .., player}). A new character runs no +0xd4 at all.
- **Every later player** (+8 set): only each record's **+0xd8** runs
  (0x546270's first loop, EDX {game, .., player} with the player at +4 /
  +0xc), then the quest states go to them (`FUN_0053d670`, `FUN_00544520`).
  No +0xd4, no closing.

Both paths end at `LAB_0054652c`: S->C 0x5e (each record's +9), then
`FUN_0053d670` (0x28 type 6, the player's 96 bytes of quest words) and
`FUN_00544520` (0x29, the game's). None of them is a log (0x5d): that goes
only through `FUN_00544300` with flag 1 (`FUN_005537d0` over the players,
the record's per-player callback, `FUN_00544190`). Of the +0xd4s two send:
a2q3's `FUN_0059a5d0`, with quest 11 bit 2 and neither bit 0 nor 1, calls
`FUN_0059a570`, whose `FUN_0059a350` sends log 1 (0x59a364) before the
join writes the record's own log (2 with bit 3 or 4); a5q4's `FUN_0058b990`,
its record open (+9) and quest 38 bit 1 clear, sends log 2 with bit 3
(0x58ba3a), else log 1 with bit 2 (0x58ba86). The rest only write +0xb
(the Den's `LAB_00590690` at 0x5906dd) or nothing, so the client's log
starts at 0 for them. Of the +0xd8s a3q1's (0x5b7c05) and a3q4's
(0x5baa5a) send, to every player. Read in the disassembly
(`uv run --project tools/emu python tools/emu/disasm.py 59a350`, `58b990`,
and each +0xd4 / +0xd8 in the table below); no oracle run. d2d:
`rules::join_log_sends`, the View's `sent_log` at a game's first View
(tests/game/test_quest_log_as_sent.cpp).

**Opening the quest log brings all of it up to date.** `FUN_004a3fe0` ends by sending C->S 0x40 (0x4a4052,
0x4a40a4: `FUN_00478590`), and the host's `FUN_00546040` answers S->C 0x52: one byte for each quest word, the
record's +0xe8 callback or `FUN_00543f90`, with no act test; a record whose own log (+0xb) is 0 is skipped and
reads 0. a2q2's starts at 0xd (0x59ebd4) and a3q2's at 1 (`FUN_005bda30`), so those two are always worked out. The
client takes it whole (`FUN_004a40d0`): the Quest Log button's press ends, log open or shut (0x7bf2b0), and the open log picks its quest again
(`FUN_004a3220(act, 1)`). So a log that moved with no 0x5d, or while the player was in another act, is stale only
till the log is next opened. In `FUN_00543f90` the case that keeps log 4 is record 10's (0x544012), a2q3, quest 11;
the state a record is over from (+0xd) is 4 for a4q1 .. a4q3. d2d: `cmd::UpdateQuests`, `ev::QuestLogs`,
`World::current_quest_logs`; `tools/emu/quest_log_refresh.py` runs both ends on game.exe's own records
(tests/game/test_quest_log_refresh.cpp).

So a +0xd4 reads the game's first player's flags and items into the
record; a +0xd8 only adds a later player's part. The init table
(0x731510, 24-byte rows) gives each record's init; the init stores the
callbacks:

| record | word | quest | init | +0xd4 | +0xd8 |
|---|---|---|---|---|---|
| 1 | 1 | a1q1 Den | `FUN_00590720` | `LAB_00590690` | — |
| 2 | 2 | a1q2 Burial | `FUN_00591210` | `LAB_00591180` | — |
| 3 | 3 | a1q3 Tools | `FUN_00591f70` | `FUN_00591ed0` | `LAB_005919d0` |
| 4 | 4 | a1q4 Cain | `FUN_005971b0` | `FUN_00597030` | `FUN_00592b90` |
| 5 | 5 | a1q5 Tower | `FUN_00595920` | `LAB_00595860` | — |
| 6 | 6 | a1q6 Andariel | `FUN_00596990` | `0x596900` | — |
| 7 | 8 | a2q0 | `FUN_00598810` | `LAB_005987d0` | — |
| 8 | 9 | a2q1 Radament | `FUN_00599340` | `FUN_00599230` | — |
| 9 | 10 | a2q2 Horadric Staff | `FUN_0059eb00` | `FUN_0059e850` | `FUN_0059e970` |
| 10 | 11 | a2q3 Tainted Sun | `FUN_0059eea0` | `FUN_0059a5d0` | — |
| 11 | 12 | a2q4 Arcane | `FUN_0059f2a0` | `FUN_0059b530` | — |
| 12 | 13 | a2q5 Summoner | `FUN_0059c280` | `LAB_0059c220` | — |
| 13 | 14 | a2q6 Tombs | `FUN_0059d5b0` | `LAB_0059d4f0` | `LAB_0059d4d0` |
| 14 | 16 | a3q0 | `FUN_005b7010` | `LAB_005b6fd0` | — |
| 15 | 17 | a3q1 Lam Esen | `FUN_005b7e90` | `FUN_005b7c10` | `LAB_005b7bc0` |
| 16 | 18 | a3q2 Khalim | `FUN_005bda30` | `LAB_005b8470` | — |
| 17 | 19 | a3q3 Blade | `FUN_005b9850` | `FUN_005b9700` | `LAB_005b9680` |
| 18 | 20 | a3q4 Golden Bird | `FUN_005baa70` | `FUN_005ba870` | `LAB_005ba9e0` |
| 19 | 21 | a3q5 Blackened Temple | `FUN_005bbeb0` | `FUN_005bb480` | — |
| 20 | 22 | a3q6 Guardian | `FUN_005bcdc0` | `LAB_005bcc80` | — |
| 28 | 32 | a3q7 Dark Wanderer | `FUN_005bd300` | `LAB_005bd2c0` | — |
| 22 | 25 | a4q1 Izual | `FUN_005b42b0` | `LAB_005b4220` | — |
| 23 | 26 | a4q2 Terror's End | `FUN_005b54c0` | `FUN_005b5080` | `LAB_005b5030` |
| 24 | 27 | a4q3 Hellforge | `FUN_005b6610` | `FUN_005b64e0` | `LAB_005b64c0` |
| 31 | 35 | a5q1 Siege | `FUN_005876e0` | `FUN_005875f0` | — |
| 32 | 36 | a5q2 Rescue | `FUN_00588510` | `LAB_00588470` | `LAB_00588450` |
| 33 | 37 | a5q3 Prison of Ice | `FUN_0058a410` | `FUN_0058a110` | `LAB_0058a1e0` |
| 34 | 38 | a5q4 Betrayal | `FUN_0058bb20` | `FUN_0058b990` | — |
| 35 | 39 | a5q5 Rite | `FUN_0058ce30` | `LAB_0058cda0` | — |
| 36 | 40 | a5q6 Eve | `FUN_0058e500` | `FUN_0058e430` | `LAB_0058e3f0` |

Records 0 (`FUN_0058fb80`), 7 / 25 (`FUN_00596c40`), 15 / 16
(`FUN_0059e330` / `FUN_0059e530`), 21 (`FUN_005b3780`) and 29
(`FUN_005b6a70`) set neither. The +0xd8s, each for the joining player:

- a1q3 `LAB_005919d0`: carrying `hdm `, +9 and state not 5: carriers
  (data +0x9c) + 1; the first, with data +1 and data +0x98 2: log 2.
- a1q4 `FUN_00592b90`: `bkd ` and `bks ` carried each add 1 to data +0x7c.
- a2q2 `FUN_0059e970`: `msf ` / `vip ` / `box ` / `hst ` carried add to
  data +0x18 / +0x24 / +0x20 / +0x1c; with data +0x2b and the staff, or
  all three parts: record 13 (`FUN_00543640` EDX 0xd at 0x59e9f7), +9
  and its data +0xe not 1 → its data +0x10 = 0.
- a2q6 `LAB_0059d4d0`: word 0xa bit 9 cleared.
- a3q1 `LAB_005b7bc0`: `bbb ` carried: data +8 + 1; the first, +9 and
  data +5 → data +5 = 0, log 2 sent (`FUN_00544300`).
- a3q3 `LAB_005b9680`: `g33 ` carried: data +0x1c + 1; the first with
  data +0x20 → data +0x20 = 0.
- a3q4 `LAB_005ba9e0`: `j34 ` and `g34 ` carried add to data +0x10; at 1,
  +9 and data +0x15 → data +0x15 = 0, log 1 (3 with the bird) sent.
- a4q2 `LAB_005b5030`: LoD (game +0x70), word 0x1a bit 9 and word 0x1c
  bit 0 clear → bit 9 cleared (also the first part of its +0xd4).
- a4q3 `LAB_005b64c0`: `hfh ` carried: data +0x10 + 1.
- a5q2 `LAB_00588450`: word 0x24 bit 4 cleared.
- a5q3 `LAB_0058a1e0`: `ice ` carried: data +0xd8 + 1. With the quest
  shut or past state 4, and record 0x22 (a5q4) on (+9): word 0x25 bits
  1, 6 and 0 all clear → word 0x26 bit 14.
- a5q6 `LAB_0058e3f0`: word 0x28 bit 0 → bit 10.

Two +0xd4s not ported before: a3q7 `LAB_005bd2c0` (word 0x20 bit 0: the
game's bit 13 for quest 0x20, `FUN_00544720` 0x5bd2ee, and data +1 = 0,
so InitFn 43 `FUN_005bd1f0` makes no Dark Wanderer this game); a4q2
`FUN_005b5080` (the bit 9 clear above, then bit 4 → state 3 log 2, bit 3
→ state 3 log 1, bit 2 → state 2 log 1; d2d's `TerrorQuest::join` has
the states, not the clear).

States: 1 not given, 2 given, 3 in the Den, 4 cleared, 5 rewarded.

- **Join** (`LAB_00590690`): skipped if bit 0 or bit 15 is set.
  - bit 4 → state 3, log 2
  - bit 3 → state 3, log 1
  - bit 2 → state 2, log 1
- **Akara's A1Q1InitAkara (string 64) heard:** state 2, data +0x86 set. `LAB_0058fc90`
  then sets each player's flag for the state:
  - state 2 → bit 2
  - state 3 → bit 3 if the log state is 1, else bit 4
- **A talk closes** (+0xa8, `LAB_0058fc40`): Akara's, with data +0x86: log 1 sent
  (flag 1), data +0x86 and +0xa8 cleared (the hook fires once). +0xa8 is also
  cleared by the Den's entry and the out-of-town step when they send, the clear,
  the first "monsters remaining" branch and the reward with bit 13.
- **Out of town** (`FUN_00590470`, from level 1 to any level but 8): at state
  2, for a player neither done nor due: state 3, every player's flags marked
  (by the log as it stands: bit 4 if the talk hasn't closed), then log 1 sent
  unless it is 1.
- **Entering level 8:** state 1 or 2 becomes 3. The log goes to 2 and the
  flags are marked as above.
- **A monster dies** (`FUN_00590260`):
  - Remaining = the Den level's +0x2cc − +0x2d0. Those counters move with
    monster modes (`FUN_00547d90`..`FUN_00547ed0`); `FUN_00547d90` is oracled by
    tools/emu/spawn_count_or_unit_mark.py and `FUN_00547ed0` by
    tools/emu/spawn_count_dec_by_slot.py (spawn-count-or-unit-mark.md).
  - Only once every room of the Den has populated: the level's record
    (`FUN_00547bb0(.., 8)`) +4, the rooms populated so far (objects.md:
    bumped per eligible room), at least `FUN_0061abf0` → `FUN_00642be0`
    (the level's populatable rooms). Before that a death does nothing
    (no clear, no count in the log), however few are left. Checked on
    every death (event 8), not when the count drops; with all rooms up
    and under 6 left, the log's count is resent (state flag 0x20,
    `FUN_00544300(0, FUN_0058fbe0, 1)`), and again at +0xb 4 with 6 or
    more (a monster back up).
  - 0 remaining → state 4 and the game flag, then four passes in call
    order (0x590387..0x5903bd; the last three walk the game's players,
    `FUN_005537d0`: the 128 buckets at game +0x1120, passing over a unit
    `FUN_00639df0(unit, 7)` holds for, not traced):
    1. Participants (the list at +0x18: each Den monster's killer,
       0x5902c4, `FUN_00545200`) get bits 13 and 1 (`FUN_005455f0`).
    2. Each player with bit 13 in a party (`FUN_00554630` not 0xffff)
       passes it to the party (`LAB_00590190` → `FUN_00540510`): each
       member in Act 1 (its room's level's act 0) neither done nor due
       gets bits 13 and 1 (`LAB_00590120`).
    3. Each player neither done nor due gets bit 14 and the 0xd82
       message (`LAB_00590080`).
    4. Each player with bit 13 plays unit event 0x23 (`LAB_005900e0`,
       `FUN_00553380`).

    So a player who killed none of the Den's monsters gets the clear
    only through a party; out of one, it is bit 14. d2d's World is one
    party (local co-op, and a d2d host's joiners), as `World::kill_credit`.
  - After 8 ticks
    (`FUN_00543f10`, `LAB_00590230`) the log goes to 5, "Return to Akara".
  - Under 6 remaining → log 4, "Monsters remaining: N".
- **A1Q1SuccessfulAkara (76) heard while bit 1 is set:** state 5. Bit 0
  is set, bit 1 cleared, quest 41 opened and bits 2..11 cleared.
  `FUN_006272b0(player, 5, 1)` gives +1 new skill point.

## The quest clock

A quest's timers count quest ticks, not frames:

- `FUN_00543f10(record, fn, ticks)` (`QUESTS.CPP` line 0x41a) queues a
  timer {fn, record, due, ticks} on the list at game +0x10f4, +0x10, due
  at the list's count (+0x14) + `ticks`. Called inside a timer's own run
  (+4 set), it's fatal (line 0x417).
- `FUN_00543e10(game)` counts +0x14 on by one (a wrap to -1 turns every
  due round), then runs each timer whose due is below the count (unsigned):
  `fn` returning 1 frees it; anything else makes it due again at the
  count + `ticks`. So a timer of n ticks runs on the (n + 1)th step, and
  one that goes on, every n + 1 steps (Andariel's 1-tick 0x596500: every
  2).
- Its only caller is the game's frame, `FUN_0052d870`: game +0xa8 counted
  on, and `FUN_00543e10` only when +0xa8 % 0x14 is 0: **a step every 20
  frames** (0.8 s).

d2d: `rules::QuestClock` (`World::quest_clock`, stepped in the day's frame
loop) and `quest_timer_steps(ticks)`. On it (`World::act1_quest_step`,
`act2_quest_step`):

| Timer | Set at | Ticks |
|---|---|---|
| Anya's thaw (`PrisonQuest::thaw_quest_step`; runs twice, every 2 steps: fana's mode 2, then Anya) | 0x58ad52 | 1 |
| Nihlathak's log (`World::betrayal_log_in`, `act5_quest_step`) | 0x58b84a | 8 |
| The Ancients' statues' return (`World::statues_back_in`; again 2 on while a statue isn't found) | 0x58c9da | 2 |
| The Den's "Return to Akara" (`World::den_log_in`) | 0x5903d9 | 8 |
| The Cairn Stones' portal at their room's InitFn 6 (`World::stones_portal_in`, `act1_quest_step`) | 0x59366e | 1 |
| Izual's ghost (`World::izual_ghost_in`, `act4_quest_step`) | 0x5b4126 | 3 |
| Diablo's release (`TerrorQuest::release_step`; again every 2 steps, Diablo on the 10th run; also 0x5b55ef, 0x5b56f7) | 0x5b5338 | 1 |
| The Gidbinn's guardians (`World::gidbinn_in`, `act3_quest_step`; one look, #394) | 0x5b9c22 | 7 |
| Mephisto's log 4 (`GuardianQuest::log_in`) | 0x5bc9d6 | 12 |
| The Dark Wanderer's afterglow (`World::afterglow_in`) | 0x5bd4ce | 2 |
| The Act 1 and 2 timers in `rules/quests.hpp` | (each quest's) | (each quest's) |

Diablo's afterglow (75 s, 90 s, 95 s, the same `FUN_005b4be0` once he's
dead) is wall-clock time (`GetTickCount`), not the quest clock.

## Messages

`FUN_0058ff90` picks a block of messages:
- block 3 while the reward is due;
- nothing once done, or when the state is past 3 without bit 13;
- otherwise `0x736cd0[state]` = −1, 0, 1, 2, 3, 4.

Blocks are 0xc4 bytes: up to 16 `{u32 npc hcIdx, u32 string, u32 kind}`
entries, then a u32 count. `FUN_00543790` sends the NPC's entries to the
client (kind 1 becomes 0).

| block | messages |
|---|---|
| 0 | Akara 64 (kind 0) |
| 1 | Akara 65, Warriv 70, Gheed 69, Kashya 66, Charsi 67 |
| 2 | Kashya 72, Warriv 75, Charsi 73, Akara 71, Gheed 74 |
| 3 | Kashya 77, Warriv 80, Charsi 78, Akara 76 (kind 0), Gheed 79 |
| 4 | Warriv 80, Charsi 78, Gheed 79 (late joiners) |

The unmarked entries are kind 2.

**Client side:**
- On clicking the NPC, the first kind-0 message plays at once (`FUN_00661400`, then `FUN_004a10e0`).
- Kind-2 messages become Talk submenu entries (`FUN_00661390` / `FUN_006613c0`).
- Each entry is labelled with its quest's name from the `{u16 message, u16 name}` table at `0x722678` (0x20f rows, `FUN_0049f910`): messages 64..80 → 3714 "Den of Evil", the rest per act (`rules::quest_name`); a message not found gets 0xe8c (164 is found: bugs.md 46).

## Player voice events

Unit event e (`unit+0x6e`, `FUN_00553380`) plays a line from the class's
speech block. From its callers, 0x21..0x25 are Act 1's `complete_*` lines:
- 0x21 Andariel
- 0x22 the Burial Grounds (a1q2, `LAB_00590e30`)
- 0x23 the Den
- 0x24 the Tools of the Trade
- 0x25 the Tower

This is the order of `<class>_act1_complete_*` in Sounds.txt.

## Small helpers run against game.exe (`tools/emu/quests_small.py`)

31 small functions run for real in the emulator on random quest records,
data blocks and units, against a hand-written model (768 cases, 13
`--mutation-check` defects caught; callees hooked and logged). The quest
lookup is `FUN_00543640(game, quest)` (ECX game, EDX the internal quest
number, 0 when none), data block at record +0x18.

**The eleven "quest update" notifiers** (fastcall game, unit, arg; `ret 4`;
always return 0) are one function with two constants. Each reads the player's
bits `*(FUN_006221a0(unit) + 0x10 + 4 * game[+0x6d])` and tests, in order,
state 0 (Completed), 0xf (FinishedInPreviousGame), 0xd (JustCompleted), 0xe
(CannotComplete) with `FUN_0065c310`. It is **quiet** when (0 or 0xf) holds
and neither 0xd nor 0xe does; every other case calls
`FUN_00544190(game, unit, message)`. (The Ghidra comments on these say the
opposite, "sends only when completed"; the binary sends in every state but
that one.)

| function | quest word | message |
|---|---|---|
| `FUN_005879d0` | 0x24 | 0x20 |
| `FUN_00588eb0` | 0x25 | 0x21 |
| `FUN_0058aea0` | 0x26 | 0x22 |
| `FUN_0058be20` | 0x27 | 0x23 |
| `FUN_0058d770` | 0x28 | 0x24 |
| `FUN_005988b0` | 9 | 8 |
| `FUN_00599510` / `FUN_00599570` | 0xa | 9 |
| `FUN_00599f50` | 0xb | 0xa |
| `FUN_0059ad50` | 0xc | 0xb |
| `FUN_0059bcb0` | 0xd | 0xc |
| `FUN_0059c650` | 0xe | 0xd |
| `FUN_005b7340` | 0x11 | 0xf |
| 0x5bc210 (no Ghidra function; a3q6's log timer 0x5bc720 passes it) | 0x16 | 0x14 |

`FUN_00599510` is the same test for quest 0xa as a function (eax unit, game
on the stack, `ret 4`; 1 = send). `FUN_00599570` has register arguments,
**ESI unit and EDI game** (Ghidra types it `stdcall(pUnit, pGame)`): it
sends message 9 when `FUN_00599510` says so and returns 0.

**Other helpers (model equals binary):**

| function | what it does |
|---|---|
| `FUN_00588c50` | Rescue on Mount Arreat prisoners left: 5 per group byte (+0x86..0x88) still 0, plus data +0xa4 - +0xac - +0xa8, clamped at 0 |
| `FUN_00588ca0` | the prisoner timer: matches the unit id (-1 for a null unit) to data +0xec/0xf0/0xf4; mode 1 sets update flag 2, mode 2 counts walk ticks (+0xfc + 4i, only while byte +0x108 + i is 1), arrival byte (+0x10b + i) when the count is above 5, flag 3 once arrived, mode 3 flag 4; then re-arms event 7 at frame (+0xa8) + 0x19 |
| `FUN_0058c6d0` | Rite of Passage party completion: quest 0x27 not done, player level (`FUN_006253b0(unit, 0xc, 0)`, signed) >= (difficulty + 1) * 20, in act 5 (`FUN_006427f0` low byte 4): set bits 0 and 0xd and call `FUN_0058c5c0` (ESI the unit, the game on the stack) |
| `FUN_0058d640` | summit door init (record 0x23): data +0x58 = 1, +0x5c the object id (-1 none), set update flag from +0x60, forced to mode 2 (flag 1) while the ancients flag (+0) is 0 |
| `FUN_00590810` | record introduced (+9) and state (+0xc) >= 4 |
| `FUN_005913c0` | A1Q3 talk closed (listed at `0x5913c8`, the entry is eight bytes earlier): Charsi (class 0x9a) only; data +2 iterates the players with `0x591340`, logs 1; else +3 logs 0xd |
| `FUN_00599f10` | A2Q2 box count / info: always `*count = 0`, `*present = 1` (the data word +0x20 is read and overwritten) |
| `FUN_0059ac40` | on act 1 with data +3 == 1 (record 0xa): tainted sun begin on `game[+0xc0]`, +3 = 0, +2 = 1 |
| `FUN_0059ac80` | byte +4 of record 0xa's data (0 with no record) |
| `FUN_0059baf0` | record 0xb: level 0x4a with word +0x44 == 0 sets it 1 and +0x42 2; level 0x36 the mirror image |
| `FUN_0059dfb0` | the **complement** for quest record 0xd: 0 only while introduced and state < 4, else 1 (the Ghidra name "IsSevenTombsLessThanState4" says the reverse) |
| `FUN_005b43d0` | Izual proximity: unit within distance < 5 (signed) sets data byte +0x18 |
| `FUN_005b4440` | iterate every player or monster with `0x5b3d30` |
| `FUN_005b6bc0` / `FUN_005b6c10` | Diablo seal glows 2 and 3 (record 0x17): a null or dead (mode 0) victim has its coordinates stored at data +0x2c (x - 0x27, y + 0x21) / +0x34 (x + 0x20, y + 0x10) and `FUN_005b6ad0` is called with EBX the arg, ESI the coords, EDI 3 / 5 |
| `FUN_005b6e20` / `FUN_005b6e30` / `FUN_005b6930` | quest 39's status filter (clears the status byte, false), active filter (true for class 0xf5 until the player has spoken to it) and an empty stub |

d2d has no port of these; the only one it cites is `FUN_005913c0`
(`components/rules/quests/quests.hpp`, the Den talk close).

## Frontier accessors (stock executable)

`FUN_0058a0a0` takes game in ECX and player in EDX. For the player's three
quest buffers at player data +0x10, +0x14 and +0x18, it tests quest 0x25 bit
7; each nonzero result adds 10. If the total is nonzero it calls
`FUN_00589ff0(game, player, total)`; otherwise it makes no such call.
`tools/emu/quest_rescue_resistance.py` checks all eight combinations against
stock with player-data, bit-test and reward routines hooked; it does not
exercise the reward's effects.

Two further quest 0x21 helpers are checked by
`tools/emu/quest_barbarian_helpers.py` (48 cases; lookup, coordinate getter
and notifier hooked). `FUN_0058a8d0` takes game in ECX, unit in EDX and an
output pointer on the stack (`ret 4`). A missing record or zero data dword
+0x84 returns 0 without an output write. Otherwise it returns 1: if byte
+0xb1 is zero it calls `FUN_00620870(unit, output)`, else it copies data
dwords +0xc4 and +0xc8 to the output. `FUN_0058aa10` looks up the record and,
when byte +9 is nonzero and byte +0xb is below 2, clears byte +0x14 and calls
`FUN_00544300` with the record in ECX, 2 in EDX and stack arguments 0,
callback `FUN_00588eb0` and 1.

`FUN_0058a820` looks up quest 0x21, returns 0 when absent, and returns 1
when data byte +0xb1 is already nonzero. Otherwise a nonzero data dword
+0x84 enables an attempt at the stored coordinates +0xc4/+0xc8. It obtains
the player's room and looks for a room at those coordinates; failure adds 3
to both dwords with 32-bit wrap and returns 0. With a room, it calls
`FUN_00555230` with ECX 2, EDX 0xbd and stack arguments x, y, game, room,
1, 1, 0. A successful spawn sets byte +0xb1 to 1, copies the spawned unit's
dword +0xc to data +0xc0, and returns 1; a failed spawn returns 0.
`tools/emu/quest_spawn_rescue.py` checks 24 cases against stock with the
lookup, room and spawn operations hooked; those callees' internals are not
part of the claim.

`FUN_005447a0` takes two handler arguments and a class ID on the stack
(`ret 0xc`). It checks the ID is nonnegative and below the signed dword at
the Objects table +0xa80, then dispatches class 0xc9 to `FUN_0059b6c0` or
0x14b to `FUN_0059b6d0` with the first two arguments. Other classes do
nothing. `tools/emu/quest_object_dispatch.py` checks 48 combinations against
stock with both handlers hooked, including signed bounds and the two IDs.

`FUN_00545cd0` takes game and player in ECX/EDX, then a room and a flag on
the stack (`ret 8`). It resolves the room's level and the level record's byte
+0x30; a missing level or zero byte ends the call. It passes that byte to
`FUN_005436b0(game, player, byte)`. With the flag zero it proceeds only when
the result is exactly 1; with a nonzero flag it proceeds only when the result
is zero. If global `0x8846dc` is also nonzero, it calls `FUN_0054a930` with
game in ECX, `0x6e0c10` in EDX and 4 on the stack.
`tools/emu/quest_level_warning.py` checks 72 combinations against stock with
the lookup, predicate and warning callees hooked.

`FUN_005bcfd0` looks up quest 0x14 and, when present, sets its data dwords
+0xc and +0x10 to 2. For each nonzero flag byte +1 / +2, it looks up an
object with `FUN_00552f60(game, 2, id)` using the respective data dword +4 /
+8; if found it calls `FUN_00624690(object, 1 / 2)`. The two lookups are
independent. `tools/emu/quest_two_objects.py` checks 24 stock cases with the
lookup and setter boundaries hooked.

`FUN_005ba2f0` obtains a party ID from `FUN_00554630` for the player in ECX.
When the returned low word is not 0xffff, it calls `FUN_00540510` with the
game from the stack in ECX, the zero-extended ID in EDX, callback
`FUN_005ba290` and argument 0. It returns 0 and pops one stack argument.
`tools/emu/quest_party_callback.py` checks 24 cases, including differing
high words; both party routines are hooked and the callback is not run.

`FUN_005b4ff0` takes game and player on the stack (`ret 8`). It asks
`FUN_00660e00` for level 0x6d's waypoint index; if found, it obtains the
player-data pointer and calls `FUN_00660ec0` with the buffer at player data
+0x1c + 4 × the unsigned difficulty byte game +0x6d, and that index. A
failed lookup makes no player-data or setter call.
`tools/emu/quest_waypoint_activate.py` checks 24 cases with the three
callees hooked, including difficulty 255 and nonzero lookup results.

`FUN_0059c810` takes a quest buffer in ESI and game and player on the stack
(`ret 8`). It calls `FUN_0065c360` to set quest 0xe bits 0xd and 3, obtains
the player client with `FUN_005531c0` and calls `FUN_00538680` with the
client in ECX, 2 in EDX and game difficulty byte +0x6d on the stack.
`tools/emu/quest_tomb_transition.py` checks 24 cases with the bit setter,
client lookup and progress setter hooked.

`FUN_005b30e0` builds a stack-local record and calls `FUN_005b2a00` with its
address in ECX. The record's nine dwords are, in order, the incoming ECX,
EDX, zero, stack arguments 3, 4, 5, 1, 2, 6; its final word is the low word
of stack argument 7. The wrapper pops seven stack arguments. The 24 cases in
`tools/emu/quest_izual_forward.py` check that layout against stock at the
hooked callback boundary; they do not run the callback.

`FUN_0058e120` obtains the client for the player in ECX, looks up quest
0x24 using the game in ESI, then sends a five-byte packet: byte 0 is 0x50,
bytes 1–2 are little-endian 0x24, and bytes 3–4 are the word at quest data
+0xa4. The function dereferences the returned quest record without a null
check. `tools/emu/quest_prisoner_packet.py` checks 24 stock cases with both
lookups and the sender hooked; it captures the local packet without sending.

`FUN_00591cd0` takes a quest record in EBX and player in EDI. It searches for
item code `0x206d6468` with `FUN_00554010`, then asks `FUN_00558110` about
the item and player; a nonzero result returns 1 immediately. Otherwise it
gets the player's party ID, returning 0 if its low word is 0xffff. With a
party, it clears quest data byte +0xa0, calls `FUN_00540510` on the game at
record +4 with callback `LAB_00591ca0` and argument 0, then returns whether
that byte is nonzero. `tools/emu/quest_horadric_party.py` checks 48 stock
cases; it hooks the search, check and party calls and simulates the callback
write, checking that the byte was cleared before iteration.

`FUN_0058bc80` looks up quest 0x22 and assumes the record exists. When data
byte +0x89 is nonzero and the unit's room resolves to act 4 (low byte), it
tries to create a portal at unit x +10, y +5 using `FUN_0056d130`: game in
ECX, 0 in EDX and stack room, x, y, 0x79, 0, 0x3c, 1. Types 2, 4 and 5
read x/y from the path at unit +0x2c offsets +0xc/+0x10; other types use
`FUN_006488c0` / `FUN_00648900`, or zero coordinates for a null path.
It clears data +0x89 only on successful portal creation.
`tools/emu/quest_arreat_portal.py` checks 192 synthetic cases against stock;
quest, room, level, coordinates and portal creation are hooked.

`FUN_005b9cd0` looks up quest 0x11 and clears data byte +6 when present. It
looks up object ID data +0x28 in the game (type 2); if found, it sets the
object mode to 1, reads its Objects table record from its class ID at +4,
and schedules event 1 at game frame +0xa8 plus 1 plus the record's unsigned
dword +0xdc shifted right 8, with 32-bit wrap. It then writes 2 to data +0x2c.
If the object is absent it does neither. `tools/emu/quest_object_timer.py`
checks 24 stock cases with lookups, setter and scheduler hooked.

`FUN_00543590` takes game in ECX and a linked-list head in EDX. It saves each
node's +4 next pointer before freeing that node through the pool at game
+0x1c; a null head does nothing. `tools/emu/quest_free_list.py` checks 24
acyclic synthetic lists against stock with the free boundary hooked.

`FUN_00543800` destroys the state at game +0x10f4 when present. It walks the
record list at state +0 (next +0xf4), freeing each non-null data pointer at
record +0x18 before the record. It then frees the list at state +0x10 (next
+0x10), calls `FUN_0065c490` on the game pool and the buffer at state +0xc,
and frees the state itself. All frees use the pool at game +0x1c. The state
pointer in the game is not cleared here. `tools/emu/quest_destroy.py` checks
24 acyclic synthetic cases, with allocator and buffer free hooked.

`FUN_005424f0` (named `quest_panel_build`) takes a quest record in EDX and the
game in ECX and builds the panel listing for one quest page. It reads the room
table global at [0x744304], walks the record's node chain (next +0xc), and for
each node reads the word flags at node +0x18 and +0x14 to choose a branch. The
low-byte bits select a panel builder (panel_b, panel_a, else panel_c); the
+0x100 bit routes to a room drop with a room link, and the +0x400 bit with a
negative low byte marks the entry done. Each visited node is freed through the
record pool when the +0x24 word bit is set. The internal-error trap reached on
malformed flags is left off the working path. `tools/emu/quest_panel_build.py`
checks 10 fixed cases plus randomized chains against stock with the panel
builders, room helpers and node free hooked.

`tools/emu/quest_frontier.py` checks these nine functions on synthetic records
against stock 1.14d (216 cases, nine deliberate model defects caught). The
quest lookup `FUN_00543640` is hooked: its arguments are checked, but its
implementation is outside this oracle. Data pointers are assumed valid when
the record exists. Functions take the game in ECX unless stated otherwise;
none pops stack arguments. This covers the stated branches, not all quest
state transitions.

| function | behavior |
|---|---|
| `FUN_0058a9f0` | Lookup quest 0x21; return 1 only when the record exists and its data dword +0x84 is zero. |
| `FUN_005901e0` | ECX is a quest record: return the dword at its data pointer +0x88, without null checks. |
| `FUN_0059b6e0` | Lookup quest 0xb; when data byte +0xf equals 1 and byte +0x10 is zero, set +0x10 to 1 and return 1; otherwise return 0. |
| `FUN_005b5210` | Lookup quest 0x17 and return data byte +0x13, or zero if absent. |
| `FUN_005b5810` | Return 0 when game dword +0x70 is nonzero. Otherwise lookup quest 0x17 and return 1 when absent or data byte +0x14 is nonzero. |
| `FUN_005b9ca0` | Lookup quest 0x11. When data byte +6 is nonzero, copy dwords +0x10 and +0x14 to the output at EDX and return 1; otherwise return 0 without writing it. |
| `FUN_005bad20` | Lookup quest 0x12 and return whether its first data byte is nonzero; return 0 if the record is absent. |
| `FUN_005bad40` | Lookup quest 0x12 and clear its first data byte if present. |
| `FUN_005bbf80` | Lookup quest 0x13: AL is 1 when absent or data byte +0xc is zero, otherwise 0. The upper EAX bytes are not a boolean return. |

## d2d

`DenQuest` runs all of the above for one player:
- The World counts the Den's live monsters each tick and calls `killed` when the number drops.
- The talk event carries the NPC's messages.
- The client plays a greeting and lists kind-2 messages under Talk.
- `cmd::QuestMessage` (0x31) is checked against what that NPC has.

ponytail: not built yet:
- parties and late joiners;

## The Den lights up

Clearing the Den of Evil lights it, in this game only (the client's quest
states for the game come in S→C 0x02, 37 bytes, `LAB_004b92b0` → 0x7c0ea4;
a new game's Den is dark again).
- **The event:** S→C 0x89 `{0x89, event}` (handler 0x4b9330 →
  `FUN_0046b630`) runs the client's quest event table 0x7129d8; event 0
  (`FUN_0046b0c0`) starts a count at 0x7129cc.
- **The flash** (`FUN_0046bd50`, as the Den's own light, `FUN_0046bdd0`):
  while the Den's quest is done in this game and the beams aren't up, its
  ambient is 80, or with the count running int(cos(count × 128 / 30) × 80)
  (the 512-step table), (255, 64, 48). The count steps a client frame
  (`FUN_0046beb0`); past 29 the beams come.
- **The beams** (`FUN_0046b0d0` → `FUN_0046af70`, and `FUN_0046be60` for
  a Den room brought up later): in each room, up to 25 tries at a random
  subtile of it whose collision lacks 5, three client missiles
  `denofevillight` (287: LightBeams, light radius 10, additive). Its client
  function 23 (`FUN_004d4b80`) tops its life back to 500 below 100: they
  stay. The Den's ambient goes back to its own (0).

`FUN_004d4b80` is verified against a model (2026-12-29):
`tools/emu/missile_left_top_up.py` hooks the getter, the setter and the
flight step, and diffs the log, EAX and the frame.

d2d: `ClientSession::den_tick` / `den_ambient` (the View's `den_cleared`, the
DenQuest state ≥ 4); the beams are client missiles drawn and lit like the
World's.

## The balloon over an NPC (npcalert)

`FUN_00544590` asks each of the NPC's act quests (+0xec; a1q1:
`FUN_005905b0`). When one says yes, the player is sent 0x80d and the NPC
shows Overlay.txt `npcalert`: NPCSpeechBalloon.dcc, 16 frames drawn about
100 px above the anchor, Xoffset −5, Yoffset −7, Trans 3.

d2d: `DenQuest::alert` → `UnitState::alert` (replicated) → `Unit::overlay`
(world.hpp, drawn additive).

The balloon's AnimRate 9 means 144/256 of a frame per game tick,
about 14.06 frames/s, not 9 frames/s. `FUN_004b3380` creates kind 3:
`FUN_00470c30` loops it without applying npcalert's LoopWaitTime 7000.
The client keeps an independent start clock for each NPC's alert, so a
new balloon begins at frame 0. Clocks reset with the level and on
`ClientSession::enter` (the same Town is reused for the next game);
joined alerts take their start from the host packet's arrival time,
including a repeated packet while already showing (`FUN_00470390`
first removes the unit's overlay of that row, `FUN_0046f0c0`). A kind-3
loop has no end in `FUN_00470c30`; the "!" goes when an NPC's talk
opens: `FUN_004b6dd0` (S->C 0x28 of a unit other than our own, type 6)
runs `FUN_004b2390` over the client's monster hash (`FUN_00464990` ->
`FUN_00463c90`, hash `0x7a6070`), and a unit whose MonStats `+0xd` bit 0
(npc) is set loses overlay row 0x48. d2d: `NpcAlertBoard`
(`npc_alert.hpp`), cleared by `NetGame::npc_talk_opened`; `test_npc_alert`.
Not ported: `FUN_004b6dd0`'s check that its unit exists client-side
(`FUN_00463990`) before the removal, and which of a frame's 0x28 and 0x8a
comes first (the board clears before it rings). The palace-guard harem
check remains open (`ClientSession::net_quests`). See states.md for the original-code
timing oracle and regression cases.

## Akara's Reset Stat/Skill Points (quest 41)

- **The menu:** `0x4b6da0` patches Akara's menu record (0x726c48) to talk,
  trade, 0x2ba0 "Reset Stat/Skill Points". The menu builder (`0x4b4830`)
  shows the reset line while quest 41 bit 0 is clear and either bit 1 is
  set or the game is in Hell (`FUN_0044dcd0() == 2`).
- **Confirming:** choosing the line opens a confirmation (`0x4b5ad0`) with
  the reset name as heading, "ok" (0xd49) and "cancel" (0xd48). "ok"
  (`0x4b4290`) sends 0x38 to Akara.
- **The server (0x94 in the 0x38 handler):**
  - in Hell, if the Den of Evil is done and quest 41 bits 1 and 0 are both
    clear, it sets bits 13 and 1 (`FUN_0058fd20`);
  - then, while bit 1 is set, it resets skills (`FUN_00570360`) and stats
    (`FUN_00570c80`), and `FUN_0058fd50` sets bit 0 and clears bit 1.
- **Skills:** each skill's base points go back into stat 5 and its level
  becomes 0.
- **Stats:** each stat goes back to the class's CharStats base, with the
  difference moved to or from stat 4. Energy (`FUN_00570a80`) and
  vitality (`FUN_00570b60`) also change max mana, life and stamina by the
  per-point quarters. Current values rise with them; then a current
  above its total max (`FUN_00625480`) is set to it (0x570b1b, 0x570c0b,
  0x570c5e). A stat already at its base changes nothing (0x570a85,
  0x570b69 return for 0), so a stamina potion's max + 0x100 (0x5bef4e)
  stays. A stat point spent (`FUN_0054bd10` -> `FUN_00570d60`) runs the
  same two with 1, so there it is cut. Oracle:
  `tools/emu/stat_point_pools.py` (tests/test_stat_point_pools.cpp).

d2d: `rules::respec`, `cmd::Respec` (0x38 kind 3), `open_respec_menu`.
Quest menus now open after the quest speech, as game.exe builds them
then.

## Warp gatekeeping (FUN_00545b80)

`FUN_00545b80(from_level, to_level)` (stdcall `ret 8` in `QUESTS.CPP`,
table at `0x545bd4` indexed by byte table `0x545be8` across `to_level` 73..132)
is called by `FUN_005550b0` (`SUnit.cpp`: warp / trapdoor connection) to
check whether transition into `to_level` is blocked by an unfinished quest
objective:

- **Level 73 (Duriel's Lair):** calls `FUN_0059db20` (Seven Tombs, record
  0xd). Returns 1 (blocked) if the quest is active (+9 != 0) and the
  orifice wall has not been opened (data +0xb == 0). Returns 0 when closed
  or opened.
- **Level 100 (Durance of Hate Level 1):** calls `FUN_005bbfa0` (Blackened
  Temple, record 0x13). Returns 1 (blocked) if the Compelling Orb is whole
  (data +0xc == 0), unless the actor's room is already in Durance Level 2
  (level 101, `FUN_0061a1b0` via `FUN_00620bb0`).
- **Level 118 (Ancient's Way) or 128 (Worldstone Keep Level 1):** if
  `from_level == 120` (Arreat Summit), calls `FUN_0058d090` (Rite of
  Passage, record 0x23). Returns 1 (blocked) if the quest is active and the
  Ancients have not been defeated (data +0 == 0). If `from_level != 120`,
  returns 0.
- **Level 132 (Worldstone Chamber):** calls `FUN_0058e640` (Eve of
  Destruction, record 0x24). Returns 1 (blocked) if the quest record is
  absent or Baal has not entered the portal (data +0x86 != 1). Returns 0
  once Baal has stepped into the portal (`FUN_0058e600`).
- **Other levels (0..255):** return 0 (not blocked).

Tested by `tools/emu/quest_warp.py` against game.exe 1.14d across 270 level
combinations and quest states.

## The quest log (QuestLog.cpp)

- **Art:** `FUN_004a23d0` loads questbackground (4 pieces), questtabs /
  expquesttabs, questsockets, questdone, invps and questlast.
  `FUN_004a3220` loads each quest's icon by the name list at 0x6da2c8
  (a1q1 ..).
- **The table:** 0x723f30 has 16 bytes a quest: shown, icon, slot, act,
  the log record, the quest's flag number. The acts' icon ranges are at
  0x723f08.
- **Drawing (`FUN_004a34f0`):**
  - the background at the panel;
  - the tabs at x 5, 0x43, 0x81, 0xbf, 0xfd (the expansion's), frame
    2 × act when selected, else + 1;
  - each icon at its slot (0x723ea8: (26 | 123 | 220, 121 | 218),
    bottom-left), with a socket under it (frame 1 when selected);
  - the selected quest's name at y 248, then its lines from y 270,
    20 apart, wrapped to 270 px.
- **Icon frames:** 26 not started, 0 under way, 1–24 the completion
  animation (100 ms a frame), 24 done, 25 selected.
- **The text:** `FUN_004a1950` picks the line from the flags and the log
  state the server sends. Each record is the name, a message to replay,
  then {string, message} per log state.

- **The Den's record** (0x7237a4, the table's +4): name 3714, the message
  to replay 76, then {string, message} a log state, state s at [2s + 1]:
  1 3735, 2 3736, 3 3737 (empty), 4 3738 "Monsters remaining: " + the
  count (3739 "One monster left." for one), 5 3740; 11 3728 (done in a
  previous game), 12 3727 (another player's), 13 3726 (done).
- **The done animation:** a finished quest whose bit 12 is clear plays
  frames 0..24, one a 100 ms (`GetTickCount`), cursor_questdone (Sounds.txt
  14) at frame 1; then bit 12 is set in the client's copy of the flags
  (0x4a3943) and C->S 0x58 sent with the quest (0x4a38ae; 0x4a278f for each
  still to play as the log shuts): `FUN_0054c9c0` sets it in the server's,
  which the save writes. Once a character. d2d: `cmd::QuestWatched`.
- **Buttons** (bottoms 58 above the screen's, panel y + 422): close, the
  store buttons' frames 10 / 11 at x 0x116 (hit 0x24 x 0x22); questlast at
  0xe2 (hit from 0xe6, 0x1e x 0x21), which plays the quest's message again.

d2d: `draw_quest_log` / `quest_text` / `quest_button_at` in panels.hpp,
opened with Q; the View carries the log states, the game's flags and the
Den's count. All six Act 1 records are in (quests-act1.md).

### The panel in full (FUN_004a34f0, FUN_004a3e40, FUN_004a42a0)

- **Tabs:** an act's tab is drawn only once the act before it is over
  (quests 7, 15, 23, 26 bit 0; the fifth needs the expansion): the open
  tab frame 2 × act, the others 2 × act + 1, the rest none. The classic
  game loads `questtabs` (four, x 5, 0x52, 0x9f, 0xec, bottom 32), the
  expansion `expquesttabs` (five, bottom 33). A press in the top 0x1c rows
  (FUN_004a26f0, 0x40 a tab, 0x50 classic) switches tab: the old tab's
  pending done animations count as seen (FUN_004a2760 sets bit 12), the
  act falls back to the last open one (FUN_004a2220), the pick is made
  again (FUN_004a3220(act, 1)).
- **Icons** by the picker's +0x266: 2 frame 26; 3 frame 0, 25 while held
  (0x7bf2b5, the icon the mouse went down on); 1 frame 24, or while held
  `questdone` frame = the icon's index a row up (0x724220 = −1); 0 the done
  animation. The socket under it: frame 1 and a row up (0x72421c = −1)
  when picked (0x7bf2b9).
- **Text:** font 8 (FontFormal11). The name centred at x 0xa0, bottom 248;
  the lines left-aligned at x 16 (0x724214), from y 270 (0x724210), 20
  apart, wrapped to 270 (FUN_00502970). Not drawn while a questlast replay
  plays (0x7bf2b3).
- **The replay** (`FUN_004a27d0`, questlast let go): `FUN_004a1320` with the
  message, EDX 1 (0x4a281a) and 0 opens the speech in the panel: x the
  panel's, top 0x105 below the panel's (0x4a1356), its voice with it. With
  `DAT_007bf236` 1 `FUN_0049d5a0` draws the rising lines and no dark box.
  0x7bf2b3 is set, and the log's presses and releases do nothing.
  `FUN_0049e7e0` keeps 0x4a27b0 as the speech's end: it clears 0x7bf2b3 and
  itself, called when the speech is over (`FUN_004a0770`) or cut
  (`FUN_004a08c0`), so the log answers again.
- **What cuts it:** a press or a typed key after 100 ms, as any speech
  (`FUN_004a1770`). The speech's handlers are registered after the log's, run
  first (npc-menu.md) and end the message (`FUN_00420290`), so a press on
  Close, or Esc, only cuts it; the next one shuts the log. A quest's news
  doesn't move the pick meanwhile (0x4a2f4a).
- **Clicks:** an icon is held only when it has text (+0x264), with
  cursor_button_click (Sounds.txt 4); let go on the same icon and it is
  picked and remembered for the tab (0x7bf2bd). Hit boxes 0x38 × 0x34 at
  0x723eb0 (the slot table's second pair). Close: hit x 0x116..0x139, y
  0x188..0x1a9 (FUN_004a2690); questlast: 0xe6..0x103 by 0x187..0x1a7
  (FUN_004a2610). Hover texts (font 9, FUN_00502280, bottom 0x5f above the
  panel's): 4144 "Close" centred at 0x128, 3720 "Speech" at 0xf1.
- **Opening** (FUN_004a3fe0 → FUN_004a2300, FUN_004a3220(act, 0)): the
  player's act's tab (as far as open), the animation counters reset. The
  pick: the Quest Log button's quest for the tab (0x7bf280); else, in the
  table's order, the first quest whose state changed since it was last
  read (+0x263: the picker keeps each quest's state at 0x7bf380) or whose
  done animation is to play; else the tab's remembered pick; else the
  first under way (shown 3).
- **Shutting** (UI 0xf off, FUN_00455ae0 → FUN_004a28d0): the tab's pending
  done animations count as seen.

### The Quest Log button (UI 0x11)

S→C 0x5d (6 bytes: quest, flags, log state, s16; `FUN_0045e540` →
`FUN_004a2cb0`) with no flags is a quest's log state: with the log shut it
turns on UI 0x11 and keeps the quest's slot for its tab (`FUN_004a2c30`,
0x7bf298 = 1); with it open the quest is picked if it's in the tab. The
server sends it from `FUN_00544190` (each log change sent per player) and
`FUN_00545920` (log 12, "another player"). Flags 2 are sounds: event 4
(Akara's ring, `FUN_005458e0(player, 4)`) plays item_ring (241).

**What one send does (`FUN_00544190`, fastcall game, unit, quest id; `ret 4`).**
It walks the game's quest records (`game[+0x10f4]`, list head, next at +0xf4)
for the one whose +0 is the quest id; none, nothing. It sends only if the
unit's level (`FUN_00620bb0` -> `FUN_0061a1b0`) has the record's act
(`FUN_006427f0` of the level against the record's byte +8). The packet is
0x5d, the quest id, the record's byte +0x14, then the log state: the
record's callback +0xe8 with (record, unit, game's player bits, `&state`) when
it has one, else `FUN_00543f90` on the unit's bits for the game's difficulty
(`game[+0x6d]`); it goes out through `FUN_0053d710` -> `FUN_0053b280` (6
bytes). After it: quest 1 runs `FUN_005901e0`, quest 0x24 `FUN_00588c50`
(their results are dropped), then `FUN_0053d710`'s send. It's the callee of
the "quest update" notifiers above and of the per-player callbacks
`FUN_00544300` (record, log, callback, game, flag) runs for each player when
its flag is 1: the log is stored in the record (+0xb) either way, and with flag
0 nobody is sent it. In the decompile 85 `FUN_00544300(...)` calls pass
flag 1, 18 pass 0 (`FUN_00587b00`, `FUN_0058fdd0`, `FUN_00590980`,
`FUN_00591ac0`, `FUN_00592250`, `FUN_00595c60`, `FUN_00596010`,
`FUN_00596de0`, `FUN_0059af50`, `FUN_0059d1c0`, `FUN_005b39a0`,
`FUN_005b6100`, `FUN_005b7740`, `FUN_005b7a60`, `FUN_005b9240`,
`FUN_005bb210`, `FUN_005bc3c0`, `FUN_005bc5a0`) and two compute it
(`FUN_00599420`, `FUN_005bcf60`). The result of a record's own +0xe8
callback is tested after the call (`CMP AL, 1` at 0x5442af); that branch isn't read.

d2d sends a quest's log as an event (`ev::QuestNews`) where its record's
flag-1 sites are ported (`news`: act 1's six, act 2's five but a2q2, act 3's five but a3q2, a4q2 .. a4q4,
act 5's six except a5q4's unmodeled first-think site); the client
doesn't also read a change in their View's log for a send
(`rules::quest_log_sent_by_event`, `tests/test_quest_log_sends.cpp`). a1q5's
sites, read in game.exe, all pass flag 1: the Moldy Tome's message heard
(`FUN_00594960`: log 1, and log 2 when it was 3), a level change
(`FUN_00595010`: into level 0x14 log 3 or 4, into 0x19 log 2) and the
kill's timer (0x5954c0, state 5: log 0xd); the dead `FUN_00595160` isn't
ported. Each goes to a player unless done (bit 0; bit 15 isn't read) without bit 13 / 14
(`FUN_00594830`; `tools/emu/quest_log_sends.py`). The View's log is what was sent
(`World::Player::sent_log`): what the join sent at a game's first View ("Joins" above), then each `ev::QuestNews` that passes
the act test; a record's log moving with no send leaves it (`tests/game/test_quest_log_as_sent.cpp`).

Act 1's other records' `FUN_00544300` calls, read at each call site in game.exe (the flag is
the first push, the log EDX; `tests/test_quest_log_sends_act1.cpp`). Each record's callback
(a1q1 `FUN_0058fbe0`, a1q2 `FUN_00590830`, a1q3 `FUN_005912e0`, a1q4 `FUN_005920d0`, a1q6
`FUN_00595b20`) sends to a player unless done or closed (bit 0 or 15) without bit 13 / 14. In
call-site order:

| call site | record | log | flag | when | d2d |
|---|---|---|---|---|---|
| 0x58fc6f | a1q1 | 1 | 1 | Akara's talk closes after 64 (`LAB_0058fc40`, data +0x86) | `DenQuest::talk_closed` |
| 0x58fef8 | a1q1 | 0xd | 0 | the reward (`FUN_0058fdd0`) | `DenQuest::said` |
| 0x59024e | a1q1 | 5 | 1 | the clear's 8-tick timer, still state 4 (`LAB_00590230`) | `World::act1_quest_step` |
| 0x59041d | a1q1 | 4 | 1 | a death, all rooms up and under 6 left (`FUN_00590260`) | `DenQuest::killed` |
| 0x590455 | a1q1 | 4 | 1 | a death at log 4 with 6 or more left | `DenQuest::killed` |
| 0x5904d3 | a1q1 | 2 | 1 | into the Den under log 2 (`FUN_00590470`) | `DenQuest::enter_den` |
| 0x590595 | a1q1 | 1 | 1 | out of town at state 2, log not 1 (`FUN_00590470`) | `DenQuest::left_town` |
| 0x59094c | a1q2 | 1 | 1 | Kashya's talk closes after 81 (`LAB_00590920`, data +3) | `BurialQuest::talk_closed` |
| 0x590a54 | a1q2 | 0xd | 0 | the reward (`FUN_00590980`) | `BurialQuest::said` |
| 0x590c04 | a1q2 | 3 | 1 | the kill's timer (`LAB_00590bf0`) | `BurialQuest::tick` |
| 0x590ff4 | a1q2 | 2 | 1 | into the Burial Grounds at log 0 or 1 (`FUN_00590fa0`) | `BurialQuest::enter` |
| 0x5913ff | a1q3 | 1 | 1 | Charsi's talk closes after 146 (0x5913c0, data +2) | `ToolsQuest::talk_closed` |
| 0x591421 | a1q3 | 0xd | 1 | Charsi's talk closes after the return (data +3) | `ToolsQuest::talk_closed` |
| 0x591891 | a1q3 | 1 | 1 | out of town at state 2, log not 1 (`LAB_00591810`) | `ToolsQuest::enter` |
| 0x59191b | a1q3 | 1 | 1 | the last carrier loses the malus (`FUN_005918d0`, event 6: nothing calls its wrapper) | none |
| 0x5919b4 | a1q3 | 2 | 1 | the malus picked up (`FUN_00591960`) | `ToolsQuest::picked_up` |
| 0x591a59 | a1q3 | 3 | 1 | the last carrier leaves, the stand used (0x591a20, event 9) | not ported (d2d's log goes by what each player holds) |
| 0x591c21 | a1q3 | 1 | 0 | the stand drops the malus (`FUN_00591ac0`) | `ToolsQuest::operate` |
| 0x5921e9 | a1q4 | 1 | 1 | Akara's talk closes after 97 (`FUN_005921b0`, data +0x53) | `CainQuest::talk_closed` |
| 0x59221f | a1q4 | 3 | 1 | Akara's talk closes after the decipher (data +0x64) | `CainQuest::talk_closed` |
| 0x592371 | a1q4 | 3 | 0 | the decipher heard (`FUN_00592250`) | `CainQuest::said` |
| 0x592c11 | a1q4 | 1 | 1 | the scroll gone, the tree used (`FUN_00592bd0`) | not ported (the rewind) |
| 0x592c5a | a1q4 | 1 | 1 | the scroll gone, the tree not used | not ported (the rewind) |
| 0x593446 | a1q4 | 6 | 1 | the Gibbet's mode ends (`FUN_00593290`) | `CainQuest::rescued` |
| 0x593a65 | a1q4 | 4 | 1 | the fifth stone, under log 4 (`FUN_00593710`) | `CainQuest::stone` |
| 0x593c3d | a1q4 | 2 | 1 | the tree drops the scroll (`FUN_00593af0`) | `CainQuest::tree` |
| 0x595baf | a1q6 | 1 | 1 | Cain's talk closes after 166 (0x595b80, data +0x195) | `AndyQuest::talk_closed` |
| 0x595d63 | a1q6 | 0xd | 0 | the reward (`FUN_00595c60`) | `AndyQuest::said` |
| 0x596071 | a1q6 | 2 | 1 | into Catacombs 4 under log 2 (`FUN_00596010`) | `AndyQuest::enter` |
| 0x596092 | a1q6 | 1 | 0 | into Catacombs 1..3 at log 0 | `AndyQuest::enter` |
| 0x59656a | a1q6 | 3 | 1 | the kill's timer at 12, log not 3 or 0xd (0x596500) | `AndyQuest::tick` |
| 0x596e59 | a1q4 | 4 | 0 | into Tristram, state past 5 (`FUN_00596de0`) | `CainQuest::enter` |
| 0x596ff6 | a1q4 | 5 | 1 | into Lut Gholein before the rescue (`FUN_00596de0`) | `CainQuest::rogues` |
| 0x5973c4 | a1q4 | 5 | 1 | the same from `FUN_00597310` | `CainQuest::rogues` |

Act 2's `FUN_00544300` calls, read the same way (a linear sweep of 0x5985b0 .. 0x59f940 for
`call 0x544300` finds these 24; `tests/test_quest_log_sends_act2.cpp`). Each record's callback (a2q1
`FUN_005988b0`, a2q3 `FUN_00599f50`, a2q4 `FUN_0059ad50`, a2q5 `FUN_0059bcb0`, a2q6 `FUN_0059c650`) sends
to a player unless done or closed (bit 0 or 15) without bit 13 / 14, as act 1's do; it hands
`FUN_00544190` the record id (the word less one). a2q2 (record 9, quest 10) has no `FUN_00544300` call:
its log is its own (+0xe8 `FUN_0059e630`), sent straight to the one player by `FUN_00544190(9)` from the
item pickup (`FUN_00599a30`, `FUN_00599570`), which d2d still reads from the View's change. In call-site
order:

| call site | record | log | flag | when | d2d |
|---|---|---|---|---|---|
| 0x5989bc | a2q1 | 1 | 1 | Atma's talk closes after 304 (`LAB_00598990`, data +8) | `RadamentQuest::talk_closed` |
| 0x598b42 | a2q1 | 0xd | 1 | Atma's 334 with bits 1 and 13, state not 5 (`FUN_00598a70`) | `RadamentQuest::said` |
| 0x598f8e | a2q1 | 3 | 1 | the kill's 12-tick timer, state 4 (`LAB_00598f70`) | `RadamentQuest::tick` |
| 0x5994c1 | a2q1 | 2 | 1 the first time (data +9), then 0 | Radament takes a non-melee think (past the A1/A2 branches) in Sewers 3 under state 3 or log 2 (`FUN_00599420`, from `FUN_005f2b10` at `0x5f2c47`) | `RadamentQuest::engaged` (`World::act2_update`; verified by `tools/emu/radament_think_quest.py`) |
| 0x59a364 | a2q3 | 1 | 1 | the sun goes out (`FUN_0059a350`): its timer (`LAB_0059ed80`), the altar's room, the join, into town with it pending | `TaintedSunQuest::tick`, `TaintedSunQuest::altar_seen`; the join's (`FUN_0059a5d0` -> `FUN_0059a570`) not ported (whether the joining player is on the list then isn't traced); the pending one (data +3, the act not loaded, `FUN_0059ee00`) d2d doesn't hold |
| 0x59a455 | a2q3 | 2 | 1 | the altar's room comes up at log 0 (`FUN_0059a3f0`) | `TaintedSunQuest::altar_seen` |
| 0x59a71e | a2q3 | 3 | 1 | the altar's 10-tick timer, state 4 (`LAB_0059a700`) | `TaintedSunQuest::tick` |
| 0x59ae8e | a2q4 | 2 | 1 | Drognan's talk closes after 373 (`LAB_0059ae60`, data +4) | `ArcaneQuest::talk_closed` |
| 0x59b07f | a2q4 | 5 | 0 | the journal's 396, open, under log 5 (`FUN_0059af50`) | `ArcaneQuest::said` |
| 0x59b199 | a2q4 | 3 | 1 | Jerhyn's 377 (`FUN_0059af50`) | `ArcaneQuest::said` |
| 0x59b6b0 | a2q4 | 1 | 1 | the staff made, open, log 0 (`FUN_0059b660`) | `ArcaneQuest::staff_made` |
| 0x59be04 | a2q5 | 0xd | 1 | the thanks (419..429) with bits 1 and 13 (`FUN_0059bd70`) | `SummonerQuest::said` |
| 0x59c006 | a2q5 | 4 | 1 | the death's timer's second run (`LAB_0059bfd0`) | `SummonerQuest::tick` |
| 0x59c389 | a2q5 | 2 | 1 | his first think, under log 2 (`FUN_0059c330`) | `SummonerQuest::engaged` |
| 0x59c798 | a2q6 | 4 | 1 | Tyrael's talk closes after 302 (`LAB_0059c760`, data +9) | `SevenTombsQuest::talk_closed` |
| 0x59c7c4 | a2q6 | 1 | 1 | Jerhyn's talk closes after 430 (data +8) | `SevenTombsQuest::talk_closed` |
| 0x59c7e2 | a2q6 | 6 | 1 | Jerhyn's talk closes after 442 (data +0xa) | `SevenTombsQuest::talk_closed` |
| 0x59cdfc | a2q6 | 0xd | 1 | Meshif's 450 with bits 4 and 13 (`FUN_0059cb20`) | `SevenTombsQuest::said` |
| 0x59cf07 | a2q6 | 3 | 1 | Duriel's 8-tick timer, log not 3..5 (`LAB_0059cee0`) | `SevenTombsQuest::tick` |
| 0x59d299 | a2q6 | 1 | 1 | into the Canyon at log 0, Duriel alive (`FUN_0059d1c0`) | `SevenTombsQuest::enter` |
| 0x59d2e1 | a2q6 | 2 | 0 | into the true tomb or the Lair at log 0 or 1 | `SevenTombsQuest::enter` |
| 0x59ec56 | a2q3 | 0xd | 0 | the thanks (362..372) with bit 13, open, state not 5 (`LAB_0059ebe0`) | `TaintedSunQuest::said` |
| 0x59ecd4 | a2q3 | 2 | 0 | Drognan's 348 at log 1 | `TaintedSunQuest::said` |
| 0x59f110 | a2q4 | 4 | 1 | into the Sanctuary under log 4 (`FUN_0059f0c0`) | `ArcaneQuest::enter` |

Unlike act 1's, act 2's rewards (a2q1's, a2q5's and a2q6's log 0xd) are flag 1; a2q3's is flag 0.

Act 3's `FUN_00544300` calls, read the same way (a linear sweep of 0x5b6ed0 .. 0x5bde70, a3q0's first
function to a3q2's last, finds these 34; `tests/game/test_quest_log_sends_act3.cpp`,
`tests/game/test_guardian_log.cpp`). Each record's callback (a3q1 `FUN_005b7340`, a3q3 `FUN_005b8bf0`, a3q4
`FUN_005b9e70`, a3q5 `FUN_005baf70`, a3q6 `FUN_005bc210`) sends to a player unless done or closed (bit 0 or 15)
without bit 13 / 14, and hands `FUN_00544190` the record id (the word less two); a3q2's `FUN_005b7f90` sends
unless bit 0 or 15, 13 and 14 not read. a3q2 stays on the View's change: its item pickup (`FUN_005b8210`, +0xb0)
sends its own 0x5d to the one player (`FUN_005b81c0`: 0x5d, 0x10, the record's +0x14, the log the code picks).
a3q1's, a3q3's and a3q4's logs are their +0xe8's (`FUN_005b7d70`, `FUN_005b8cc0`, `FUN_005ba170`; a3q4's last
case reads +0xb); a3q5's and a3q6's the usual `quest_log` on +0xb. In call-site order:

**Khalim-part pickup (`FUN_005b8210`, 0x5b8210).** `FUN_005bda30` stores this
handler in record 0x10's item-event slot `+0xb0`. Its EDX event has the game
at `+0`, item at `+8`, and event player at `+0xc`. It gets that unit's player
data with `FUN_006221a0`, selects the difficulty's quest-bit buffer through
player data `+0x10` and game byte `+0x6d`, and returns unless word 0xf bit 0 is
set and Khalim word 0x12 bit 0 is clear (`FUN_0065c310`). `FUN_00628590`
supplies the event item's code. Five `FUN_00558110` calls, in flail, Will,
eye, brain, heart order, test the event player's cursor and inventory; that
helper applies the quest-item difficulty checks described under
`World::carries`. Bits 5 and 7 are also read. There are no walks over other
players and no game-global writes.

For an eye, the sent state is 2 without the brain, else 3 without the flail,
else 4 without the heart, else 7. For a heart it is 2 without the brain, then
3 without the flail, 1 without the eye, else 7. For a brain it is 4 without
the heart, then 3 without the flail, 1 without the eye, else 7. For a flail
it is 1 without the eye, 2 without the brain, 4 without the heart, else 5
when bit 5 is clear and 7 when it is set. A Will changes record byte `+0xb`
to 7 when that byte was nonzero. It then repeats the word 0xf bit-0 test and,
because the entry gate required that bit, returns at 0x5b8350: the apparent
state-5 / state-6 sends below that branch are unreachable. Unknown item codes
do nothing.

The eye, heart, brain and flail state branches call `FUN_005b81c0` (0x5b81c0). That helper builds
six stack bytes `{0x5d, 0x10, record[+0x14], state, 0, 0}`, resolves only the
event player's client with `FUN_005531c0(event[+0xc])`, and passes that client
and packet to `FUN_0053d710`; the latter copies the six bytes to the server's
client queue through `FUN_0053b280`. The helper has no return value and no
other data effect. `tools/emu/khalim_pickup_news.py` runs both functions over
330 gate, bit and carried-part combinations and captures that final packet.
d2d ports the branch matrix as `KhalimQuest::pickup_log_state` and raises
`ev::QuestNews` only on the acting player's queue in `World::item_event`.
`ev::QuestNews` carries the packet's state byte (the record's log, the
pickup matrix's choice), which the client keeps as its own log state
(`QuestLog::shown`, game.exe's 0x7bf380, written by `FUN_004a2cb0`); a2q2's
is the View's working-out of record 9's log at the pickup.

| call site | record | log | flag | when | d2d |
|---|---|---|---|---|---|
| 0x5b76af | a3q1 | 1 | 1 | out of the docks at state 2, not done, log not 1 (`LAB_005b7620`) | `LamEsenQuest::enter` |
| 0x5b77c6 | a3q1 | 1 | 1 | Alkor's 549 (`FUN_005b7740`) | `LamEsenQuest::said` |
| 0x5b78c7 | a3q1 | 0xd | 0 | Alkor's 564 | `LamEsenQuest::said` |
| 0x5b79ab | a3q1 | 2 | 1 | the tome into an inventory, open (`FUN_005b7970`, event 4) | `LamEsenQuest::picked_up` |
| 0x5b7a4f | a3q1 | 1 | 1 | the tome dropped, open (`LAB_005b7a00`, event 5) | `LamEsenQuest::dropped` |
| 0x5b7b71 | a3q1 | 1 | 0 | the stand drops the tome, log not 1 (`FUN_005b7a60`) | `LamEsenQuest::take` |
| 0x5b7bb1 | a3q1 | 8 | 1 | the last carrier leaves, one taken, state up to 3 (`LAB_005b7b80`, +0xc4; data +5) | not ported (d2d's log goes by what each player holds) |
| 0x5b7c05 | a3q1 | 2 | 1 | a joiner brings the first tome back with data +5 (`LAB_005b7bc0`, +0xd8) | not ported (data +5 comes only from 0x5b7bb1) |
| 0x5b804b | a3q2 | 1 | 1 | Cain's talk closes after 543 (`LAB_005b8020`, data +1) | `KhalimQuest::talk_closed` |
| 0x5b8c84 | a3q3 | 2 | 1 | Hratli's talk closes after 571 (`LAB_005b8c50`, data +1) | `BladeQuest::talk_closed` |
| 0x5b934b | a3q3 | 0xd | 0 | Ormus's 587 (`FUN_005b9240`) | `BladeQuest::said` |
| 0x5b9581 | a3q3 | 4 | 1 | the Gidbinn into an inventory, open (`FUN_005b9520`) | `BladeQuest::picked_up` |
| 0x5b95e9 | a3q3 | 3 | 1 | the same, after state 4 | `BladeQuest::picked_up` |
| 0x5ba0e9 | a3q4 | 5 | 1 | Alkor's talk closes with data +8 (`LAB_005ba0b0`) | `GoldenBirdQuest::talk_closed` |
| 0x5ba114 | a3q4 | 2 | 1 | Cain's with data +9 | `GoldenBirdQuest::talk_closed` |
| 0x5ba134 | a3q4 | 4 | 1 | Cain's with data +0xa | `GoldenBirdQuest::talk_closed` |
| 0x5ba15c | a3q4 | 3 | 1 | Meshif's with data +0xb | `GoldenBirdQuest::talk_closed` |
| 0x5ba73d | a3q4 | 3 | 1 | the bird picked up, neither bit 0 nor 1 (`FUN_005ba6a0`) | `GoldenBirdQuest::picked_up` |
| 0x5ba75d | a3q4 | 1 | 1 | the figurine picked up | `GoldenBirdQuest::picked_up`; a save's corpse raises no event as it loads (d2s-save-write.md "Loading the corpse list") |
| 0x5ba9d1 | a3q4 | 6 | 1 | the last quest item leaves, figurine made here, state under 4 (`LAB_005ba9a0`, +0xc4; data +0x15) | `GoldenBirdQuest::carrier_left` |
| 0x5baa5a | a3q4 | 1 / 3 | 1 | a joiner brings the first back with data +0x15 (`FUN_005ba9e0`, +0xd8) | `GoldenBirdQuest::join_more` |
| 0x5bac45 | a3q4 | 1 | 1 | its carrier's death at log 0 (`FUN_005bab60`) | `GoldenBirdQuest::killed` |
| 0x5bb0ee | a3q5 | 2 | 1 | Ormus's talk closes after 594 (`LAB_005bb0c0`, data +4) | `BlackenedTempleQuest::talk_closed` |
| 0x5bb1c0 | a3q5 | 2 | 0 | out of the docks told, log under 3 (`LAB_005bb120`) | `BlackenedTempleQuest::enter` |
| 0x5bb35c | a3q5 | 0xd | 0 | Cain's 626 with bits 4 and 13, state not 7 (`FUN_005bb210`) | `BlackenedTempleQuest::said` |
| 0x5bb5ec | a3q5 | 1 / 3 | 1 | a Council member made, log not that (`FUN_005bb550`) | `BlackenedTempleQuest::council_made_one` |
| 0x5bbdb3 | a3q5 | 4 / 0xd | 1 | the last Council member's death (`FUN_005bbc00`) | `BlackenedTempleQuest::council_died` |
| 0x5bc39e | a3q6 | 2 | 1 | Ormus's talk closes after 628 (`LAB_005bc370`, data +3) | `GuardianQuest::talk_closed` |
| 0x5bc450 | a3q6 | 2 | 0 | out of the docks told, log under 3 (`FUN_005bc3c0`) | `GuardianQuest::enter` |
| 0x5bc4e2 | a3q6 | 3 | 1 | into the Durance 1 at log 0 or 2 | `GuardianQuest::enter` |
| 0x5bc53b | a3q6 | 4 | 1 | into the Durance 3, log not 4 | `GuardianQuest::enter` |
| 0x5bc6b1 | a3q6 | 0xd | 0 | the report with bits 0xb and 13 (`FUN_005bc5a0`) | `GuardianQuest::said` |
| 0x5bc73d | a3q6 | 4 | 1 | Mephisto's 12-tick timer, log not 4 (0x5bc720) | `GuardianQuest::quest_step` |
| 0x5bcfc2 | a3q6 | 6 / 7, or the saved one | state past 0 | `FUN_005bcf60` | not ported (nothing calls it) |

d2d takes a record's `news` at the end of the World's tick (`World::act1_update`, `World::act2_update`,
`World::act3_update`), so the
callback reads each player's bits then, not at the call (the Gibbet's credit passes,
`FUN_00593130` / `LAB_005931c0`, come before `FUN_00593290`'s send in game.exe as in d2d;
a bit set between a call and the tick's end elsewhere is not traced).

Act 4's `FUN_00544300` calls, read the same way (a linear sweep of 0x5b3780 .. 0x5b6e00;
`tests/game/test_quest_log_sends_act4.cpp`). Each callback (`FUN_005b3940`, `FUN_005b4e40`,
`FUN_005b59c0`) sends unless done or closed (bit 0 or 15) without bit 13 / 14, and hands
`FUN_00544190` record 0x16, 0x17 or 0x18. In call-site order:

| call site | record | log | flag | when | d2d |
|---|---|---|---|---|---|
| 0x5b3ad0 | a4q1 | 0xd | 0 | Tyrael's 676 reward (`FUN_005b39a0`) | `IzualQuest::said` |
| 0x5b3ba4 | a4q1 | 4 | 1 | Izual's ghost says 675 | `IzualQuest::said` |
| 0x5b3e90 | a4q1 | 3 | 1 | the death's 3-tick timer, state 4, log not 4 / 13 (`FUN_005b3e60`) | `IzualQuest::ghost_timer` |
| 0x5b41bf | a4q1 | 1 | 0 | into the fortress at state 2, log 0 (`LAB_005b4140`) | `IzualQuest::enter` |
| 0x5b41fc | a4q1 | 1 | 1 | Tyrael's talk closes after 670 (`LAB_005b41d0`, data +0x11) | `IzualQuest::talk_closed` |
| 0x5b43bd | a4q1 | 2 | 1 | Izual's first think under log 2 (`FUN_005b4390`) | `IzualQuest::greet` |
| 0x5b4f16 | a4q2 | 1 | 0 | into the fortress at state 2, log 0 (`LAB_005b4ea0`) | `TerrorQuest::enter` |
| 0x5b4f6b | a4q2 | 1 | 1 | into the Chaos Sanctuary under log 1 | `TerrorQuest::enter` |
| 0x5b4fc0 | a4q2 | 1 | 1 | Tyrael's talk closes after 681 (`FUN_005b4f90`, data +0) | `TerrorQuest::talk_closed` |
| 0x5b5438 | a4q2 | 0xd | 1 | Diablo dies while the record is open (`FUN_005b52e0`) | `TerrorQuest::diablo_died`, `World::act4_kill` |
| 0x5b5a6f | a4q3 | 2 | 1 | the forge's InitFn, open, log not 2 / 3 / 13 (`FUN_005b5a20`) | `HellforgeQuest::forge_seen` |
| 0x5b5dbe | a4q3 | 0xd | 1 | the third hammer blow | `HellforgeQuest::operate` |
| 0x5b5e64 | a4q3 | 3 | 1 | the soulstone is set in the forge (`FUN_005b5c10`) | `HellforgeQuest::operate` |
| 0x5b6228 | a4q3 | 0xd | 0 | Cain's 680 reward (`FUN_005b6100`) | `HellforgeQuest::said` |
| 0x5b6473 | a4q3 | 4 with the stone given, else 1 | 1 | Cain's talk closes after 678 / 679 (`FUN_005b6440`, data +2) | `HellforgeQuest::talk_closed` |

Act 5's `FUN_00544300` calls, from the linear sweep of 0x586b50 .. 0x58e990
(`tests/game/test_quest_log_sends_act5.cpp`). Its six callbacks send unless done or closed (bit 0 or
15) without bit 13 / 14, and hand `FUN_00544190` records 0x1f..0x24. In call-site order:

| call site | record | log | flag | when | d2d |
|---|---|---|---|---|---|
| 0x586dad | a5q1 | 1 | 1 | Larzuk's talk closes after 20077 (`LAB_00586d80`, data +8) | `SiegeQuest::talk_closed` |
| 0x586dcd | a5q1 | 4 | 1 | Larzuk's talk closes after 20090 (data +0x16) | `SiegeQuest::talk_closed` |
| 0x586fb8 | a5q1 | 0xd | 1 | Larzuk's 20090 with bits 1 and 13 (`FUN_00586e70`) | `SiegeQuest::said` |
| 0x5873d0 | a5q1 | 3 | 1 | Shenk dies, log under 3 (`FUN_00587330`) | `SiegeQuest::killed` |
| 0x5874bc | a5q1 | 1 | 1 | out of Harrogath at state 2 and log 0 (`FUN_005873e0`) | `SiegeQuest::enter` |
| 0x587941 | a5q1 | 2 | 1 | Shenk's first think, open, log under 2 (`FUN_00587900`) | `SiegeQuest::shenk_seen` |
| 0x587a68 | a5q2 | 1 | 1 | Qual-Kehk's talk closes after 20096 (`LAB_00587a30`, data +0x84) | `RescueQuest::talk_closed` |
| 0x587c1e | a5q2 | 0xd | 0 | Qual-Kehk's 20110 reward (`FUN_00587b00`) | `RescueQuest::said` |
| 0x588145 | a5q2 | 0xc | 1 | the fifth caged prisoner dies (`FUN_00588040`) | `RescueQuest::prisoner_died` |
| 0x588264 | a5q2 | 1 | 1 | into the Highlands / Plateau at log 0 (`FUN_00588200`) | `RescueQuest::enter` |
| 0x58832f | a5q2 | 1 | 1 | out of Harrogath at state 2 and log 0 | `RescueQuest::enter` |
| 0x588707 | a5q2 | 1 | 1 | a cage's InitFn, log 0 and under five dead (`FUN_005886a0`) | `RescueQuest::cage` |
| 0x588b5b | a5q2 | 3 | 1 | every cage is resolved with at least 12 freed (`FUN_005888d0`) | `RescueQuest::portal_opened` |
| 0x588c2e | a5q2 | 2 | 1 | a cage portal opens before every cage is resolved | `RescueQuest::portal_opened` |
| 0x588e08 | a5q2 | 5 | 1 | a caged prisoner's think sees a nearby player (`FUN_00588dd0`) | `RescueQuest::cried` |
| 0x588fb7 | a5q3 | 1 | 1 | Malah's talk closes after 20116 (`LAB_00588f80`, data +0xac) | `PrisonQuest::talk_closed` |
| 0x588fe6 | a5q3 | 4 | 1 | Malah's talk closes after giving the potion (data +0x101) | `PrisonQuest::talk_closed` |
| 0x58976a | a5q3 | 6 | 1 | Malah gives the resistance scroll before Anya's reward (`FUN_00589580`) | `PrisonQuest::said` |
| 0x589a3c | a5q3 | 3 | 1 | frozen Anya's 20131, log under 3 | `PrisonQuest::said` |
| 0x589df3 | a5q3 | 1 | 1 | into the Crystalline Passage / Frozen River at log 0 (`FUN_00589d80`) | `PrisonQuest::enter` |
| 0x589ea5 | a5q3 | 1 | 1 | out of Harrogath at state 2 and log 0 | `PrisonQuest::enter` |
| 0x58aa3d | a5q3 | 2 | 1 | frozen Anya's InitFn under log 2 (`FUN_0058aa10`) | `PrisonQuest::fana_seen` |
| 0x58aa9a | a5q3 | 2 | 1 | the same from `FUN_0058aa50` | `PrisonQuest::fana_seen` |
| 0x58ac23 | a5q3 | 3 | 1 | frozen Anya used without the potion, at log 1 (`FUN_0058abc0`) | `PrisonQuest::thaw` |
| 0x58acf9 | a5q3 | 5 | 1 | the potion is poured | `PrisonQuest::thaw` |
| 0x58b082 | a5q4 | 1 | 1 | Anya's talk closes after 20137 (`FUN_0058b050`, data +0x86) | `BetrayalQuest::talk_closed` |
| 0x58b230 | a5q4 | current | 1 | Anya's 20148 reward (`FUN_0058b1c0`) | `BetrayalQuest::said` |
| 0x58b78d | a5q4 | 4 | 1 | Nihlathak's death timer (`FUN_0058b770`) | `BetrayalQuest::log_timer` |
| 0x58ba3a | a5q4 | 2 | 1 | a join with bit 3 (`FUN_0058b990`) | `BetrayalQuest::join` |
| 0x58ba86 | a5q4 | 1 | 1 | a join with bit 2 | `BetrayalQuest::join` |
| 0x58bb09 | a5q4 | 2 | 1 | into Nihlathak's Temple with log 1 (`LAB_0058bab0`) | `BetrayalQuest::enter` |
| 0x58bc6d | a5q4 | 3 | 1 | Nihlathak's think while the log is under 3 (`FUN_0058bc40`, from `FUN_005ee5d0` each think) | `BetrayalQuest::nihlathak_think` (`Monster::quest_think`) |
| 0x58bea9 | a5q5 | 1 | 1 | Qual-Kehk's talk closes after 20153 (`LAB_0058be80`, data +1) | `RiteQuest::talk_closed` |
| 0x58c2f2 | a5q5 | 1 | 1 | Qual-Kehk's 20153, log not 1 (`FUN_0058c290`) | `RiteQuest::said` |
| 0x58c33d | a5q5 | 3 | 1 | the Ancients' 20002, log not 3 | `RiteQuest::said` |
| 0x58cb86 | a5q5 | 0xd | 1 | the last Ancient dies (`FUN_0058c9a0`) | `RiteQuest::ancient_died` |
| 0x58cc2e | a5q5 | 1 | 1 | out of Harrogath at state 2, log not 1 (`FUN_0058cba0`) | `RiteQuest::enter` |
| 0x58cc6f | a5q5 | 2 | 1 | into the Summit after state 2, log under 2 | `RiteQuest::enter` |
| 0x58d3ca | a5q5 | 3 | 1 | the Summit altar is used, log not 3 (`FUN_0058d310`) | `RiteQuest::altar` |
| 0x58df72 | a5q6 | 4 | 1 | Baal dies (`FUN_0058df20`) | `EveQuest::killed` |
| 0x58e24b | a5q6 | 1 | 1 | out of Harrogath at state 2, log not 1 (`FUN_0058e190`) | `EveQuest::enter` |
| 0x58e289 | a5q6 | 2 | 1 | into a level past 130, open, log under 2 | `EveQuest::enter` |
| 0x58e3ce | a5q6 | 1 | 1 | a5q5's chain opens the record (`LAB_0058e390`) | `EveQuest::opened` |
| 0x58e637 | a5q6 | 3 | 1 | Baal walks into the Chamber portal, log under 3 (`FUN_0058e600`) | `EveQuest::baal_gone_in` |

Both local paths (the View's log change and `ev::QuestNews`) apply the act test
above through `rules::quest_log_send_in_act`; a joined game's 0x5d is not
tested again (the host's `FUN_00544190` sent it, and `FUN_004a2cb0` has no act
test). A log word's act is its record's +8: the word's record is 0x723f30's
row +8, and `FUN_00545d80` copies each record's act from the init table
0x731510 (row +4; the id at +0x10) into the record's +8. Read from both: words
1..6 only in Act 1, 9..14 in Act 2, 17..22 in Act 3, 25..27 in Act 4 and 35..40
in Act 5; word 34 is record 30, an Act 1 record with no shown slot; words with
record 37 (24 among them) have none. `test_quest_log_act_send` covers every
record and adjacent gap. The unported flag-1 sites named in the per-act tables remain gaps.

`FUN_004a2a80` draws it like New Stats (levelsocket, level, the label
3928 "Quest Log" centred over it). Its row (0x7241c0, 20 bytes x0, x1,
y0, y1, label bottom, filled for 640 × 480 at 0x6cac30, drawn + H − 480;
`FUN_004a2900` picks): x 40 (W/2 + 40 with only the left panel open), y
H−195..H−160 (label H−198), or H−140..H−105 (H−143) with the left panel
and the character panel open. Not drawn with both panels open or the log
up. Pressed over it (`FUN_004a2a20`): held, Sounds.txt 4; let go over it
(`FUN_004a4110`): UI 0x11 off and the log opens on its quest. Opening the
log with Q doesn't turn it off.

d2d: `quest_log_open` / `_close` / `_tab` / `_notify`, `quest_log_button`
(panels.hpp), `rules::quest_log_pick` / `quest_log_act`.
In a joined game the log is the host's (0x52 / 0x5d / 0x29, net-packets.md
"Quests"), and d2d's own records don't act (`World::hosted_quests`).
ponytail: a change in the View's log state stands in for each 0x5d (so a
log change the server keeps to itself, Burial's 13 at the reward, also
brings the button); the player's act is taken as Act 1's.

## QUESTS.CPP helpers (second pass)

Two oracles verify 20 small functions against stock 1.14d (game.exe SHA-256
`631066c1...adaaf`), with every callee hooked and logged; their bodies are not
claimed here.

`tools/emu/quest_small.py`: `FUN_00543b90` (kind-3 event record, dispatched
through `FUN_005438e0(1, 0)`), `FUN_00543ce0` (kind 0) and `FUN_00543de0`
(kind 6) through `FUN_005439a0(0)`; `FUN_00544470` (game +0x10f4 data's +8,
assert line 0x7b3 on a null game); `FUN_00545290` / `FUN_00545300` (an id list
whose count word is at +0x80); `FUN_00545760` (data +0x20 = DL, then
`FUN_005537d0(0, FUN_005456f0)`); `FUN_00545830` (tag 0x49 only);
`FUN_00545990` (`ret 4`); `FUN_00545d40` (record constructor: memset 0xf8,
+0 and +4 from the stack, +8 = the low byte of the third stack argument, +9 = 1, +0x9c = 0).

`tools/emu/quest_packets.py`: `FUN_00544520` (0x29 plus 0x60 flag bytes; assert
0x7dd), `FUN_00544f60` / `FUN_00544fa0` (add state words to the class's
player-data list; kinds 0/1/2/4 use the 6/11/7/7 words at 0x7318b0, c8, f4,
910, kind 3 and above 4 nothing), `FUN_00545090` / `FUN_00545100` (0x91 state
packet of the words `FUN_00572470` accepts), `FUN_00545530`, `FUN_005455b0`,
`FUN_005456f0` (0x89), `FUN_00545780` (0x27; the tail `FUN_00661480` packs at +6 is not checked, only the opcode, kind byte and id) and `FUN_00545920` (0x5d: six bytes 5d, DL, 0, 0xc, 0, 0; an owner without a level sends nothing; the level rank byte is compared unsigned against the stack byte). The state ids of 00544f60 / 00545090 / 00545100 are the NPC-intro ids, FUN_00545830's tag 0x49 is the portal from Duriel and 00545780 is the gossip packet. Names are Redivivus candidates, verified here by the oracles.

`tools/emu/quest_record_zero_init.py`: row 0's initializer of the init table at
0x731510, `FUN_0058fb80` (thiscall, ECX a fresh record; read from the disassembly
of 0x58fb80..0x58fbdd). It clears the callback block from +0xa0 (0x3c bytes), then
stores +0xa0 := `0x58fad0`, byte +0xc and +0xb := 0, dword +0x18 := 0, dword
+0xe0 := 0 — its quest number stays 0 where the named-record inits store a word
of their own — +0xcc := `0x58fa90` (the message-heard gate testing word 0x9b),
dword +0xdc := `0x736460` (its message table), byte +0xa := 1 (open), +0xe8 :=
`0x58fb40` (plain ret 0xc returning 0) and +0xec := `0x58fb50`
(`quest_record_bit0_gate`, which has its own doc). It writes no +0xc8 hook, the
property quests.md's init-table section already notes for record 0. Verified on a
fresh junk-filled record per call, the memset thunk hooked as a recorder.

## Quest-chain SequenceFilter (`fpSequenceFilter`)

Several quests chain their `fpSequenceFilter` to the next quest in the
act: once the quest reaches its own done state (`nStateFlag` at its last
step, or still before `bIsNotIntroduction`), the filter looks up
`nSequenceQuestId`'s own `D2QuestDataStrc` and calls *its*
`fpSequenceFilter`, so finishing one quest can cascade through several
"is the next one open" checks in a single call. Every instance guards the
function pointer with `IsBadCodePtr` first and halts through
`Fog::Src::ErrorManager::ERROR_UnrecoverableInternalError_Halt` if it's
bad; that branch is dead in practice, since `fpSequenceFilter` is always
set by the owning quest's own InitData. None of these make
`GetQuestState` / `SetQuestState` calls of their own.

Traced instances: `FUN_0059b4a0` (a2q4 → a2q5 the Summoner,
quests-act2.md "Jerhyn and the palace gate"), `FUN_005b7cd0` (a3q1 →
the Blade of the Old Religion, quests-act3.md "Lam Esen's Tome"),
`FUN_005b9610` (a3q3 → AbleGoToAct3, quests-act3.md "The Blade of the Old
Religion"), `FUN_005ba7b0` (a3q4 → SpokeToHratli and the Blade of the Old
Religion, quests-act3.md "The Golden Bird") and `FUN_005bb410` (a3q5 →
the Golden Bird, quests-act3.md "The Blackened Temple"). d2d doesn't
model the function-pointer chain itself; `World::act5_chain` and the
`chain()` helpers in `components/game/world/quests/*.cpp` reach the same
observable effect (the next quest opening) without the `IsBadCodePtr`
guard, which this trace never saw fire on real data.

## Quest slot 39, "ActIntroduced" (not a journal quest)

Slot 39 (`QUEST_ActIntroduced`) is a per-act pseudo-quest used only to
drive each NPC's first-meeting gossip; it never shows in the quest log.
`FUN_005b6e60` (`Q39_InitData`) zeroes the state-handler table, wires
state 0 to `FUN_005b6d30` (`Q39_Callback00_NpcActivate`) and state 0xb to
`Q39_Callback11_ScrollMessage`, points `pNpcMessages` at
`aNpcGossipData`, and sets `nQuestIdReal = QUEST_ActIntroduced`.

`Q39_Callback00_NpcActivate` (`FUN_005b6d30`) fires on interacting with
one of six Act 3 NPCs (Asheara 0xfc, Alkor, Ormus, Meshif2, Cain 3,
Natalya): `PLAYER_CheckIfSpokenWithNPC` gates a first-talk-only
`AddGossipMessageOnMonster`, picking message variant 1 for the one
class-matched slot (Asheara, player class 0, the Amazon) and 0 for every
other first meeting. Flavor text only; no quest-record reads or writes.
Not ported — d2d has no first-meeting NPC gossip of its own yet.

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_00586c40`, `FUN_0058f9b0` | a quest record's callback that clears the caller's byte and answers no | its quest classes hold their own state (components/rules/quests) |
| `FUN_00592860` | FUN_00544070 with a file and line: the record marked changed, no value set | its quest classes hold their own state (components/rules/quests) |
| `FUN_005991b0`, `FUN_0059c3b0` | empty callbacks (a bare ret) in a quest record | its quest classes hold their own state (components/rules/quests) |
| `FUN_0059d6a0` | sends the true tomb's level id (FUN_0061aeb0) as S->C 0x50 | its client is given the tomb's symbol with the quest state (rules::SevenTombsQuest, View::game_quests): no 0x50 packet |
