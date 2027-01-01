# Act 5 quests — game.exe 1.14d

Conventions, flag helpers and the record layout are in `quests.md` /
`quests-act1.md` (callbacks: +0xa0 messages, +0xa8 talk closes, +0xac level
change (param[5] old level, [6] new), +0xc0 a bound unit dies, +0xc8 leaves,
+0xcc heard, +0xd4 joins, +0xd8, +0xe8 log, +0xec "!", +0xf0 open / chain).
Traced 2026-10-23..24 from the decompile; ported in `rules/quests_act5.hpp`,
`game/world/quests/act5.cpp` (thinks in `game/ai/act5.cpp`: Wussie, BaalThrone,
BaalToStairs), played by `tests/quests_d2d.py ... 5`.

## The records

Quest init table `0x731510` (24-byte rows), act index 4:

| row | record | word | init | file | messages | state → block |
|---|---|---|---|---|---|---|
| — | — | 0x2a | `FUN_0058ea50` | (a5q0: the introductions) | 0x732ff8 | by class |
| 0x1f | 0x1f | 0x23 | `FUN_005876e0` | a5q1.cpp, Siege on Harrogath | 0x733308 | 0x733928 |
| 0x20 | 0x20 | 0x24 | `FUN_00588510` | a5q2.cpp, Rescue on Mount Arreat | 0x733940 | 0x734270 |
| 0x21 | 0x21 | 0x25 | `FUN_0058a410` | a5q3.cpp, Prison of Ice | 0x734320 | 0x734304 |
| 0x22 | 0x22 | 0x26 | `FUN_0058bb20` | a5q4.cpp, Betrayal of Harrogath | 0x734ac8 | 0x7350e8 |
| 0x23 | 0x23 | 0x27 | `FUN_0058ce30` | a5q5.cpp, Rite of Passage | 0x735100 | 0x7357e4 |
| 0x24 | 0x24 | 0x28 | `FUN_0058e500` | a5q6.cpp, Eve of Destruction | 0x735800 | 0x735ee4 |

a5q0 isn't in the table: `FUN_0058ea50` is set up with the act's records
(+0xa0 `FUN_00586b50`, +0xcc `LAB_0058e990`, +0xec `FUN_00586c50`).

Chain (+0x10): a5q1 → a5q2 → a5q3 → a5q4 → a5q5 → a5q6. Each +0xf0 opens
its record (0 → 1; a5q6 → 2) unless done; a5q3 passes on from state 5,
a5q4 from state 4.

**Binding** (`FUN_005b1cf0` by MonStats base, `FUN_005a49b0` by
superunique): prisondoor 0x1b2 and act5pow → 0x20; Nihlathak (base 0x20e)
→ 0x22; baalcrab (0x220) → 0x24 (0x2c5 → 0x12, the uber's); Shenk
(superunique 0x2a) → 0x1f, also `FUN_005b24e0(0x1c5, ...)` his guard.

**Log values** are DL at `FUN_00544300` (the record's +0xb). Records
with +0xe8 null (a5q2, a5q5, a5q6) use the default log with done = +0xd 4.
The six per-player callbacks `FUN_00586c80`, `FUN_005879d0`,
`FUN_00588eb0`, `FUN_0058aea0`, `FUN_0058be20` and `FUN_0058d770` select
difficulty from game +0x6d, get player data with `FUN_006221a0`, and test
words 0x23..0x28 with `FUN_0065c310`. A done or closed word (bit 0 or 15)
is skipped unless bit 13 or 14 is set; a pass calls `FUN_00544190` with
record 0x1f..0x24. `tools/emu/quest_log_sends.py` runs all 16 combinations
per callback and checks the record id.

## NPC introductions (a5q0) and the save

The player's intro bits: pcdata +0x60 + difficulty × 4 → a bitfield, bit
by the table at 0x732734 (count) / 0x732738 ({hcIdx, bit}: Larzuk 29,
Anya 30, Malah 31, Nihlathak 32, Qual-Kehk 33, Cain 34; -1 → 0).
`FUN_005723c0` tests, `FUN_00572360` sets. Saved by `FUN_00569490` at
0x2C9: `01 77 34 00` (u16 0x7701, u16 size 0x34), then 3 × 8 bytes of
intros (0x2CD) and 3 × 8 of congratulations (0x2E5).

`FUN_00586b50`: an NPC whose intro isn't heard gets block 1 for one class,
block 2 for another, else 0 — Malah 4 / 1, Nihlathak 6 / 2, Qual-Kehk
5 / 3, Anya and Cain always 0. Hearing any of them sets the bit; Malah's
(20037..20039) also opens a5q1 (state 0 → 1). Malah's "!" till heard.

## Siege on Harrogath (a5q1)

States: 1 open, 2 Larzuk told (20077), 3 the barricades (110..112) or out
of Harrogath, 5 rewarded (20090). Shenk's first think (`FUN_00587900`):
log 2. His death (`FUN_00587330`): players in his room or its near list
(`FUN_00619790`) bits 1 and 13 (`FUN_00587100`), the rest 14; log 3. Marks
(`FUN_00586de0`): state 2 bit 2, state 3 bit 3 (bit 4 with the log at 2).
20090 with bit 1: bits 2..11 cleared, bit 5, state 5, the chain, log 13.
Bit 0 comes with Larzuk's socketing. Log `FUN_00586ce0`: bit 1 / 13 → 3 (4
with bit 5).

The Siege log-send filter `FUN_00586c80` selects the player's quest buffer
by game difficulty. It sends quest 0x1f unless word 0x23 has bit 0 or 15
and has neither bit 13 nor 14. `tools/emu/quest_siege_log.py` checks all 16
bit combinations for all three difficulties with lookup, bit test and sender
hooked; it does not check the helpers or d2d parity.

## Rescue on Mount Arreat (a5q2)

Data: +0x84 told, +0x86..88 cages up, +0x8c cage spots, +0xa4 made, +0xa8
dead, +0xac freed, +0xb0 prisoner ids (3 × 5), +0x108 cage emptied,
+0x10e portal opened, +0x114 gone per cage, +0x120 freed ids.

- Cage (object 473, InitFn 62 `FUN_005886a0`): state 2, log 1, a slot,
  five prisoners (`FUN_00588600`: 25 tries of `FUN_005b2f20(x, y, 0x216, 1,
  5)`, flags 0x3000000).
- Kill (`FUN_00588040`): a door — living prisoners within 15 of it freed;
  a freed prisoner — its cage's gone count; a caged one — dead, and gone.
  Five dead: log 12, the rest bit 14.
- The prisoner's think (Wussie, MonAI 131, `FUN_005ee3c0`): its cage's
  portal open (`FUN_00588d60`): unless one of its cage has gone, ≥ 4 off it
  70 % walks at it (`FUN_005dec80` → `FUN_005deb60`(unit, portal, mode 2,
  stop 0, flags 7): one that can't set off has its think events dropped,
  sight forced (`FUN_005dd230`) and on its seed 70 % wanders 4, else stands
  10), else rand(100) < 10 wanders 4, else stands 10; there it's gone
  (`FUN_00588880`). Else a player within 16 (`FUN_005ddf20`): door broken
  (`FUN_00588e10`) → the portal (`FUN_005888d0`: object 189 at the dead
  door +2, prisoners only); still caged → log 5 (`FUN_00588dd0`) and
  rand(1000) < 100 S->C 0x8a (its client plays wussie_help_me, 0x11ff).
  Stands 25.
  Checked: `tools/emu/wussie_think.py`, `tests/game/test_wussie_think.cpp`.
- The portal's spot (`FUN_005888d0`): the dead door's subtile + 2 on x
  (`FUN_00620870`, then `+2`), in the room near the player's that holds it
  (`FUN_00463740`, 0x5889ef), made there by `FUN_00555230` (0x588a13)
  with no collision test: an object's make (jump table 0x5554e8 entry 2,
  0x5553aa -> `FUN_0054f5d0`) returns the unit whatever stands there.
  `FUN_00555230` checks `FUN_00620290` for null. The latter clears its
  allocation before returning; with a null pool-allocation result injected,
  that clear faults instead of returning null (`units.md`, "Unit allocation").
  Real pool exhaustion is not tested. The subsequent fallback spots are the
  door's own x (0x588a3b) and `FUN_00545340(2, 0x8000, .., 100)`'s free
  spot (0x588a65); their failure-path reachability remains unverified.
- The portal's opener: every cage up and made = dead + freed: ≥ 12 freed
  → log 3, bits 13, 1 and 5 / 6 / 7 (15 / 14 / 12..13); else bit 14. Not
  all: bit 4, log 2.
- Qual-Kehk's 20110: runes r07 / r08 / r09 (3, 2 with bit 6, 1 with 7),
  bit 0. A level change moving the log from 0 clears the record's +0xa8.
- The paid list (record +0x1c): `FUN_00587b00` adds the player
  (`FUN_00545200`) once any rune is given. While bit 1 is clear and the
  player is on it, `FUN_00587d30` gives Qual-Kehk's block 4 (20110 without
  the "!") before every other test (`FUN_005452c0`). `FUN_00588200` takes
  the player off it (`FUN_00545310`) on leaving Harrogath (109), past the
  branch for the Highlands / Plateau, which returns first; the leave hook
  `LAB_00587f20` takes the leaver off it and off data +0, which nothing
  fills. Siege's +0x1c (`FUN_00586e70`) is added to and never read; no
  other Act 5 record is added to (game-calls.tsv: `FUN_00545200` called
  from those two alone), so Prison's and Betrayal's `FUN_005452c0`
  (`FUN_00589b00`, `FUN_0058b2c0`) find no one.

## Prison of Ice (a5q3)

Data: +0x84 Anya (0 frozen, 1 thawed, 2 home), +0x88 Nihlathak's left
town, +0x8c the thaw step, +0x90 drehyaiced made, +0xa4 fana made, +0xac
told, +0xd8 potions out, +0x100 thawing, +0x101 potion heard, +0x102 the
second scroll.

- Markers: 459 (InitFn 66) Anya in town at +0x84 2; 460 (InitFn 67, event
  7 `FUN_0058a500`, 25 frames, again till made) makes fana (558) at its
  spot (`FUN_00555230` ECX 2, EDX 0x22e at 0x58a558: an object's make
  doesn't fail, so the rerun never comes: stubs.md); 461 (InitFn 68) town Nihlathak while +0x88 is 0 (event 7:
  `FUN_00589340` removes him); 462 (InitFn 69, `FUN_0058a6c0`) superunique
  60 (Nihlathak) at +0x88 1.
- `FUN_005459a0(room, x, y, hcIdx, ...)` places a marker's town NPC (461
  via `LAB_0058a610` at 0x58a666; also 0x5891d0, 0x58aab0, 0x58eac0): (+1,
  +1) steps up to 21 till inside the room less its last row and column
  (none: bugs.md #47), `FUN_00545340(size 2, mask 0x100, 100 rings)` there
  (none: the marker's spot), then `FUN_005b2f20` at that spot (retry -1),
  again with retry 5 (0x545a6a). Both fail: 20 tries (count at [ebp-0x10],
  `cmp 0x14` at 0x545b04), each a further (+1, +1) from the last spot made,
  the room near the old one holding it (`FUN_00463740`, 0x545a97; none: the
  marker's room and spot), `FUN_00545340` (2, 0x100, 100) round it (none:
  the marker's spot), `FUN_005b2f20` retry 10 (0x545af2). All 20 fail: one
  at the marker's own spot, retry 15. Made with the last arg set: unit
  +0xc4 |= 0x3000000.
- Anya home (`FUN_005890b0`, run over the monsters by `FUN_00589580`'s
  0x4ea4 case): for the frozen one (class 0x20f) with `FUN_00572dc0` saying
  anyone is listed, `FUN_00573180(FUN_00589070, 0)` resets her talkers
  (S->C 0x5d `{0x21, 0x20}` to each) and her unit stays, +0xe3 unset, so the
  caller drops her inactive record (`FUN_00543140(0x20f, 4)`); with no one
  listed the unit is removed and +0xe3 = 1. d2d: act5.cpp's `anya_home` branch
  (`act5_hide(true)`); the 0x5d leaves her unclickable for that talker (town-npcs.md "Gone"); what
  happens to the unit when her level unloads isn't traced. tests/game/test_quest_talkers.cpp.
- `FUN_005893e0` (into 112 from state 0, into 113 / 114, 20131 heard):
  town Anya removed unless home, town Nihlathak removed, +0x88 = 1. Temple
  (121..124) at state < 5: state 6, Anya home, bit 14 unless 13.
- Fana: InitFn 74 log 2; OperateFn 67 without the potion she says 20131
  (state 4, log 3); with it: taken, state 5, Anya 1, bits 13 and 1, log 5,
  the thaw timer (1 tick at 0x58ad52, `FUN_0058aab0`, returning 0 after its
  first run, so every 2 quest steps: run 1 fana mode 2, run 2 drehyaiced at
  her spot, fana removed, the chain). Bits 13 and 1 are the pourer's
  only; two passes (`FUN_005537d0`): `LAB_00589a50` resends a player
  with bit 13 their quest state, `LAB_00589aa0` gives bit 14 to the rest
  without 0, 1 or 13.
- Malah: 20116 told; 20127 the potion ("ice ") if none out; 20132 with
  bit 1 the scroll ("tr2 ", bit 8; with bit 9 done), Anya home
  (drehyaiced goes, `FUN_005891d0`); again once if lost.
- Anya 20136 with bit 1: a rare class item at the player's level
  (0x735f6c / 0x735efc / 0x735f34 by difficulty, {codes, count} per class,
  rand(count) on the quest seed; not a single player game (+0x6a not 3):
  normal's up to level 45 in Nightmare, 65 in Hell, 0x5898d0), bit 9 (done with 8), bit 10.

- **Anya's walk home**: once thawed, `Q33_AnyaTimerCallback`
  (`FUN_0058a730`) re-arms itself every 25 frames and drives her anim
  mode step by step — Neutral → Walk; while Walk and in Harrogath it
  counts ticks until `bAnyaCanRun` (> 5 ticks) then plays GetHit; while
  Walk elsewhere it waits for `bAnyaReachable`; GetHit → Attack1 — the
  idle/"walking home" animation chain rather than real pathing.
  `Q33_SendQuestStatePacket` (`FUN_00589070`) sends S->C **0x5D**
  quest-state (quest id 0x21, alert 0x20) to a unit's client; it's the
  AI-sub-clear callback fired when the frozen-Anya monster (classId
  0x20f) is killed. `Q33_KillAnyaMonsterTimer` (`FUN_00589540`) is a
  quest timer that finds that same corpse monster by its stored GUID
  (`nAnyaCorpseGUID`) and runs `A5Q3_KillMonsterInstantly` on it — the
  cleanup once the rescued-Anya NPC has taken over from the
  frozen-monster placeholder. **Verified**: `tools/emu/q33_kill_anya_monster_timer.py`
  — the kind 0x21 record from `FUN_00543640`, the unit `FUN_00552f60(record +4, 1,
  data +0x9c)` finds, then `FUN_00589340` with that unit in `ESI` and the record in `EDI`.

The coordinate getter `FUN_0058a7d0` looks up record 0x21 and copies data
+0xb8 / +0xbc to its output only when the record exists, +9 and data +0xb2
are nonzero, and data +0xae is zero; otherwise it returns 0 and leaves the
output untouched. `tools/emu/quest_prison_position.py` checks 54 gate cases
with lookup hooked. The meaning of those coordinates is not established here.

## Betrayal of Harrogath (a5q4)

States: 1 open, 2 Anya told (20137), 3 out of Harrogath, 4 Nihlathak dead,
5 rewarded (20148). Anya's talk closing with +0x87 (told, or a join at bit
2 / 3) opens her red portal (`FUN_0058af90`: object 60 at her +10, +5 to
level 121); marker 459's event 7 retries it. Nihlathak's death
(`FUN_0058b7a0`): his room's players with a5q3 done or due bits 1 and 13,
the rest 14; state 4; the log 4 eight ticks on (`FUN_0058b770`). 20148:
bit 4 (her personalizing then due; bit 0 with it).

The portal retry `FUN_0058b940` looks up record 0x22. If it exists and
its data +0x87 is nonzero, it attempts `FUN_0058af90`; when the low return
byte is zero it schedules event 7 for the supplied unit at game frame +12.
`tools/emu/quest_betrayal_retry.py` checks 48 combinations with lookup,
portal attempt and scheduler hooked; it does not test their internals.

A player who joins with the quest shut (`FUN_0058b990`: record +9 clear,
state 5 at 0x58b9a1) and without level 0x7b's waypoint (Halls of Pain:
`FUN_00660e00`, then `FUN_00660e50` on the player-data buffer at +0x1c by
difficulty) sets data +0x89 (0x58b9de). Anya's think (Npc AI
`FUN_005e7130`, class 0x200) calls `FUN_0058bc80` each time: with +0x89
and her room in act 5 it opens her portal again at her +10, +5, clearing
+0x89 once made; it doesn't look at +0x88. So a player who finished the
quest but never took the Halls of Pain waypoint finds her portal open
again. d2d: `BetrayalQuest::portal_again`, `World::act5_update`.

## Rite of Passage (a5q5)

Data: +0 won, +1 told, +0xc players dead on the Summit, +0x10 / +0x11
heard / awake, +0x14..1c statues, +0x20 Ancients, +0x30 statue modes,
+0x3c dead flags, +0x40 made, +0x44 alive, +0x48 fighting, +0x4a stairs
open, +0x4c altar mode.

- Qual-Kehk 20153: state 2, log 1. Into 120: log 2, state 3; out of town
  at 2: state 3. Marks only for a player of level (difficulty + 1) × 20.
- Altar (546, OperateFn 65): at mode 0 the Ancients speak (20002), state
  2, log 3, mode 1. Heard: statues to mode 3, event 7 20 frames on
  (`FUN_0058c0e0`: each its Ancient — 475 → 0x2b, 474 → 0x2d, 476 → 0x2c —
  via `FUN_00545c30`, statue mode 4); awake. Per statue (its event 7):
  skipped once it's in mode 4 or three are made (+0x40); a portal open
  (+0xc > 0) puts it back instead (`FUN_0058c000`); `FUN_00545c30` null
  (no room near holding the statue's spot, `FUN_00463740`, or the
  superunique's make `FUN_0054e600` failing) queues that statue's event 7
  again 10 frames on (`FUN_005417d0(7, frame + 10)`), so it retries till
  made.
- The Ancients sleep (their AI, `FUN_0058cf90`) till awake. A town
  portal opened on the Summit (the Town Portal skill's `FUN_005be290` →
  `FUN_0058cf00`, each end) counts in (data +0xc), turns heard and awake
  off and puts it back (`FUN_0058c000`); one closing (`FUN_0058cf50`, from
  `FUN_00535430` and `FUN_00584870`) counts out, the last waking them if
  heard. No Ancient's death counts while one is open. A player's death
  there (`FUN_00580ec0` → `FUN_005350f0` → `FUN_0058d560`), awake and no
  portal open, puts it back when no other live player is on the Summit
  (`LAB_0058d510`).
- Each dead (`FUN_0058c9a0`); the last: won; killer and the Summit's
  players of the level bits 0 and 13 and experience (`FUN_0058c5c0`: 1.4M
  / 20M / 40M, at most the next level's span; not `FUN_0057e510`: each
  step to the level's end, stat 30, sets stat 13 to it and lastexp (29) to
  the step's need and calls the level-up `FUN_00570880` (its sound event 2),
  a smaller rest is added with no lastexp; no event 0xc;
  `tools/emu/rite_exp.py`), the rest 14; state 5, log
  13, object 561 at its fall (OperateFn 69: 20169, bit 4), the chain.
- Stairs (547, OperateFn 66): bit 0 or 1, and won here (or the record
  shut); mode 0 opens, mode 2 leads to 128.
- Town congratulations: bits 5..9 (20167 / 20165 / 20166 / 20168 / 20164).

- **Arming the arena** (`Q35_PrepareAncientsForBattle`, `FUN_0058bf40`):
  finds the three altar statues by their stored GUIDs
  (`anStatueObjectGUID`), clears each statue's room portal flag, fires
  their shatter animation (mode 3) 20 frames out, zeroes their mode
  field and `nSpawnedAncientCount` / `nAncientsAlive`; returns 0 (no
  battle) if any statue is missing. Called from
  `Q35_ResetAncientsArena` — this is the reset path the existing "Heard"
  bullet above only names in passing.
- **Finding a live Ancient** (`Q35_FindAncientByClassId`,
  `FUN_0058d030`): walks the tracked GUID list (`anAncientMonsterGUID`,
  up to `nSpawnedAncientCount`) for a live monster of the given
  classId — the Ancient monster classes (Talic 0x21c / Madawc 0x21d /
  Korlic 0x21e, `monsters.md`), not the statue object classIds
  (0x1da/0x1db/0x1dc) used below to pick which one to spawn.
- **Killing and removing one** (`Q35_KillAndRemoveAncient`,
  `FUN_0058bec0`, **frontier**): finds the Ancient by GUID, clears its
  uninterruptable state if set, runs its `Dead` skill and lifecycle
  transition, then deletes it from the room's DRLG allocation and
  removes its collision/room links. Used by the arena reset
  (`Q35_ResetAncientsArena`, the caller `get_xrefs` shows) to clear a
  still-alive Ancient before respawning the fight.
- **The altar statues themselves** (`Q35_SetStatueAnimMode`,
  `FUN_0058d0c0`, called by each statue's own InitFn below): applies
  the saved per-statue mode — classId 0x1da (Korlic) from
  `anStatueMode[1]`, 0x1db (Talic) from `anStatueMode[0]`, 0x1dc
  (Madawc) from `anStatueMode[2]`. `Objects_InitFn65_AncientStatue2`
  (`FUN_0058d110`, slot 0), `Objects_InitFn63_AncientStatue3`
  (`FUN_0058d150`, slot 1) and `Objects_InitFn64_AncientStatue1`
  (`FUN_0058d190`, slot 2) each record their own object's GUID into
  `anStatueObjectGUID[n]` and call `Q35_SetStatueAnimMode`; a
  `pInitArg->pObject == NULL` writes `-1` into that slot instead of
  skipping it. `Objects_InitFn72_AncientsAltar` (`FUN_0058d240`)
  records the altar object's own GUID (`nAltarGUID`) and applies
  `nAltarObjectMode` the same way. None write a `QuestRecord` bit.

The object initialization helper `FUN_0058d280` looks up record 0x23; if
present it sets the supplied object's mode to 2 when data +0x4a is nonzero,
or 0 otherwise. With no record it does nothing. `tools/emu/quest_rite_object.py`
checks ten cases with lookup and mode setting hooked; the object identity and
those helpers are not established by this check.

## Eve of Destruction (a5q6)

- Chain: state 2, log 1. Out of town at 2: state 3, log 1. Into 131+:
  log 2.
- BaalThrone (MonAI 134, `FUN_005ef320`): +0x14 waves, +0x18 flags, +0x1c
  next frame. No other monster within 64: flag 1 → the next wave
  (`FUN_005ef210`: skill 286 in S3 at y + 13, superunique 61..65 via
  0x6e3528 / [0x744304]+0xae0 — `FUN_00586b30`/`TXT_SuperUniquesHardcoded_GetSuperUniqueIndex(idx)`:
  `(u16)aTxtSuperUniquesHardcoded[idx]` under the table's own bound 0x42,
  else the sentinel 0xffffffff; 100 frames), or after five baalcrabstairs
  (0x22f, `FUN_00574370`); flag 1 unset → skill 285 in S3, 250 frames,
  unit event 0x10 (his Taunt), after S->C 0xa4 (`FUN_00571c00`) with the
  next wave's class (superunique +4; then 0x17 after class 0x3e, 0x17d
  after 0x69): the client loads its art. Others within 64: Skill1
  (Decrepify) in Sk1mode at the target unless he's in its aurastate
  (+0x80) or the target in its auratargetstate (+0x82), on seed(100) <
  aip1 (`LAB_005ef4fc`); else stands 10.
- BaalToStairs (MonAI 138, `FUN_005ef620`): object 563 within 25 inclusive
  (`FUN_005ef5e0`: `tools/emu/ai_baal_portal_probe.py`, traced against
  stock 1.14d), walked at; within aip1 gone in (`FUN_0058e600`: +0x86, log 3).
- BaalTaunt (MonAI 136, `FUN_005ef710`; monster 545, a MonPreset of act 5):
  a target in mode 1 (a player or monster standing) counts up +0x14; past
  aip2 (10) it's 0 again and Skill1 Baal Taunt (284) goes at it in A1
  (`FUN_005dead0(4, 0x11c)`). Not standing: +0x14 back to 0. Then past aip3
  (20) it warps to the target (`FUN_00554ea0`, then stands 25), past aip1 (3)
  walks straight at it (`FUN_005deca0`), else stands 25. Proven:
  `tools/emu/baal_taunt.py` (600 runs, `tests/baal_taunt_cases.inc`).
- Baal Taunt (srvdo 28) stands baal taunt control (546) at the target. Its
  do 34 (`FUN_005b04a0`): from frame Param1 (25), each frame rand(2) picks
  SubMissile1 (lightning control, delay Param2 3) or SubMissile2 (poison
  control, Param3 45), laid when its age divides by that delay; Range 75.
  The controls hit as they're laid (0x5b0620) and again a frame on, as their
  Range (1) ends (missile-do-34.md): hit 58
  (`FUN_005acdf0`): baal taunt lightning at a random subtile within sHitPar1
  (10), or hit 59 (`FUN_005acf20` → `FUN_005a9370`): baal taunt poison the
  8 even ways of 0x6e2510 / 0x6e24d0 at Param1 << 7 and the odd ones at
  Param2 << 7 (`FUN_0059fa30` flags 0x17: that velocity as is, × 75 / 100).
- Object 563 (OperateFn 70): on 131 with +0x86 to 132; else to 131.
- **Sending the quest-special packet to everyone**
  (`Q36_SendQuestSpecialPacketCallback`, `FUN_0058e180`): a thin
  per-player `IteratePlayerOrMonsterUnits` wrapper around
  `Q36_SendQuestSpecialPacket` (S->C 0x50), used wherever this quest
  needs to push its special state to every player at once rather than
  one.
- **Two Worldstone-area objects**: `Objects_InitFn75_BaalsPortal`
  (`FUN_0058e670`) tags its object with the quest's own barricade-coord
  field (`nField_0x94`) then sets that field to 2, a one-shot init
  guard; `Objects_InitFn77_LastPortal` (`FUN_0058e710`) does the same
  with `nField_0x9C`, which pairs with object 565's OperateFn 72 ("The
  last portal" below) — that handler only runs once this field reads
  2, i.e. once its own InitFn has placed the portal.
- Baal's death (`FUN_0058df20`): log 4; the Chamber's players without bits
  0 / 1 bits 13 and 0 and the next difficulty (`FUN_0058dd30`), the rest
  14; gold for the killer; state 5; missile 625 (baalfx control, 650
  frames; its end `FUN_005ad970` → `FUN_0058e920`: Tyrael 0x209 at −5, −5).
- Tyrael's talk closed (once): object 565 by each Chamber player
  (OperateFn 72: with bit 13, Harrogath, the save, cinematic 7, bit 10:
  "The last portal" below).
- Join with it done: bit 10 and the next difficulty.

## Larzuk's sockets and Anya's name

Both are Charsi's imbue (C->S 0x38 kind 0, `FUN_00579d60`) at another NPC;
the client's menu table 0x7253e0 adds the entry with handler 0x4b35b0 (the
item panel) while the reward is due:

- Larzuk (0x1ff, quest 0x23 bit 1; `0x4b3730`: slot 2 = 0x58dc "add
  sockets"): `FUN_0062c770` (not gold, no item flag 0x1000, not a quest item
  but Wirt's leg, not broken (0x100), no socket children (`FUN_0062a270`),
  not socketed (0x800), `FUN_0062bc20` > 0, stat 194 none) — sockets: normal / superior /
  low the most (`FUN_0062bc20`: min(gemsockets, MaxSock1 / 25 / 40 by item
  level <= 25 / <= 40 / above)), magic 1 + rand(min(most, 2)) on the item's
  seed, set / rare / unique / crafted 1; `FUN_0062bcb0` caps at the grid
  and 6. `FUN_005877c0`: bit 0, bit 1 off.
- Anya (0x200, quest 0x26 bit 1; `0x4b3760`: slot 3 = 0x58dd
  "personalize"): `FUN_0062c6a0` (not gold, no item flag 0x1000, types 5..7 quivers and ears,
  not broken or personalized, not compact-save (Items +0x143), nameable
  (+0x145)) — flag 0x1000000 and the player's name. `FUN_0058bc00`: bit 0,
  bit 1 off.

## The Ancients' deaths and the statues' return

`FUN_0058c9a0` (a dead unit bound to 0x23), while the Ancients are heard
(+0x10), awake (+0x11) and no player has died on the Summit (+0xc 0):

- The first time, the return timer (+4; `FUN_00543f10(record,
  FUN_0058bd50, 2)`: every 2 frames till it returns true).
- By class: 0x21d marks +0x3c (statue id +0x14), 0x21e +0x3d (+0x18),
  0x21c +0x3e (+0x1c), each its own statue (474 / 475 / 476 hold 0x2d /
  0x2b / 0x2c, SuperUniques' ancientbarb3 / 1 / 2).
- Its death missile (`FUN_0058c8d0`, `FUN_0059fa30` flags 0x420):
  missile 541 "ancient death center" from the dead Ancient at its
  statue's spot, level 1, the statue as its target unit (`FUN_0064a710`).
  Flag 0x400 makes its range the frames to get there. It has no cel; its
  light is red (2), and the client's do 55 (`FUN_004d8260`, the table
  0x72a398 + 4 x n) makes an "ancient death cloud" (542, its TravelSound
  `quest_ancients_cloud`) every third frame: from a subtile -1..0 off it
  each way (two `& 1` draws), sent at that start's -10..9 off (two `% 20`
  draws, taken first), flags 0x21.
- Then the count (+0x44) and the win as above.

The timer (`FUN_0058bd50`): with +0xc 0 and +0x11, each marked statue goes
to mode 1 (`FUN_00624690`) with its event 1 at FrameCnt1 frames (mode 2),
its mark cleared and +0x30 2. A statue not found keeps the timer going.
Otherwise +4 is cleared and the timer ends.

A player's death on the Summit (`FUN_0058cf00`, the record not won): +0xc
goes up by one, +0x10 / +0x11 are cleared, and `FUN_0058c000` runs: the
Ancients still made are removed, the marks cleared, the statues and the
altar back to mode 0.

## Baal's death: the gold and the save

`FUN_0058df20`, with a killer (`param[3]`): `bVar2` is the killer's
quest 0x28 bit 0 *before* the shares. The shares are `FUN_0058dea0` (in
the Chamber 0x84 without bits 0 / 1: `FUN_0058dd30`, bits 13 and 0, the
next difficulty, +0x88 += 1), `LAB_0058dd90` (bit 13 and a party:
`FUN_0058dc60` gives the party's act-5 players bits 0 and 13),
`LAB_0058dde0` (not done: bit 14, `FUN_00545920`) and `FUN_0058de30` (bit
13: S->C 0x5d {0x24, 2}, interact cleared — verified
`tools/emu/quest_a5_bit13_packet.py --mutation-check`, 2026-12-30). For a
first killer, +0x88 gold
piles at Baal (`FUN_0055b030`), each `FUN_004bc500(quest seed, 1500 + 6000
x difficulty, min(3000 + 6000 x difficulty, 0xffff))`. Then the game is
saved (`FUN_0052e2a0`, every player) and the state is 5. Missile 625 comes
after all that.

## Baal Corpse Explode (skill 285)

Srvdo 141 (`FUN_005d2e80`): an area search (`FUN_0056dcc0`, flags 0x3002,
radius Param5 + (level - 1) x Param6 = 40) calls `FUN_005d2e50` on each
corpse: `FUN_005c50b0(285, level)`, which is Corpse Explosion's
`FUN_005c4df0`. The callback itself (traced, tools/emu/baal_corpse_explode_unit.py):
it saves the caller's ECX and EDX, first pushes the corpse word and EDX into
the target/owner setter `FUN_00620c10`, then pushes the second stack word and
`0x11d` (285) with the saved registers into `FUN_005c50b0`, returning that
callee's answer; its third stack word goes unread (`ret 0xc`). That takes
its damage from calc1..calc2, and row 285 has neither, so the blast does
nothing (bugs.md #27). The corpses are spent.
The area is the unit finder's (`FUN_0065a950` / `FUN_0065ac70`, each unit
through `FUN_0065aa40`): the near rooms (every one passes, bugs.md #23), then
a unit whose subtile is within the radius of the caster's (dx² + dy² ≤ 40²);
flag 2 takes monsters, 0x1000 only those in mode 0xc (DD), so a corpse still
in DT isn't one. It runs at the S3 cast's srvdo, not as the think starts it.

## Baal Taunt's sound

Cltstfunc 46 (`FUN_004f0160`, the table 0x727a90): at the cast's start it
plays the skill's prgsound (+0x10e, `monster_baal_taunt_1`) on the caster
(`FUN_004b9a00`), then the client missile.

## The last portal (OperateFn 72, `FUN_0058e740`)

It needs the record's +0x9c 2 and the player's bit 13 (else unit event
0x13, the class's "I can't", 0x58e80e -> `FUN_00553380`). Then the player goes to Harrogath
(`FUN_0053aec0(0x6d, 0)`), the game is saved (`FUN_0052e2a0`), and if
the client isn't busy (`FUN_00535060`): the interact is cleared
(`FUN_00554190`), client +0x4c = 1 (busy), and S->C 0x61 {7}
(`FUN_0053d940`): the client's cinematic 7, D2X_OUT. Then bit 10. The
0x39b here is an assert line (`FUN_005531c0(unit, file, line)` gets the
client), not a cinematic. The client's 0x61 handler is `FUN_0045e660`
(table 0x7114d0). What it sends back to clear +0x4c isn't traced.

Tyrael comes after every Baal kill: Baal's death hook (`FUN_0058df20`)
makes missile 625 (whose end, `FUN_0058e920`, brings Tyrael) outside its
+9 test, and his talk's hook (`LAB_0058d870`) opens the portal on +0x98
alone. Only bit 13 makes it work, and a game takes the save's bits
without 13 (`quest_bits_loaded`), so only the game of the first clear
can use it.

Cinematic 7 on the client (`FUN_00482ef0`, 0x482fe7): it looks for
`d2game.dll` (the string at 0x6d91d8) in the install path
(`FUN_00406ba0`, `CreateFileA` at 0x483055). Found, it plays D2X_OUT in
the game (0x48307f on); a clean 1.14d has none, so it plays nothing
(`FUN_0044d530(0)` at 0x48306b, bugs.md #162). Either way it ends at
0x4832b7: `FUN_0044d530(0)` (`DAT_007a0628` 0), `DAT_007bc9d4` 0,
`FUN_0044d510` (`DAT_007a062c` 1) and `FUN_0044dd60`: C->S 0x69
(`FUN_00477ee0`, the leave) and the leave flag `DAT_007a0620`. The leave
(`FUN_0044f360`) plays no cinematic then (that needs `DAT_007a0628`,
0x44f67a); with `DAT_007a062c` it puts `DAT_007a060c` (the difficulty)
x 4 + 5 into bits 8..12 of the character's screen word +0x1ef and,
unless those bits were already 8 or 12 in a Normal game or 12 in
Nightmare, opens the endgame screen at 800x600 (`FUN_0044ba20(2)`, step
`FUN_0044e770` at 0x44f72b): endgame2's layout (quests-act4.md), then the
main menu.

## InitFns 66..70

- 66 (`FUN_0058eac0`, 459 "Drehya Start In Town"): it keeps the marker's
  id and spot (+0xe4..+0xec). With +0x84 2: the chain check
  (`FUN_00589160`), then Anya (0x200) within 1 of it once (+0x91, +0x94).
  With +0x87 (told) it sets its event 7 twelve frames on (her portal again).
- 67 (`FUN_0058a5b0`, 460 "Drehya Start Outside Town"): keeps its id
  (+0xf8); fana not made: event 7 at 25 frames.
- 69 (`FUN_0058a6c0`, 462 "Nihlathak Start Outside Town"): with +0x88 1
  and not made (+0x92), superunique 60 at its spot (`FUN_0054e600`).
- 71 (`FUN_00587840`, 543 "Larzuk Start", quest record 0x1f): with the
  record's byte +0x15 clear, `FUN_00545340(2, 0x100, 100)` from the marker's
  spot in the marker's room (none: no Larzuk); then `FUN_005b2f20` ONCE, in the
  room that search handed out (not the marker's), class 0x1ff, mode 1, radius 5,
  flags 0: radius 5 walks rings 3..15, so the spot itself is not tried first
  (`FUN_005459a0`'s Nihlathak does try -1 first). Made: +0x15 = 1, +0x10 = his
  unit id, unit flags |= 0x3000000, and once (+0x17) `FUN_00666120` for the
  record's list (+0 non-null, its +4 non-null). d2d: `rules::larzuk_marker`,
  `ObjectRooms::marker_make` (the handed room's bounds and seed, `hand_room`);
  the room is looked up by `FUN_00463740` (own bounds, then the near list, which holds
  neighbour levels' rooms): d2d's `near_room_holder` (gamedata.cpp) answers it with the
  room's level and index, in act subtiles (`test_near_holder_level`). `FUN_005b2a00` takes that
  room (its `param_1[1]`, `local_8`) for its seed (+0x6c, +0x70) and for `FUN_0064d9b0`,
  `FUN_005fd350` and `FUN_00555230`; only the water path (spawnCol 1) re-looks it up
  after `FUN_005b2700` (`FUN_00463740` called with the spot's y, its result becomes the room; its register arguments are not read in the decompile).
  `FUN_00555230` keeps no list by level: its record comes from `FUN_00620290` on its fifth
  argument's +0x1c, with the act of the room's level id (`FUN_0061a1b0`, `FUN_006427f0`). Its
  type's jump (table 0x5554e8; type 1 at 0x555393) runs `FUN_00574250` with EDX the room
  (`[ebp+0x14]`), and with flag 1 `FUN_00554850` (0x55545d) puts the unit in that room:
  the act of the room's level again, then for a monster `d2d_unit_path_make(+0x1c, room,
  x, y, unit)`. `FUN_00574250` takes the unit's look from `FUN_00547bc0` (0x5742dc: ECX the
  region table at its ECX +0xf0, EDX the room), which indexes the table by the room's level
  id (`FUN_0061a1b0`): a spot in a neighbour level's room makes the NPC that level's, with
  its region. d2d: `near_holder` hands a neighbour's room (`NearHolder`), and
  `marker_make_away` makes him with that level's `ObjectRooms` (its grid and stamps, the
  room's seed from `room_seeds`, the spot shifted by the two levels' world offsets, its
  region written back to `Spawning::regions`) into that `Level::npcs`, in its subtiles
  (`test_marker_neighbour`, two made-up levels).
  `tools/emu/larzuk_init.py`, `test_larzuk_marker`. `Spawning::marker_records`
  keeps +0x15 for the game rather than the level. Not kept: +0x10, and the
  +0x17 list call. That call's `FUN_00666120` copies the dword at its ECX
  source into its EDX destination, clears the source, and returns the copied
  dword; Larzuk calls it only after the list and its first node's +4 are non-null.
- 70 (`LAB_00587830`, 542 "Larzuk Greeting"): an empty function
  (stubs.md).

## In d2d

- `World::act5_kill` (world/quests/act5.cpp): the death missile (visual
  only, `Missile::sub` the cloud), `RiteQuest::ancient_fell` /
  `statues_back`, `World::rite_update`'s timer; Baal's gold and
  `World::save_due`.
- The clouds: `missiles_update`'s client do 55 (ai.hpp).
- Corpse Explode: the BaalThrone think (ai/act5.cpp) spends the corpses.
- Baal Taunt's sound: `Fight::monster_sounds` (cltstfunc 46).
- The last portal: the taker's `movie` 7 (not busy, FUN_00535060; busy:
  home without it or bit 10) -> main.cpp (`World::take_movie`). The lead
  saves and leaves the game (marking `d2xout` seen), plays D2X_OUT, then
  `Screen::Endgame` in endgame2's layout. A local co-op partner's D2X_OUT
  plays on the shared screen and they alone leave (`coop_ending`; no
  endgame screen, d2d's call). A host's 0x61 goes the same way
  (netgame.cpp). A LAN joiner's is left pending by the World and sent by the
  LAN host as its `Movie` frame (`Host::send_movie`, FUN_0053d940's message);
  the joiner plays it, leaves and gets the endgame screen.
  Without bit 13 the portal plays `Fight::impossible`. The screen's skip
  for a character already titled past the game's difficulty isn't kept:
  the portal needs this game's first clear.
- Not yet: Baal Taunt's missiles draw on the update's rng, not the
  missile's seed; the death missile's distance is the straight line
  (`FUN_006417f0` not traced); the record's +0xc isn't kept.
