# DS1 objects → NPCs and objects — game.exe 1.14d

A DS1's object list is `{type, id, x, y, flags}` with x/y in subtiles
(5 per cell). Type 1 = monster/NPC, type 2 = object.

## Type 1 (NPCs)

`id` indexes the act's rows of **MonPreset.txt** (`Act`, `Place`). `Place`
is a **MonStats2.txt** `Id` (layers `HD..S8`, per-layer component
`HDv..S8v` — comma lists, first is the default — and `BaseW`). The monster
token (`Code`, the folder under `data\global\monsters\`) is in MonStats.txt
at the same row index (both tables are hcIdx-ordered). Act 1 town:
0 gheed GH, 2 akara PS, 3 chicken CK, 4 rogue1 RG, 5 kashya RC,
7 warriv1 WA, 8 charsi CI, 13 cow CW. MonPreset/MonStats2 only exist in
the 1.14d patch data (installer layer, see mpq-archives.md).

## Type 2 (objects)

`id` → objects.txt `Id` through a table compiled into game.exe:
`u32 table[5][150]` at `0x748ad8` (act-major, 600 bytes per act),
read by `FUN_006658e0(act, id)`; `FUN_00665860(act)` counts an act's
entries up to the first 0 (act 1: 113, act 2: 135, act 3: 116, act 4: 66,
act 5: 150). Embedded as `components/drlg/obj_preset.hpp`.

objects.txt then gives `Token` (folder under `data\global\objects\`),
layer flags `HD..S8`, and per mode (`Mode0..7` = NU OP ON S1..S5) its
frame counts, deltas and light radius. Composite files:
`objects\<tok>\COF\<tok><mode>HTH.cof`, layers `<tok><LY>LIT<mode>HTH.dcc`.

Act 1 town: 1 → 37 torch `TO` (ON), 2 → 39 camp fire `RB` (ON),
3/4 → 35/36 flags `N1`/`N2`, 33 → 78 `TA`, 52 → 119 waypoint `wp` (ON),
102 → 267 stash `b6`, 110 → 385 `ss`.

Start mode in d2d: ON when the object has a light in ON (`Mode2` and
`Lit2`), else NU. D2 really sets it in the object's `InitFn`.

## Shrines and chests

**The seed.** Every InitFn draws from the game's object seed: the
dispatcher (`FUN_0054f5d0`, table 0x731bc0 by objects.txt InitFn) hands
them `{game, unit, room, FUN_00546fa0()'s rng, objects record, ...}`.
That rng is objrgn.cpp's (`FUN_00546c60`, game +0x10f0), seeded at game
start with `{the game seed's second step, 666}`; the first made the
monster regions (monsters.md). One for the game, drawn as objects come up.
After the InitFn, a PreOperate object (record +0x13d) draws `rand(14)`
and starts in mode 2 (ON, already opened) on 0, unless the unit's flag
0x80 is set (not traced).

**Which shrine** (InitFn 1, `FUN_0054f9d0`): objects.txt Parm0 (+0x178).

- 0: any Shrines.txt row, `1 + rand(count - 1)`.
- 1: a health shrine (effectclass 2); 2: mana (3).
- else: one step, `% 10 == 0` magic (1), else a boost (4).

A class picks `rand(n)` of its rows in row order (`FUN_0054f770`, lists from
`FUN_00546c60`). Both paths re-roll (8 tries at most) while the level id is under
the row's LevelMin. Then 5 → 3, 4 → 2 (the exchanges are never placed) and
16 → 18 (Enirhs becomes a gem shrine).

**Operating a shrine** (OperateFn 2, `FUN_00583c70`), only with
objdata +0xc 0 and mode 0: mode 1 (`FUN_00624690`); its message overhead
(`wsprintf("%d", 0xe63 + row)` to `FUN_00661110`, kept at object +0xa4:
string 3683 + row, ShrMsgN, for 4 x 8 + 125 = 157 frames; timer 6 at +300);
then the effect table at 0x6e1850 by Code, 12 bytes a row {function, stat,
state}; then, with a Reset (row +0x10), timer 5 at frame + Reset x 1200 + 1
(48 s units, not minutes); timer 1 the OP animation (FrameCnt1 >> 8 + 1).

| Code | Function | stat, state | Does |
|---|---|---|---|
| 1..3 | 0x5828e0 / 0x582860 / 0x5828a0 | | life and / or mana set to max (an over-max life comes down) |
| 4, 5 | 0x582940 / 0x5829a0 | | Arg0 % of one to Arg1 % on the other |
| 6, 8..11, 13, 15 | 0x583b30 | 0xab/0x80, 0x27/0x83, 0x2b/0x84, 0x29/0x82, 0x2d/0x85, 0x1b/0x87, 0x55/0x89 | Arg0 on its stat (`FUN_00583840`) for Duration frames: 171 armor %, 39/43/41/45 resists, 27 mana regen %, 85 exp % |
| 7 | 0x5839b0 | -1/0x81 | Arg1 damagepercent (25), Arg0 % of the attack rating (`FUN_00583740`) as tohit (19) |
| 12 | 0x583bf0 | 0xb/0x86 | the state alone: `FUN_00644150` gives 2 with state 0x86, added to every skill with item_allskills (`FUN_00644180`); Arg0 unused |
| 14 | 0x583a70 | 0xa2/0x88 | stamina to max, then 10 = 2 x value, 28 = 1000; its end (`FUN_00583a40`) stamina to max again |
| 16..22 | 0x582a00 .. 0x583410 | | magic shrines |

A booster's state goes on through `FUN_00582800` -> `FUN_0056e970` (skill
shrine `FUN_00583bf0` calls `FUN_0056e970` directly with callback
`FUN_00583bd0`): the shrine states 128..137 are States.txt curse = 1, so
`FUN_0056e970` checks curse resistance (stat 109: `>= 100` refuses the
state before touching any existing 0x20 list; positive values below 100
shorten its duration by `FUN_00483360`, while negative values lengthen
it) and first removes any state list flagged 0x20
(`FUN_00625760` -> `FUN_006277e0` -> `FUN_006269f0`, invoking its removal
callback, e.g. `FUN_00583a40` refilling stamina when a stamina shrine is
evicted by another shrine or a monster curse), so a booster shrine and a
monster curse are mutually exclusive on the player; the same state again
only moves its expiry (and `FUN_006270b0` sets, not adds, its stats). For
a stamina shrine (`FUN_00583a70`), the initial stamina refill at `0x583ac9`
runs before `FUN_00582800`, so stamina still fills even when curse
resistance `>= 100` refuses the boost state. Verified by
`tools/emu/shrine_curse_slot.py` (`--mutation-check`).

The client (table 0x6da8c0, 20-byte rows {fnA, fnB, overlay, overlay,
sound}, by Code): object event 0x15 (`FUN_004bd6d0` from `FUN_00480c10`)
plays the row's Sounds.txt sound (`FUN_004bd550` / `FUN_004bd5c0`, which
also runs fnB): refill 1, 2; recharge 3, 13, 14; exchange 4, 5; armorboost,
combatboost, resistfire, resistcold, resistlightning, resistpoison, skill,
experience 6..12, 15; ofenirhs 16; portal 17 and 20; gemupgrade 18; storm
19; exploding 21; poison 22. fnA `FUN_004bd4a0` (codes 6..15) puts the
shrine object's own icon overlays (Overlay.txt 0x3b..0x44 and a shimmer,
0x39 / 0x3a) on it at init (`FUN_004bd6b0`) and event 3. The player's look
is the state's (overlay1 shrine_*, overlay2 shrine_shimmer00 / 01).

fnB runs as `fnB(ECX object, EDX the player the event names,
FUN_00463990(id, 0); the stack argument the object's data)`. Three
rows make client missiles (`FUN_004cd540`, a zeroed 0x5c-byte block),
each at the level stat (12) of that player / 5, clamped 1..8, at the
object's spot (`FUN_006488c0` / `FUN_00648900`, or the static path's
`+0xc` / `+0x10` for types 2, 4 and 5):

- storm 19, `FUN_004bd0c0`: 16 of Missiles.txt row 62 (fireball),
  flags 3, owner the player, offsets x and y each from 5, −10, 15, −20.
- exploding 21, `FUN_004bd220`: 6 of row 45 (explosivepotion), flags
  0x520, owner the player, the object as `[2]`, `[9]` = 1, targets the
  spot + (−6, 6), (−6, −6), (0, 6), (0, −6), (6, 6), (6, −6).
- poison 22, `FUN_004bd360`: the same with row 48 (chokinggaspoition).

**The combat shrine's rating** (`FUN_005839b0` -> `FUN_00583840` with
stat 0x13 -> `FUN_00583740`), not the panel's: `FUN_00622560` (tohit +
(dexterity - 7) x 5 + the class's ToHitFactor, CharStats +0x3c), 0 when the
weapon in hand (`FUN_0063bef0`) is a throwing potion (ItemTypes row 0x26);
plus that times (the weapon's mastery for Attack, `FUN_00645830`, + stat
0x77 + Attack's ToHit, 0) / 100; plus the ToHitFactor **again** (0x583823;
bugs.md #145). The boost's tohit is Arg0 % of that. The exchanges move
life in whole points (`FUN_00582940`: stat 6 >> 8) and mana in 256ths
(`FUN_005829a0`). `tools/emu/shrine_stats.py` runs all three on 2,000 cases
(2026-11-30); `tests/test_shrine_stats.cpp` checks d2d on the same.

d2d: `rules::shrine_boost` / `shrine_rating` / `shrine_recharge` / `shrine_sound` /
`shrine_state` / `shrine_reset_frames` (shrines.hpp), `World::operate` and
its frame (the state's end, the reset, `UnitState::says`), the state's
overlays through `player_states`, the message drawn in ingame.cpp.
ponytail: the timer 5 / 6 handlers aren't traced (5 taken as the reset);
stat 162 (skill_staminapercent, 0 without the skill) left out; the shrine
object's icon overlays (fnA) not drawn. The overhead box: chat.md
"Drawing an overhead message".

**Chest init** (InitFn 3, `FUN_0054fcb0`), stored in
the object's flag byte:

- First the trap (`FUN_0054fbb0`, also InitFn 2): `rand(100) < MonLvl1 / 8
  + 5` gives a trap type `1..8` (`FUN_004bc500`), in the low 7 bits.
- Then, when objects.txt Lockable (+0x171) is set, `rand(100) < MonLvl1 / 2
  + 8` locks it (0x80). One more seed step.
- MonLvl1 is Levels +0x10, the classic normal column, on every difficulty.

**Opening** (OperateFn 4, `FUN_00585f60`):

- Locked: the player needs a key (`FUN_0055f140`: an inventory item of type
  key; one off its quantity, 0x46, or the key goes). Without one nothing
  opens. A locked chest drops **two** rounds. d2d plays `item_key_used` when
  it consumes the key for the successful open.
- `rand(100) > 24`, or locked, or the flag behind `FUN_005540d0`: it drops.
  So an unlocked chest is empty one time in four. With that flag and
  nothing dropped, up to 10 more tries.
- objects.txt 397 has its own tiered table (gold, potions); not in act 1's
  levels. The rounds, 397's table, the other containers and the stands:
  drops.md ("Chests", "Stands"), all emulator-checked (`drops.py objects`,
  `drops.py stands`).
- Then the trap is armed (`FUN_00582510`). Trap 8 first checks its
  monster (below); a flying scimitar in act 1 means no trap at all.
  Otherwise it queues the chest's object event 4 **35 frames on**
  (`FUN_005417d0(4, frame + 0x23)`) and sends the opener unit event 0xd
  (`FUN_00553380`, EDX 0xd; the client's `FUN_004cb9c0` has no sound for
  it). The trap only fires at the event.
- **The fissures** (399, `fh`, Act 4's River of Flame): InitFn 58
  (`FUN_0054fdb0`) steps the object seed and queues event 8 at that
  `% 250 + 25` frames on. Event 8 (`FUN_00581250`, class 399's branch): in
  mode 0 or 2 it steps the object seed again, queues the next event 8 at
  `% 250 + 25` frames, sets mode 1 (OP: FrameCnt1 49 at FrameDelta 256)
  and queues event 1 at FrameCnt1 + 1 (`objects.bin +0xdc >> 8`), which
  takes it to mode 2 (`FUN_00581490`, Mode2 1). In mode 1 it does nothing
  and queues nothing (bugs.md #52). It sets modes only: no missile, no
  damage in this code. The init runs as the object is made, with its room
  (the game frame at +0xa8 then); d2d starts a fissure's clock on the
  first frame its room is up (`World::fissure_frame`).
- Object events go through the table at 0x6e19b0 (event 1
  `FUN_00581490`: only if the unit is still in mode 1 and has Mode2, then
  mode 1 → 2 and the footprint changes when Mode2's collision differs;
  event 4 `FUN_005817a0`; event 7 `FUN_00581a10` →
  `FUN_005449e0`, the quest objects). Event 4 reads the trap (the
  object's +0x14 → +4, & 0x7f) and the level of its room, and swaps:
  trap 8 past level 0x4a, trap 3 in act 1 (under level 0x28) but the
  Tower Cellar 5 (0x19), and traps 1 / 4 in act 1 all become trap 2
  (0x732cf4, trap-firebolt); then it runs the table at 0x732cec. So act 1
  has no lightning or nova chest traps, and poison only in cellar 5.
  d2d: `rules::trap_on_level`, `World::arm_trap` / `spring_traps`.
- Opening (operate fns 1, 2, 3, 4, 5, 6, 14, 30, the waypoint) sets mode 1
  and queues event 1 at FrameCnt1 + 1 frames. The Moldy Tome (fn 6) is an
  exception at FrameCnt1, as is the Gidbinn altar (fn 31, object 252).
  These server events only transition a unit still in mode 1 with Mode2;
  the client can transition first when its counter reaches FrameCnt1 - 1.
  The shrine (fn 2, `FUN_00583c70`) also queues +1. Corpse / crate (fn 14)
  calls the event scheduler at 0x586800. Every operate function
  (the table at 0x732d18, a dword per OperateFn 0..73, 0 none) that calls `FUN_005417d0(1,
  ...)` itself, with the frame it asks for (objects.bin +0xdc is
  FrameCnt1 << 8; asm at each call):
  - FrameCnt1 + 1: 1, 2, 3, 4, 5, 14, 23, 30 (above) and 7
    (`FUN_00584330` 0x58438c), 15 (`FUN_00584870` 0x584c79), 18
    (`FUN_00583ff0` 0x58403e), 29 (`FUN_005821a0` 0x58223c), 33
    (`FUN_00583e70` 0x583edb), 34 (`FUN_005846b0` 0x5846ff), 47
    (`FUN_00581f60` 0x582068), 48 (`FUN_005869f0` 0x586a9d), 51
    (LAB_00583f10 0x583f65), 61
    (`FUN_00582080` 0x58216c), 68 (`FUN_00586520` 0x5865a1);
  - FrameCnt1: 6, 31 (above) and 10 (`FUN_00593480` 0x593535), 42
    (`FUN_0059b970` 0x59b9ad), 45 (`FUN_005b8530` 0x5b85a3), 49
    (`FUN_005b5c10` 0x5b5e46), 53 (`FUN_005bb980` 0x5bbadd), 66
    (`FUN_0058d400` 0x58d4f6);
  - 2 x FrameCnt1: 52 (`FUN_005b5630` 0x5b5672, `shr 7`).
  Each only on the branch that sets mode 1; operate functions reaching
  `FUN_005417d0` through a helper (14's 0x586800) aren't in this scan.
  Only Act 2's jugs (142, 143) change collision between the two modes.

| Trap | Function | Does |
|---|---|---|
| 1 | 0x582490 → `FUN_00582420` | trap monster 330 trap-lightning (AI Trap-Missile) |
| 2, 6 | 0x5824b0 | 326 trap-firebolt (Trap-Missile) |
| 3 | 0x5824d0 | 329 trap-poisoncloud (Trap-Poison) |
| 4 | 0x5824f0 | 369 trap-nova (Trap-Nova) |
| 5, 7 | `FUN_00582380` | fires: objects 162 (fire large) at the chest, 160 (fire small) one subtile east |
| 8 | `FUN_005822f0` | one or two undead of the level's family |

**Trap monsters** (`FUN_00582420`): the monster at the chest's subtile
(`FUN_005b3090` → `FUN_005b2a00`, mode 1, flags 0x88); if that fails, the
first spot clear of collision mask 0x3f11 (`FUN_0064e840`), then
`FUN_005b2f20` (radius 3, mode 8).

`FUN_0064e840(ECX room, EDX &{x, y}, size, mask, &out_room)`, `ret 0xc`:
an expanding square-ring search outward from `{x, y}`. Ring `r` = 1..49
(`d0 = -r`, `c = r`, 0x64e866..0x64e9d9; giving up once `d0` would reach
-50: `*out_room = 0`, fails): each ring tests Y-offsets `m` then
X-offsets `i`, both ascending over `{d0, d0+2, .., c-2}` (step 2,
Y-outer / X-inner — 0x64e888 the Y loop, 0x64e8d3 the X one nested
inside it), the candidate cell `{x+i, y+m}`. A Y-row's room is cached
across its X-offsets, re-found with `FUN_00463740(room, x, y)`
(collision.md "Box") only when `y+m` strays outside the room's rect
from `FUN_00619730`; a row whose room comes up empty skips straight to
the next `m`, trying no X-offsets. Each cell re-checks the X side the
same way, then tests it: `size` `-1` reads the room's grid word
directly (`FUN_0061a010`, `word[(y-y0)*w - x0 + x]`, same indexing as
collision.md "Plus") and ANDs it with `mask`, a missing room/grid/words
answering a fixed "blocked" `0x27`; any other `size` builds a `{x + i -
(size+2)/2 .. x + i - (size+2)/2 + size + 1}`-square box
(0x64e956..64e97f, `size` 0 giving the two cells `{x+i-1 .. x+i}`) and
asks `FUN_0064ceb0` (collision.md "splits a rect across rooms") with it
and `mask`. The first zero answer from either path wins: `*out_room` is
that cell's room, `{x, y}` is left holding the candidate cell itself
(`{x+i, y+m}` — the box path's own far corner, not its near corner,
and not the original `{x, y}` plus a clean offset).
The chest-trap caller (`0x582469`) passes `size` 0 and mask `0x3f11`,
taking the box path; the function's other two callers (`0x542789`,
`0x5a0b2a`, both unrelated to chest traps) pass `size` 1 and mask
`0x3c01` instead — not traced further here. Run for real — `tools/emu/trap_fallback_spot.py`, which hooks
`FUN_00463740`/`FUN_0061a010`/`FUN_0064ceb0` and checks, from the real
call log rather than a hand-derived expected position: a clear first
try is taken at once; with a small clear patch surrounded by every
other cell blocked out to the ring bound, every try before the hit
answered blocked, the hit is the one reported back, and the box it
answered for sits inside the planted patch, not some other clear spot
outside the blocked area entirely; a fully blocked area out to the
ring bound reports failure with no try ever answering clear; a
transpose pair at ring 3 (`{m, i}` of `{-1, 1}` against `{1, -1}`,
equidistant from `{x, y}`) settles the Y-outer/X-inner order — `{-1,
1}` wins, with exactly the 11 `FUN_0064ceb0` calls the derived nesting
predicts (rings 1 and 2 in full, 1 + 4, then ring 3's first two rows
before the hit, 3 + 3); and `size` 2's reported box (the `{x+i-2 ..
x+i+1}` square) matches the derived formula too. The grid-word (`size`
`-1`) path and `FUN_00463740`/`FUN_0061a010`/`FUN_0064ceb0` themselves
are not re-verified here. d2d: ported (`World::trap_fallback_spot`,
the box path only, `size` 0 — the only value the chest-trap caller
uses) against the level's static grid and the units standing there
(`Crowd`: the grid words carry their stamps, so one whose bit is in
`0x3f11` refuses the box).
Then, with a spot found (`0x582475`), `FUN_005b2f20` -> `FUN_005b2a00`
round it: that spot and the room `FUN_0064e840` gave (ECX game, EDX
room; stack x, y, class, mode 1, radius 3, flags 8, so its ground is
asked, unlike the first try's 0x88). Not the monster at the spot itself:
d2d's `make_trap_monster` calls `spawn_spot` with radius 3 there. Their AIs (the server AI table at
0x73ca20, 16-byte rows; MonStats +0x1e is the AI, +0x56 / +0x5c / +0x62 are
aip1..3 by difficulty) first run two frames after placement: mode 1 makes
`FUN_00573780` queue event 2 at game frame + 2. The driver runs
`FUN_005dd7f0` before the AI; for an evil trap this walks each player list
(player, then that player's pets), choosing the nearest live entry under
the default Aidist 35. The AIs then run the same way:

- While there's a target within aip1 subtiles and it has acted fewer than
  aip2 times: on one think it acts (count + 1), on the next it idles
  aip3 frames. The latter branch is reachable only while the count remains
  below aip2.
- Otherwise it flags itself (0x20000 at +0xc4: no drop) and goes to mode 0,
  death. aip2 is 1 for these chest rows, so each trap acts **once**, then its next
  think takes this death branch without an idle. A target outside aip1 when
  that first think runs gets nothing.
- Trap-Missile (77, `FUN_005fb5b0`; trap-firebolt, trap-lightning): mode 4
  (A1) at the target, aip1 25 / 30 / 32 by difficulty, aip3 15. With no
  skill set, A1 fires the
  mode's missile (`FUN_005a7670` → `FUN_005a6d50`: `FUN_0063e6b0`, MonStats
  +0x3a MissA1) through `FUN_0056ecb0` with skill 0 at level
  **MonsterSkillBonus + 1**, or the monster's level when +0xc4 has 0x200
  (not traced). MonsterSkillBonus is DifficultyLevels +0x10: 0 / 3 / 7, so
  level 1 / 4 / 8.
- Trap-Poison (80, `FUN_005fb900`) and Trap-Nova (92, `FUN_005fb9b0`): the
  monster's Skill1 (MonStats +0x170, mode Sk1mode +0x180) at the target
  (`FUN_005dead0`); aip1 20, aip3 15. Monster skills are given at Sk*lvl
  (+0x198) + MonsterSkillBonus (`FUN_00573cb0` with `FUN_00573930`): level
  1 / 4 / 8 again.
- d2d: `rules::trap_target`, `World::spring_trap` and `World::trap_think`.
  The object event makes the implicit trap at frame 35 and the pending think
  runs two frames later, using the player-and-pet search order above.
- Trap-Melee (87, `FUN_005fba60`; trap-melee, an Act 3 MonPreset row, no
  chest makes it): search type 1; out of melee stand 40, in melee a step of
  its seed % 100 under aip1 an A1 at the target, else stand aip2. d2d:
  `rules::mon_think`.

**What each one does**, at missile level L = 1 / 4 / 8. A missile's
elemental damage (`FUN_0064b860` → `FUN_0064b100` / `FUN_0064b1d0`) is
EMin / Emax plus the per-level columns, `<< HitShift`. A row with a Skill
takes that skill's damage at L instead:

| Trap | What | Damage |
|---|---|---|
| 1 | chainlightning (its Skill is Chain Lightning) | lightning 1-40 / 1-73 / 1-117 |
| 2, 6 | trapfirebolt, one at the target | fire 4-16 / 43-58 / 95-114; explodes (fireexplode) |
| 3 | PrimePoisonNova (do 99, `FUN_005ccd10`): 8 primepoisoncloud at the offsets at 0x6e31a8 / 0x6e31e8, speed Param1 << 6, then 8 more between them at Param2 << 6 (calc2 2), each on for calc1 (level - 1) turns of its SubLoop (9 frames, flag 8) | poison 10 / 25 / 45 per frame in 256ths, over 300 / 360 / 440 frames |
| 4 | Trap Nova (do 22, the nova ring of trapnova) | lightning 1-20 / 34-59 / 78-111 |

- MonStats' own columns mislead here. Trap-poisoncloud's MissA1
  (trappoisonjavcloud) never fires, because its AI casts Skill1. Trap-nova's
  MissA1 / MissS1 (firebolt, nova) aren't used either: the skill's
  srvmissilea is trapnova.

**Fires** (5, 7): both made in mode 2 (`FUN_005540a0`). The small one only
when the subtile east is still in the chest's room. Their InitFn 22
(`FUN_0054fb40`) and OperateFn 11 (`FUN_005843d0`) only switch modes. The
only readers of objects.txt Damage (+0x19c) are `FUN_005df990` /
`FUN_005dfa00`, reached from the gas and exploding traps (`FUN_00581680`,
`FUN_005818b0`, `FUN_00581cd0`) and the exploding barrel (`FUN_00584240`),
not from fire. So the chest fire does no damage as far as traced.

**Blasts** (`FUN_005dfa00`, fastcall ECX game, EDX the object; stack the
unit, the type; `RET 8`), from the trap object (op 30 `FUN_00581cd0`:
type 0 then 1 on its opener, in mode 0 only) and the exploding barrel
(`FUN_00584330` → `FUN_00584240`: type 0 on every unit of the barrel's
room within 3 subtiles, players not in mode 0x11 and monsters not in
mode 0xc; other barrels (class 0xb, mode 0) under 3 go off in turn):
the walk is that one room's list (room +0x74, next +0xe8: newest
first), so a unit just over the room's edge isn't struck, the seed's
draws go in that order, and a barrel met in it goes off there and then
(its blast before the rest of the list's). d2d: `World::explode` by room
stamp, life in 256ths, the other barrels last: objects keep no stamp.
That differs from the newest-first walk when a barrel came into the room
after a unit in it (an object group's barrel is made after the room's
preset monsters, and anything that walks in later is newer still).

- Nothing in town (`FUN_0061ab00`) or through a wall (`FUN_00622b50`,
  mask 0x804, each unit's own footprint lifted).
- Every roll is on the object's unit seed (+0x20). low = life (stat 6,
  256ths) >> 5, at least 1; high = life >> 3, at least low + 1.
- Hit: b = (rand(level >> 2) + level) as a byte (level stat 0xc);
  chance = (b − 5 × (dex >> 1) − level) × 2 − defense (stat 0x1f) + 125,
  at least 65; a hit when a seed step % 100 < chance. Any character with
  15 or more dexterity sits at the 65 % floor.
- Damage (`FUN_005df990`): objects.txt Damage (+0x19c, 100 on every row)
  % of low + rand(high − low + 256).
- The record (0x70 bytes): type 0 physical (+8), 1 fire (+0x10, +0x60
  0x20), 2 lightning (+0x1c, 0x40), 3 cold (+0x24, 0x30); +4 flags 1,
  and 4 unless the unit has state 0x36. Then `FUN_0057c1e0` (resists),
  `FUN_0057c6c0` (applied), `FUN_0057cee0`.
- Resists for an object's blast (`FUN_0057c1e0`; the attacker isn't a
  monster, so the table loop stops at entry 9, after every resist): the
  flat reduction first (the context's +0x1c array: 0, stat 34 << 8,
  stat 35 << 8, the physical rows and the elemental ones), then value ×
  (100 − res) / 100 (`FUN_00483360`, res at most 100; physical's stat 36,
  capped 50 for a player; fire 39 with the difficulty penalty), then
  absorb (`FUN_0057bf10`: fire 142 % / 143 flat). `FUN_0057c060` gives
  100 % for an object on a player (17 % is player on player).
- d2d: `rules::object_blast` / `blast_taken` (clamped `[-100, 100]` resist
  with 64-bit `mul_div`), `World::blast`, `take_fire_blast` (MDR before fire
  resist, `%` absorb capped at 40%, flat absorb, heal-before-damage capped at
  max life for `kTrapObject` and `World::soul_burn`), and `rules::area_reach`
  (`FUN_00641890`) in `World::explode` (reading cursed monster/pet physical DR
  and defense via `target_of` / `pet_foe`). `tools/emu/blast.py` runs
  game.exe's own function (helpers hooked) against the port: 5000 cases, 3525
  hits, every damage and seed alike; `tools/emu/object_blast.py` +
  `test_object_blast` verify `FUN_00641890` and `FUN_0057c1e0` → `FUN_0057c6c0`.

`tools/emu/ai_object_blast_damage.py` separately compares FUN_005df990 with
compiled `object_blast` over 384 rolls at 100 percent damage. The fixture
starts after a guaranteed hit; other damage percentages and the hit check
are outside this comparison. From the worktree root, with `GAME_EXE` set to
stock 1.14d:

```sh
mkdir -p build/ai-object-blast
uv run --no-sync --project tools/emu python tools/emu/ai_object_blast_damage.py --cpp > build/ai-object-blast/cases.cpp
c++ -std=c++23 -Icomponents -Icomponents/d2s -Icomponents/txt build/ai-object-blast/cases.cpp build/components/rules/librules.a -o build/ai-object-blast/cases
build/ai-object-blast/cases > build/ai-object-blast/cases.txt
uv run --no-sync --project tools/emu python tools/emu/ai_object_blast_damage.py --cases build/ai-object-blast/cases.txt --exe "$GAME_EXE"
```

**Trap 8** (`FUN_005822f0`):

- Count: one step of the seed at the start of the game's monster-region
  block (game +0x10f0), `(seed & 1) + 1`.
- Family (`FUN_005474c0`, cached per level at region +0x1c): the first of
  the level's region monsters (region +0x14, 0x34 each) that's a zombie
  (zombie1..5, ids 5..9; mummy1..5, 96..100, in act 2) or a skeleton
  (0..3), skeleton archer (170..173) or skeleton mage (274..277,
  379..382, 383..386, 387..390). It gives the family's first id. With
  none it's 234, a flying scimitar, and in act 1 (`FUN_00582250`) that
  means nothing happens.
- Each one (`FUN_00582280`): `FUN_005b2490` picks the level's variant
  (`FUN_0063ec70`: the Levels mon list entry with the same BaseId, else
  a step along the family by `FUN_006510c0`, not traced). It's placed at
  the chest in mode 8, tried at radius −1, then 1, then 3.

The drop's item level: `FUN_0055a6d0` takes the chest unit and no level,
so it's the unit's, the area level.

**Chest treasure class** (`FUN_00585b90`): the TC is `"Act %d%s Chest %s"` (`FUN_0065a2c0` builds the
table at 0x96c5f4: "", " (N)", " (H)"; A, B, C). `FUN_00654e80` picks by
difficulty, act and class. The class comes from the area level against the
act's two marker levels at 0x6e1988: (2, 37), (41, 73), (76, 102),
(104, 108), (109, 136). With `third = (|hi - lo| + 1) / 3`: under
`lo + third` A, under `lo + 2 third` B, else C.

In d2d: `components/rules/world/shrines.hpp`, `ClientSession::operate`.

- Proven: the tables and branches above, read from the decompile. The
  opening (`open_container`) is emulator-checked; the traps aren't.
- Seeds: one object seed a game (game +0x10f0, `Spawning::objects`), drawn
  as rooms come up and containers open, in that order: `drlg-dump <seed> 0
  game` against `objgroups.py <seed> game` (levels in turn, rooms in any
  order, every container opened) matches.
- Built: every recharge and boost shrine (the skill shrine as
  item_allskills 127 on the skill levels), gem (18: `FUN_00582c40`, the
  first inventory gem with a misc.txt BetterGem goes and the next grade is
  made on the ground, `FUN_00582ac0`, else a chipped gem there, `rand(6)`:
  gcw gcr gcg gcb gcy gcv; "first" is the pack grid's list, `FUN_0063cd80`,
  which `FUN_0063afd0` appends to on each placement, so the save's order as
  loaded with a moved gem last, as d2d's item list:
  `tools/emu/pack_grid_order.py`, `tests/test_pack_grid_order.cpp`), warping (20: see
  monsters.md), locked chests and keys, the empty quarter, and all eight
  traps (`ClientSession::spring_trap`; rules in shrines.hpp: `kTrapMissile`,
  `kTrapLevel`, `kPoisonNova`, `trap_undead`). Of the trap monster d2d
  keeps only its unit seed (`World::make_trap_monster`: its room seed's
  three draws at the chest's subtile, flags 0x88; a game seed step; its
  stat init's draws), which its shots' to-hit rolls on (FUN_0057d9b0, ECX
  the owner): its one shot leaves the chest. A ring's missiles strike
  each foe once. The shrine rolls: gem (`FUN_00582c40`) on the player's
  unit seed (ctx +8), the exploding and poison counts (`FUN_005830e0`,
  `FUN_00583410`) on the shrine's own (ctx +4), warping on the monster's.
- Simplified: the fires last until a new game; trap 8's monsters stand up aware,
  without mode 8, one step apart; the variant comes from the level's
  region rows (Levels' mon list and `FUN_006510c0` not read).
- Traced: trap 1's chainlightning doesn't hop in game.exe either. Its hop
  count (missile data +0x28) is set only through `FUN_0064a710`, which the
  mode's missile path (`FUN_005a6d50`, `FUN_0056ecb0`, `FUN_0059fa30`)
  never calls, so hit function 12 (`FUN_005aa730`, hops over 1) has none.
- Traced but not emulator-checked: everything under "Trap monsters" and
  "Trap 8". Open: unit flag 0x200's source, `FUN_006510c0`'s variant step,
  the AI's target pick.

## Trapped souls, stashes, evil urns (2026-11-30)

Three objects a click sets off in mode 0 only, by the tables at 0x732d18
(OperateFn) and 0x6e19b0 (the objects' events). A round is `FUN_00585b90`
with EDX 0 (nothing forced) off the object's unit seed, at the area level.

- **Trapped soul** (objects 380 / 381, OperateFn 48, `FUN_005869f0`;
  ObjGroups 47 and 77, the Outer Steppes to the City of the Damned). One
  step of the object seed % 100: under 90 a round, and mode 5 if it dropped
  anything (else it stays in mode 0, to try again). Else mode 1, event 1 at
  FrameCnt1 + 1 (to mode 2) and event 9 at 20 frames.
  - Event 9 (`FUN_00585ce0`): in mode 1 again in 10 frames. In mode 2 its
    data's byte +4 counts up: the first time (<= 1) `FUN_00581680` burns and
    the event comes again in 25 frames; the next time a round, and if it
    dropped anything mode 3 and the event at FrameCnt3 + 1. In mode 3, mode 4.
    A round that drops nothing queues no more: it burns on in mode 2.
  - The burn: every player of the soul's room (room +0x74's list) not in
    mode 0x11, within Parm0 + 1 (2) subtiles (`FUN_006416d0`), takes a fire
    blast (`FUN_005dfa00` type 1, "Blasts" above) on the soul's seed.
  - InitFn 51 (LAB_005501f0) queues event 9 at 35 frames for one made in
    mode 1 or 2; a soul has no PreOperate, so d2d makes none so.
- **Stash** (objects 185..188, OperateFn 51, LAB_00583f10; ObjGroups 40,
  42, 52, 64 and 69: Act 3's wilds, Travincal, sewers and dungeons). Mode 1,
  event 1 at FrameCnt1 + 1, event 10 at Parm1 + 1 (Parm1 11, 34, 13, 33),
  the InitFn 2 trap armed (`FUN_00582510`). Event 10 (LAB_00586850): a
  round for whoever opened it (`FUN_00552af0` / `FUN_00552b10` keep their id).
- **Evil urn** (object 466, OperateFn 68, `FUN_00586520`; ObjGroup 107, the
  ice caves 113..116, 118, 119). A round first: nothing dropped, nothing
  else happens. Else mode 1, event 1 at FrameCnt1 + 1; a step of the object
  seed % 255 not over Parm7 (255: always) raises a pack; then its trap
  (InitFn 3). The pack: the first of the level's region types
  (`FUN_00547bb0`: +0x10 of them, 0x34 bytes each from +0x14) that walks
  (`FUN_0046c140`, mode 2), through `FUN_005a43e0` with champions allowed, no
  unit and no spot: a random spot of the urn's room (`FUN_0054dc40`), a
  champion alone or a unique with its 3..6 minions (monsters.md).

`tools/emu/clickables.py` runs the five handlers with their callees hooked,
1,400 cases; `tests/test_clickables.cpp` checks `rules/world/clickables.hpp`
on the same.

d2d: `World::operate_clickable`, `object_events_frame`, `soul_burn`,
`raise_pack` (world/clickables.cpp), `room_pack` (objgroups.cpp). Not ported: the obelisks (objects 80 / 90, OperateFn
17, `FUN_00582610`), in no object group and no row of the preset tables
(components/drlg/obj_preset.hpp).

## Magic shrines (2026-09-27)

The shrine effect table at 0x6e1850 has 12-byte entries {fn, stat, state},
indexed by Shrines.txt Code, run from `FUN_00583c70`.

- 17 portal: `FUN_00582a30` opens a town portal (`FUN_0056d130`, object 0x3b) from the nearest free spot to the player + 5 subtiles on each axis (collision 0x1c09, size 3). Built (server.hpp `open_portal_at`).
- 19 storm: `FUN_00582da0`. Every player and monster found by the unit search over Arg1 (2000) loses Arg0 % (50) of its current life's whole points (stat 6 >> 8, 0x582ea2..0x582ed1), its fraction of a point kept: a monster's and the merc's too (`storm_life`, `tools/emu/storm_shrine.py`). The search (`FUN_0065ac70` over the shrine's room or its near rooms, the filter `LAB_00582710`: a player not in mode 0 / 0x11, a monster not in 0 / 0xc) and the loop (0x582e8c..0x582ea0: type 0 or 1, `FUN_005541b0`, which also refuses a unit with +0xc6 bit 0) read no owner, so the player's pets are struck as any monster (`storm_side`, `tools/emu/storm_struck.py`). The search finds a unit only on its rooms' lists (room +0x74 along unit +0xe8), so a player in none of the searched rooms is never struck, nor a merc in none (each is tested on its own place); d2d's search keeps the shrine level's rooms only, and its split levels keep a hero who left mid turn, with its merc (`pets_relocate`), in the turn's players, so `storm_side` tests the hero's level first. Whether game.exe's near list (`FUN_00619790`) holds a neighbouring level's rooms isn't traced. Then 16 missile 62 (fireball) shots at level clvl / 5 (1..8):
  - x offset ±5k subtiles for k = 1..4 (+ when k is odd);
  - y offset 5, −10, 15, −20.
- 21 exploding / 22 poison: `FUN_005830e0` / `FUN_00583410`.
  - Arg0 + rand(Arg1 − Arg0) potions (`opm` exploding / `gpm` choking gas), each with quantity 1 (stat 70), drop at the operator.
  - Then 6 missiles, 45 explosivepotion / 48 chokinggaspoition, fly at offsets (±6 / 0, ±6) at level clvl / 5.

Every one of them is the operator's (the maker's params +4, `param_1[2]`:
`FUN_0059fa30` takes only a player or monster there; +8, the shrine, is
where it starts), so it strikes what that player's missiles strike.
Both potion rows AlwaysExplode: their hit function runs on a monster or
where the Range runs out. 3 (explosivepotion): the row's damage on each
unit whose whole subtile is within sHitPar1 of the potion's
(`FUN_005a9e10` -> `FUN_0056bad0` at 0x5a9f74, its walk `FUN_0056b7e0`
from the missile's path subtile: dx² + dy² <= r², nobody at a radius
under 0; `tools/emu/potion_burst_reach.py`); 2 (chokinggaspoition, `FUN_005a9d80`): a ring of
chokinggascloud, 16 a potion, each poisoning a monster it reaches once.

d2d: `World::operate`, `Fight::shrine_missiles`, `Fight::shrine_potion_burst`
(`test_shrine_potions`). ponytail: "everyone" means everyone within 30
cells.

## Town portals

- **Reading one:** a Scroll of Town Portal (tsc) or a Tome's charge (tbk
  quantity) casts Skills.txt 219 / 220: anim SC, srvdofunc 113
  (`FUN_005bf3d0`), not in town (checkfunc 5). Sounds:
  player_townportal_cast (2230) on casting, object_townportal (2633) as it
  opens, player_townportal_enter (2231) going through.
- **Opening** (`FUN_0056d130`): a Portal object (objects.txt 59, TP) at the
  nearest free spot from the caster (collision 0x3e01, size 3), then its twin
  in the act's town at spawn index 11 — the town DS1's special tile 33, +3
  subtiles — at the nearest free spot (`FUN_0056cf40`, mask 0xbe11); each
  unit linked to the other (`FUN_00621ce0`), the portal's +4 byte the other's
  level. A player's new portal closes their old pair.
  The twin's spot (`FUN_0056cf40`): `FUN_0061b060(act, level, 0xb, .., 3)`
  (0x56cf6e: the level's spawn tile of type 11, +3 subtiles), the room near
  holding it (`FUN_00545830` / `FUN_00463740`), then `FUN_0064e7e0(room,
  &xy, 3, 0xbe11, 5)` (0x56d017: test 3, `FUN_0064d4a0`, rings and steps
  of 5), else `FUN_0061b060` again; made by `FUN_00555230` (0x56d092) in
  mode 2. The Cairn Stones' portal (object 60, `FUN_0056d130` to level 38)
  takes the same path: Tristram's twin stands by Tristram's one spawn tile
  (type 11; drlg.md "Spawn tiles and the start spot"), not at a preset.
- **The object:** OP 15 frames at nominal FrameDelta 200, then ON looping
  (CycleAnim2); Lit1 18 / Lit2 19, (120, 120, 255); its COF's HD layer is
  transparent with draw effect 3 (additive), TR opaque. OperateRange 2.
- **Client seed (object 59).** The sender takes the current mode at
  `0x57204a`. The cast side starts in OP (`0x56d259`), its town twin in
  ON (`0x56d104`). Packet 0x51 carries no seed. The handler at `0x45cbd0` calls
  `FUN_00466300` and `FUN_00465fd0` advances the room1 pair at +0x6c
  once. Its new low word and 666 start the unit's own stream. Each step
  is low × 0x6ac690c5 + high, split into low and high 32-bit words.
  `FUN_004bc720` calls `FUN_00624390` at 0x4bc7e1. With Sync 0 the
  first mode gets 188 + (next low % 25). `FUN_004bcbb0` tests the counter
  before adding the delta. On the tick after reaching frame 14, the
  transition at 0x4bcc97 draws again. An assignment already in ON uses
  only the first roll. The looping frames consume no further rolls.
  Run `uv run python portal_seed.py` from tools/emu with 1.14d data.
  From room {1, 666} the first unit seed is {0x6ac6935f, 666}, OP 210,
  ON 193 on tick 19. A direct ON assignment instead gets 210.
  d2d keeps these rates across snapshots. Its view has no server mode
  byte, so a newly seen field end uses its nominal age to infer OP or ON.
  The room stream depends on client unit arrival order (units.md), which
  can differ from d2d's order, especially in the camp without placed-unit draws.
  For deterministic runs set `D2D_PORTAL_RECORD` to a fresh file path.
  The client appends one line per assignment, including re-entry. On a
  separate run set only `D2D_PORTAL_REPLAY` to that file. Keep the same
  map, positions and portal assignment order. Missing, malformed or mismatched
  assignments stop playback. A shorter run can leave unused rows.
  The space-separated columns are `TP1 mapSeed level slot x y mode
  unitLowHex`. Time starts at the local assignment tick. Mode 1 starts
  opening and 2 starts open. The final word is the unit's initial +0x28
  seed in hex. Replay still advances the local room once per new portal.

  To use original room captures, keep the matching d2d identity
  columns, use the actual 0x51 mode and replace the last word with both
  pre-assignment room words (+0x6c, +0x70) in hex. Change TP1 to ROOM1.
  For example, `ROOM1 3 2 0 2 3 1 1 29a` gives
  `TP1 3 2 0 2 3 1 6ac6935f` via
  `uv run python portal_seed.py --rooms rooms.txt > portals.txt`.
  This runs the original handler on each supplied state. Recording d2d
  alone preserves its inferred values and cannot recover missing game history.
  To measure prior draws, set only `D2D_PORTAL_HISTORY` to a fresh path.
  Each RNG1 line contains the same map, level, slot, position and mode,
  followed by the room index and four hex words (unit low, room start,
  room low and high after assignment). Run
  `python tools/portal_history.py history.txt --draws draws.csv > rooms.txt`
  then convert rooms.txt as above. Each CSV group starts at the room's
  initial state (start, 666) and lists each successive state through
  the portal draw. Separate groups can overlap. Do not sum their counts.
  The first full pair match within --limit (default one million) determines
  the draw number. Missing room state or a failed match stops conversion.
  This recovers the room sequence for the recorded client. It cannot
  identify earlier consumers or recover a different client's unseen draws.
- **Going through** (OperateFn 15, `FUN_00584870`): out by the linked portal.
  Refused within 5 s of the player's hostility time (player data +0x160; not
  in single player) and to other parties' portals. Arriving at the portal
  in its owner's player data +0x48 (`FUN_005353f0`: where they cast it),
  the owner's trip back closes the pair (both units removed); anyone
  else's keeps it, as does a red portal (0x3c).

d2d: `World::read_portal` / `open_portal_at` / `use_portal` (server.hpp),
the View's `portals`, drawn and lit as object 59 (session.hpp `view_units`,
`frame_light`); the client names them -2000 - which for Interact.
ponytail: the caster-side spot is the nearest free 0.6 cells south of the
player, not game.exe's search; hover names are the destination level's
name (untraced); Lit1 while opening isn't used.

## Random object groups per room (FUN_00552610, 2026-09-29)

Called from FUN_0052d160 (room populate) between the room's preset units
(FUN_005559a0) and its monster population (FUN_0054ec90); see monsters.md
"When a room populates". So its seed steps happen **before** monsters roll,
and building it changes every subsequent monster/champion roll in the room.

**Inputs.** Levels.txt ObjGrp0..7 (`+0xe5..+0xec`, bytes: objgroup.txt row
via the Offset column) and ObjPrb0..7 (`+0xed..+0xf4`, bytes: 0..100).
objgroup.txt (`data\global\excel\objgroup.txt`) columns:
`GroupName, Offset, ID0, DENSITY0, PROB0, ID1..PROB7, SHRINES, WELLS`
(28 in all). The compiled `objgroup.bin` has a 4-byte header (u32 = 133
rows in 1.14d) then 0x34-byte records indexed by **Offset**: 8 x u32 ids
(0x00..0x1f, objects.txt row), 8 x u8 densities (0x20..0x27, passed to
PopulateFn as `param`), 8 x u8 probs (0x28..0x2f, cumulative weights that
sum to 100), 4 tail bytes (SHRINES / WELLS, unread by 552610). Rows Act 1
outdoors touch:

| Off | Name | Ids | Densities | Probs |
|---|---|---|---|---|
| 3 | Indoor Chests | 5, 6 | 48, 48 | 50, 50 |
| 4 | Rogues for act1 w/o staked rogues | 54, 55, 56 | 30, 30, 30 | 37, 37, 26 |
| 5 | sewer shrines | 279..282 | 0 | 25 each |
| 6 | Cave Wells | 138, 275, 276, 277 | 0 | 25 each |
| 7 | Crypt caskets | 3, 28 | 125, 125 | 75, 25 |
| 33 | outsideforestobj1 | 139, 140, 144 | 30, 30, 30 | 25, 50, 25 |
| 34 | outsideforestobj2 | 141, 139 | 30, 30 | 50, 50 |
| 38 | outside forest object 3 | 155, 174, 175 | 30, 30, 30 | 34, 33, 33 |

**Algorithm** (fastcall(game, room1); room1 seed = `{s, 666}` at room1+0x6c;
LCG step is `s = s * 0x6ac690c5 + high`, standard drlg step):

1. Level record `lvl = game.levels[room.level_id]` (rec 0x220 bytes).
2. Eligibility (`FUN_00552560`): pass on all four of `FUN_0061a210` == 0
   (room flag 0x30000 not set on the LEVEL, not a wilderness reveal),
   `FUN_0061a1f0(room)` != 0 (real level id), `FUN_0061abb0(room)` == 0
   (room-status +0x48 not "1", i.e. not town), and `FUN_0061ab00(room)` == 0
   (a byte at `level_record+0x1d0`, not yet named — probably a "no object
   groups" gate). Then bump the objrgn per-level entry's counter (+4) and
   cache its target (+8, `0x7fffffff` → FUN_0061abf0 result). A final
   density throttle (`FUN_00552400`) can also veto.
3. For slot i = 0..7:
   a. Step room seed once. `roll = seed % 100`.
   b. Density-skip: if the objrgn slot's `weight*128/count > 96` and the
      objgroup row's byte +0x167 is set, force `roll = 100`.
   c. If `lvl.ObjGrp[i] != 0` and `roll <= lvl.ObjPrb[i]`:
      Step seed again. Walk the 8 entries of `objgroup[ObjGrp[i]]`,
      accumulating `probs`; on the first index where `roll2 % 100 < acc`,
      look up objects.txt row for that id, check `+0x172 <= difficulty`
      (some level-gate byte), read `+0x1b2` as the **PopulateFn index**
      (< 10; asserts otherwise), call
      `PopulateFn[fn](param, obj_id, density=100)` (fastcall) where param
      is the objgroup entry's byte at +0x20+j.

**Populate-fn table** (0x731d00, 10 x u32; d2d game.exe 1.14d):

| Idx | Address | Handles |
|---|---|---|
| 0 | 0 | (unused, asserts if row < 10 but ptr == 0) |
| 1 | 00550c20 | object-id 3 (barrels), 79, 1, 4, 89, 208, 209 (per switch) |
| 2 | 00552b50 | |
| 3 | 00551470 | |
| 4 | 00551850 | |
| 5 | 00551c00 | scatter populate: rect spots, walk to a free one (objgroup-scatter-populate.md) |
| 6 | 00551690 | companion: scatters via idx 3 (FUN_00551470), then FUN_00551150 on its answer when non-zero (objgroups.cpp case 6). **Verified**: `tools/emu/objgroup_companion_populate.py --mutation-check` |
| 7 | 00551200 | CorpseOnStick 0x39 or 0x3a (the object seed's low bit) at the points of one of 4 layouts: (dx, dy) lists at 0x731d9c (6), 0x731dd0 (5), 0x731dfc (5), 0x731e28 (7), paired with their counts at 0x731eb4; the file's counts are 0 and LAB_006caf30 copies them in at startup from the word after each list |
| 8 | 005516c0 | |
| 9 | 00551580 | |

`tools/emu/population_entered.py` checks the population end to end: every
level but the towns, seeds 1-2, Normal, each on a fresh boot, game.exe's
object groups, their drops, monsters and collision against d2d's
`drlg-dump` (`diff_drlg.compare`), with a code hook on each ported
population function in its `ENTERED` table; each must be entered outside
the table load and every run must match. It shows equal end results for
those seeds, not each body step by step.

Each PopulateFn draws from the **object seed** (game+0x10f0, `objrgn.cpp`,
FUN_00546c60) — not the room seed — to pick a subtile and place the unit
via FUN_00555230, which itself steps the game seed once (per monsters.md
"Every unit made steps the game seed").

**objrgn init** (FUN_00546c60, `.\OBJECTS\objrgn.cpp`): game+0x10f0 is
allocated as an 0x1110-byte struct at game start; one game-seed step
(matches the second step monsters.md notes); then for each level 1..N a
per-level 0x90 struct is allocated at `objrgn+0x48+id*4`: `+0` = a Levels
byte, `+8` = 0x7fffffff sentinel, `+0x1c` = -1. Also 8 "buckets" at
`objrgn+0x28..+0x44` count objects.txt rows by their byte at `+0xb2`, with
per-bucket arrays at `objrgn+0x8..+0x24`.

**d2d today (2026-09-30).** `components/game/objgroups.cpp` replays
every room as game.exe brings it up: FUN_0054f060's seed step, the presets
(FUN_005559a0: objects, warps, preset monsters with their parties,
superuniques, MonPlace unique packs and champions), then 552610's picks
through each PopulateFn on the object seed, with the room's collision
grid stamped as game.exe does. It is bit-exact against `emu/objgroups.py`
for map seeds 1-50 on every Act 1 level with ObjGrp entries, except
where our tiles differ first. Those are level 26's room layout and level
23 seed 18. Level 36 seed 40 is the other case: the hidden 0/0 floor at
cell 72,36 blocks (0x01) in game.exe's grid but not in ours, so a
pack's spot fits for us.
Check: `cd tools/emu && uv run python diff_drlg.py 1-20 <level> objgroups`.

Findings along the way:

- 0x800000 has three setters on a room2 (+0x28), traced by watching the
  writes in the emulator: FUN_00666680 / FUN_00667ed0 (a preset its
  LvlPrest row doesn't populate), FUN_0066e360 (a lit warp tile), and
  FUN_0066bd50 (0x66bd92): a room with a town room (FUN_006426a0: levels
  1, 40, 75, 103, 109) on its near list (+0x2c). That last is the Blood
  Moor's rooms by the camp, the Rocky Waste's by Lut Gholein, and a maze
  room whose warp leads into a town (the Sewers' ways up: the town's room
  is on its near list). d2d: the act's town rect within 6 act tiles, and a
  room holding a warp to a town. `LEVELS=41 diff_drlg.py 1-3 0 game` 3/3;
  the Sewers' (47) way-up room now matches. The Sewers' goo pile (266,
  InitFn 27, FUN_0054fc50) takes an object-seed draw: trap 3 when
  `rgn % 1000 <= 332`. A monster's footprint goes by its pattern
  (FUN_0064ea90, DAT_006eb3dc: SizeX 0 nothing, 1 or 2 a plus of 0x100
  with 0x1000 on its subtile, 3 its box with 0x1000 on the plus): the
  tombs' sarcophagus (SizeX 1) blocks a plus, their traps (SizeX 0)
  nothing. 47, 55, 56: `diff_drlg.py 1-30 <level> objgroups` 30/30.
  A random chest preset 580 (FUN_0054f370) in the Maggot Lair (62-64)
  sparkles only when an object-seed draw after it's made has
  `% 100 <= 50`. A superunique's own seed takes its minion count
  (FUN_005a0c00: `rand(max - min + 1)`, a draw even when they're equal,
  as every SuperUniques row has them) and then its name seed
  (FUN_005a0ce0); Radament (hcIdx 10, FUN_005a49b0's case) then brings
  `rand(5) + 2` skeleton5s and one each of 276, 382, 385, 389 at radius
  4 (FUN_005b23c0). Act 2's levels 41-73: objgroups 10/10. `objgroups.py dump` makes the level's own act now (FUN_006194a0
  its act, game +0xbc + act × 4).

- A warp tile (orient 10/11, style <= 7) flags its room 0x800000
  (FUN_0066e360) lit or not, so it gets no groups.
- A door or warp wall tile (orient 8..11) is tile flag 2 (FUN_0066db20):
  collision 0x10 like a word with 0x10000000.
- Barrels (FUN_00551850): the first is exploding 1 in 3
  (`rgn % 3 == 0`, 0x551933), each one after it 1 in 4 (`rgn & 3`,
  0x551b82).
- A monster type joins the object region (FUN_00547bc0) when MonStats2
  TotalPieces (+0xec) > 2 and the region has 13 types or fewer, rolling
  its component sets on the unit seed (FUN_005bdb20). TotalPieces is its
  own column, not a count of the layers present.
- Blood Raven's and the flying scimitar's oninit MonEquip items
  (FUN_005d6b60, skills.md "Summons"): one own-seed roll a row, then two
  game-seed steps for each item made (`FUN_00559ce0`). Made with the
  monster (FUN_00573cb0, oninit), so every stat the items carry is the
  unit's (FUN_00625480 sums the lists): resistances, max life and its
  percent, the attack rating and its percent, elemental damage on each
  blow, poison. A boss's life scaling (FUN_005a0d20, from hpmultiply and
  the champion kinds) then reads the whole max life (FUN_00625d10), the
  items' share in it, writes it back scaled as the base stat 7, and the
  items' list still adds on top. d2d: `wear_gear_stats`, `boss_life_fine`.
- A MonPlace champion (FUN_0054e1e0): the leader and its MonStats party
  (FUN_005b2830), one unused own roll (FUN_005a48c0 -> FUN_005a0c00),
  then own(3) + 1 more champions at radius 4, each with its own party.
- Gold piles (InitFn 28, FUN_0054f8c0 -> FUN_00559300): the spot nearest
  (x + 2, y + 3) clear of 0x3e01 whose walk back to the pile's try is
  clear of 0x801 (FUN_0064dea0 -> FUN_0066a670). The walk steps by
  `data\global\expfield.d2` (FUN_0066a700 reads it into FUN_0066a2b0: a
  10-byte header, width at +2 and height at +6, then 256 x 256 directions 0..7 toward the centre, 8 at it; dx/dy tables
  at 0x749780 / 0x7497a4).
  Each pile is item `gld ` (0x20646c67, cached at 0x88c6f8) made by
  FUN_00558d90 at ilvl the area level (less 1 above 1), its coins the
  first draw on its unit seed (rules::gold_amount). d2d: ObjectRooms::piles,
  then World::drop_new_gold puts them on the floor.
- An object's footprint takes its start mode's HasCollision, and that
  mode is ON only when preoperated. A lit Mode2 doesn't count: Tristram's
  bodies (239) start NU and block.
- A unique pack's random spot (FUN_0054dc40, near flag set) skips a try
  within WarpDist of an entrance (FUN_0054db50). An entrance is a
  level+0x1e0 point, the centre of a room2 flagged 0x30000 (a waypoint)
  or 0x10 << slot for a slot with a Warp (LAB_00642480). Beyond those, it
  also skips the FUN_00619e50(…, 0xb) point. The slot bits come from the
  preset's DS1 (FUN_00667970): a wall of orientation 10/11, style < 8,
  sequence 0 or 4 or hidden. A walk-through exit (Jail 3 to the Inner
  Cloister) has no warp tile but still counts.


## Time of day (EnvEffect)

Live, 2026-10-25: by day the Rogue camp's bonfire on a game.exe host
smoulders; d2d drew it blazing.

- objects.txt EnvEffect is objects.bin +0x139 (field table in
  `FUN_0063f690`). Four rows set it: 39 RogueBonfire, 45 the ambient sound
  generator, 71 / 72 the forest night sounds. Only the bonfire draws.
- The client's `FUN_004bc5e0` (ECX the object): with EnvEffect set it reads
  the day's phase type (`FUN_0061c100` → env +4: 0 day, 1 dusk, 2 night,
  3 dawn). Day: mode 0. Otherwise: mode 1. Either way it sets the unit's
  selectable bit from Selectable[mode] (+0xc4 + mode) and the light from
  objects.bin +0x164..0x166 (Red, Green, Blue) at Lit[mode].
- Called at the object's birth (`FUN_004bc720`), on every day-type change
  for every object (`FUN_004646c0`, the two object hash lists 0x7a6270 and
  0x7a5670), and every 500 ms from ClientFn 14 (the bonfire's).
- The bonfire: mode 0 is 10 frames at FrameDelta 128 and light 0 (embers);
  mode 1 is 20 frames at 256 and light 19. The server never changes it: this
  is all client side.
- ClientFn: objects.bin +0x1b4, dispatched by `FUN_004bdee0` through the
  table at 0x7277f0 (19 entries, 0 none).
- The server's object event 8 (`FUN_00581250`) has a day/night branch too
  (mode 0 by day, 1 at night), but only InitFn 10 queues it for anything
  but the fissures (399, InitFn 58), and no object has InitFn 10 (stubs.md).
- d2d: `Npc::env_effect`; `World` sets NU / OP each tick by the day's type.
  The embers' FrameDelta0 128 runs them at half speed (below).

## Birth overlay and teardown (client, UNIT/Object.cpp)

- **OBJECT_AddVisualOverlay, FUN_004bc8d0** (ECX unit; called once from
  `InitCommonData`, LAB_00466191, the client's common unit setup — not on
  every mode change): no-op unless the object's Objects.txt row has
  Overlay set. Then by `nClassId`: 0x95 in NU (Neutral) mode, and 0x98 in
  any mode, add `OVERLAY_horadric_light` (tier 3); 0x162, 0x163, 0x164,
  0x18d, 0x195, 0x196, 0x197 and 0x1c7 add `OVERLAY_multigleam` (tier 3)
  but only while the object's mode is already Death. Every other classId
  or mode is a no-op (`GFX_AddOverlayToUnit`). Not ported: d2d has no
  per-classId birth overlay for objects.
- **FreeObjectData, FUN_004bca50** (ECX unit; called from the client's
  type-dispatched `FreeAny`, LAB_0046593d, so once per freed object unit):
  frees the gfx info (`FreeGfxInfo`), and — only while a DRLG act is
  loaded (`sgpDrlgAct != 0`, i.e. not at shutdown) — removes it from the
  collision vector (`RemoveCollision_Vector`), unlinks it from its room
  (`RemoveUnitFromRoom`) and frees its light map (`FreeLightMap`); always
  frees the unit's own data block last (`FreeClientMemory`, line 0xfe).
  d2d's object lifetime is RAII (no manual free list to drain), so this
  is a teardown order note only, not something to port as code.

## Animation length (FUN_004bcbb0, client)

The client steps an object's frame counter (unit +0x44, 8.8) by its rate
(+0x4c) against Objects.txt, not the COF or AnimData (both say the COF's
count; the server's unit uses that, FUN_005533d0 -> FUN_0066a9b0):

- record +0xd8 + mode * 4: FrameCnt[mode] << 8. 0x100 (one frame): the
  counter never moves.
- record +0x108 + mode: CycleAnim[mode]. 0: once the counter reaches
  FrameCnt - 1 it stays there; from OP (mode 1) the object goes to ON
  (mode 2, its Start2 frame, +0x12b). 1: past FrameCnt it goes back to
  Start[mode] (+0x129 + mode) << 8, keeping the overflow.
- Objects 0x0c and 0xbd (mode 3) run backwards; not ported.

Every mode set (`FUN_00624390`, type 2) starts the counter at Start[mode]
<< 8 and its rate at FrameDelta[mode] (+0xf8 + mode * 2; 256 a frame a
tick). Without Sync (+0x175) the rate is FrameDelta - FrameDelta / 16 + a
roll of FrameDelta / 8 on the client unit's seed (0x624558), capped at
0x7fff. With FrameCnt 1 (0x100) the counter never moves: the mode shows
its Start frame (an opened casket, C5: FrameCnt2 1, Start2 6).

OP's end (CycleAnim1 0, not a door: IsDoor +0x13a goes to `FUN_004bcb20`):
once the counter reaches FrameCnt1 - 1 the client sets mode 2 (ON) itself,
the counter at Start2 (+0x12b), OrderFlag2 (+0x133) 1 → unit flag
0x100000, Parm7 (+0x194) → `FUN_0046c320(4)`, the unit's selectable bit
from Selectable2 and its light at Lit2 (`FUN_004bc580`, Red/Green/Blue),
and its footprint off (`FUN_00623830`) when HasCollision1 is set and
HasCollision2 isn't. Object 0xbd steps 2 → 3 → 4 the same way.

A door's end is `FUN_004bca90` (ESI the object; called at `0x4bcb44`):
mode 1 (opening) → 2, its footprint off (`FUN_00623830`), the counter at
Start2 (+0x12b); mode 3 (closing) → 0, the counter at Start0 (+0x129);
then `FUN_00470610(object, 0)`, the mode set `FUN_00624390` and the
selectable bit (+0xc4 bit 1) from Selectable[mode] (+0xc4 + mode). Any
other mode is the internal error, line 0x11f.

A new mode from the server (S->C object mode, `FUN_004bcf60` →
`FUN_004bcde0`, EDI the mode, below 8 or line 0x210; ESI the object; a
stack flag): 0 while in mode 2 with FrameCnt3 (+0xe4) not 0x100 plays the
close instead (mode 3, `FUN_00624690(object, 3)`, counter at Start0, not
selectable, footprint back on through `FUN_00620bb0` / `FUN_00620a70` at
its x, y); 2 while in mode 0 with FrameCnt1 (+0xdc) not 0x100 plays the
open (mode 1, not selectable, counter at Start2). Any other: the
selectable bit from the flag; when the mode changes, entering 2, 4 or 5
from a mode not among them takes the footprint off and entering 0 from
another puts it back; `FUN_00624690(object, mode)`, `FUN_00470610`, the
counter at Start[mode]. Last, unit flag 0x20 (+0xc4) is set when
BlocksLight[mode] (+0x118 + mode, field table in `FUN_0063f690`) is 0,
cleared otherwise.

d2d: `Npc::frame_delta`, `object_elapsed` (world_view.cpp) runs the
counter; `World`'s operated objects go ON at the earlier applicable client
counter or operate-function-specific server event (`object_op_ticks`, world/tick.cpp; the quest portals their
InitFns put in mode 1, 563 / 565 / 566 / 569, at the client counter alone: `slime_doors_on`), with ON's footprint
(one on a level with no player swaps its footprint at that time too: the
server's event runs while its room is up, and d2d's rooms stay up); the drawn unit takes
ON's selectable bit and light from its mode. `Npc::client_seed` is separate
from the server unit seed and advances once when the object's mode changes;
the renderer and `object_op_ticks` cache and share that mode's roll. Its first
seed is its room's client stream stepped once (`FUN_00465fd0`; units.md
"Client unit initialization"). OrderFlag by mode (+0x131) under perspective: 1
lies on the ground, 2 stands 0x4cc / 0x466 taller (video-drivers.md
"Perspective"). Not ported: OrderFlag2's unit flag and Parm7.

23 object layers have a DCC shorter than their COF (the Tree of Inifuss:
COF and AnimData 2 frames, DCC 1, FrameCnt0 1); FrameCnt keeps most of
them inside their DCC, all but six (bugs.md #30, below). d2d: `Npc::frames` / `loop_from`, `object_elapsed` (world_view.cpp).

Past a DCC's last frame no layer draws (`FUN_005feb80`, cof-draw-order.md
"A layer shorter than its COF"), and an object's frame runs on to
FrameCnt whatever its COF says. Six objects' FrameCnt passes their DCCs
(bugs.md #30), so they blink out for the rest of each loop: the Act 3
magic shrine `qo` (1 frame of 13), the jungle shrines' glows `jy` / `js`
(8 of 13) and `jr` opening (1 of 13), the Baal temple magic shrine `5h`
(13 of 20). d2d draws nothing there too, also where the frame is past
the COF's own frames (`render_world`).

## A door under the cursor (C->S 0x3d)

The client's cursor unit set (`FUN_00466de0`, EAX the unit) runs each
frame the pick keeps a unit (cursor-units.md). For an object whose IsDoor
holds (`FUN_00621a70`: Objects.txt +0x13a), not in mode 4, it sends C->S
0x3d {u32 the object's id} (`FUN_00478680`, CL 0x3d, EDX the id) when the
client unit's +0xd4 is more than 500 ms back (unsigned; `JBE 0x1f4` at
0x466f49), logs "msg at %d" (OutputDebugStringA) and stamps +0xd4. So a
door under a still cursor is sent about twice a second. `+0xd4` here is
the client's own unit, not the server's.

On the host, 0x3d's handler `FUN_0054bf10` (size 5, else 3) runs
`FUN_00548f80` with range 10: the object by id (none: 1), the player's and
the object's act (`FUN_006427f0` of their levels; different: 2), then
`FUN_00548ef0` (EAX the player, EBX the range, stack the object's x and y
words): |dx| and |dy| (each made positive by NEG, signed compare) at most
the range, else 1. Only 0 goes on, to `FUN_005845d0`: the object by id
(`FUN_00552f60`, none is fatal 0xd37), its room, place and size, then in
modes 0, 2 and 5 the doorway test `FUN_0064d800(room, x, y, SizeX, SizeY,
0x8180)` (collision.md), read as a short. Mode 2 with it taken goes to 5,
mode 5 with it clear back to 2 (`FUN_00624690`: the mode, its animation
from the start, the unit marked for update); mode 0 throws the answer
away. Unlike the click (`FUN_00581d40`) there is no 500 ms gate, +0xd4
isn't stamped and the footprint isn't moved (`FUN_00623830` /
`FUN_00620a70`). The handler doesn't check IsDoor: the client sends 0x3d
only for doors.

So an open door with someone in its doorway shows S3 (mode 5) while a
player's cursor is on it, and goes back to ON once the doorway is clear,
without a click. A click on a door in 5 with the doorway still taken does
nothing (`door_mode`).

d2d: `rules::door_hover_sends`, `rules::in_square_reach`,
`rules::door_hover_mode` (shrines.cpp). Verified: `tools/emu/door_hover.py`
runs all three on stock game.exe (`test_door_hover` on the frozen cases prints their count).
The client sends `cmd::DoorHover` from the frame's hovered object
(session/draw.cpp, `door_hover_sent` per door); a joined game sends 0x3d
for the host's object. `World::door_hover` takes IsDoor objects only (d2d
keeps their modes in `doors`); the hover's change restarts the animation
(`Door::hovered`) but not `Door::when`. Its doorway is `World::doorway`, the
click's (`test_door_hover_world`).


## Traced by oracle: region data and ObjMode handlers (game.exe 1.14d)

Run from `tools/emu` with `uv run python <file>.py` (`--mutation-check` for each
model defect). Each oracle runs the stock function in Unicorn against a hand
model on random records, and compares the return value, the ordered callee log,
the fatal-error line, the `ret n` pop count, EBX / ESI / EDI / EBP and the
bytes of a 24 KiB arena. Callees (written `0x12_3456`) are hooked, not claimed.
Calling conventions: fastcall-style `ECX/EDX` plus stack where named; the
fatal error is `0x40_8A60` (line numbers below, then exit -1).

`objects_region.py` (objrgn.cpp and Objects.cpp; ECX = game, game +0x10f0 =
region, region +0x1110 = pending list, +0x1c of game = allocator pool):

- 0x546e90 (ECX game; no stack; void): game NULL halts line 0xb6. A game with a
  region frees the +0x1110 chain (objrgn.cpp line 0xc1), zeroes +0x1110, frees
  region +0x4c .. for table count - 1 pointers without a NULL test (line 0xe2;
  the count is `*(0x744304) + 0xc5c`), frees the eight pointers at +0x28 that are
  not NULL (0xe8), then the region (0xec). A game without a region does nothing.
- 0x546fb0 (ECX game; returns): region + 8 (the object seed address).
- 0x546ff0 (one stack arg, a string; ECX unused; void): copies the string into a
  0x26-byte-headed message {0x26, 1, ?, 2, 0 x 7, ..., text at +0x1a} and calls
  `0x52_DED0` with EAX = message, EDX = 0x54_6fe0 and a stack arg pointing to the
  message pointer. Bytes +2 and +0xb..0x19 are left as the stack had them.
- 0x547080 (ECX game; void): for group counters 1..0x60 (words at region +0x104a)
  that are not 0, calls 0x546ff0 with "Attempted to place group %d %d times\n";
  then "%d Rooms where we wanted to place - no group beat the odds" (word +0x110c)
  and "%d rooms tried to place 1+ group(s); %d rooms w/no objs" (words +0x110a, +0x1048).
- 0x547170 (ECX game, EDX unit, one stack arg; ret 4; void): allocates 0x10 bytes
  (objrgn.cpp line 0x177) and pushes {arg, x, y, old head} on region +0x1110. x / y
  are path +0xc / +0x10 for unit types 2, 4, 5; for the other types (signed
  compare: also negative) the path getters `0x64_88C0` / `0x64_8900`, or 0 with no path.
- 0x547210 (ECX ctx {game, object, room}; void): InitFn 17. Walks the pending list;
  an entry matches when its room pointer equals ctx room (also 0 = 0) or its x / y
  lie in the room's rect (+0x4c, +0x50, size +0x54, +0x58; signed, end exclusive).
  A match with an object that is NULL or in mode 0: mode 1 and the frame-count event
  (`0x54_17D0`, ECX game, EDX object, args 1, frames, 0, 0; frames =
  objects.txt record +0xdc >> 8 plus game +0xa8). Then the match is freed (line
  0x19b) and the list head zeroed. No match: a town room (`0x61_AB00`) sets mode 2.
- 0x54f520 (ECX game; returns): allocates an 8-byte header (Objects.cpp line 0x1b8)
  {node, -1} and an 8-byte node (0x1bc) {-1, 0}; returns the header.
- 0x54f580 (ECX game, EDX header; void): frees each node of the chain at
  `[header]` (next at +4; line 0x1ce), then the header (0x1d1).

`objects_mode_small.py` (ObjMode.cpp):

- 0x582490, 0x5824b0, 0x5824d0, 0x5824f0 (ECX, EDX; return): EBX = ECX, ESI = EDX,
  EDI = 0x14a / 0x146 / 0x149 / 0x171, then the spawner `0x58_2420`; its EAX is returned.
- 0x5825b0 (EAX unit, EDI type; returns 0 / 1): unit +0x60 NULL halts line 0x6d3;
  walks the inventory's items and returns 1 at the first whose data passes
  `0x62_9BB0(data, EDI)`.
- 0x583bd0 (ECX, one stack arg; ret 4): `0x56_E900(arg)`, then `0x56_DE40` on ECX; its EAX returns.
- 0x5843d0 (ECX ctx {+4 object}; returns 1): OperateFn 11. Mode 0 (or no object):
  mode 1 and object +0xc4 &= ~2; modes 1 and 2: mode 0; other modes: nothing.
- 0x584820 (ECX game, EDX player, one stack arg unit; ret 4; void): for a unit of
  class 0x151, p = the pointer `0x62_34F0` returns the address of; with a player
  given it needs p and the unit that `0x55_2F60(game, 0, *p)` finds to be that
  player; then `*p` = -1.
- 0x585120 / 0x5851e0 (EDX unit, one stack arg; ret 4; returns 1): value =
  `0x62_5D60(unit)` / `0x62_5D10(unit)` + (arg << 8), set (`0x62_7260`) on stats
  8 and 9 / 6 and 7.
- 0x585160, 0x585180, 0x5851a0, 0x5851c0, 0x585220 (EDX unit, one stack arg; ret 4;
  return 1): `0x62_72B0(unit, stat, arg, 0)` with stat 1, 2, 3, 0, 5.
- 0x585240 (EDI = seed holder, stack (ctx, row byte); ret 8): row >= count at
  0x732fac (21 rows of {function, chance, param} at 0x732eb0): returns 0 with the
  seed untouched. Else the 64-bit seed at +0x20 / +0x24 steps (lo * 0x6ac690c5 + hi,
  carry into hi) and roll = new lo % 100; roll >= chance returns 0; else the
  row's function runs (ECX ctx, EDX seed holder, stack param) and its EAX returns;
  `IsBadCodePtr` true halts line 0x10f5. The rows are the stat-point and
  mana / life setters above (chances 100, 5 / 10 / 15, 3 / 6 / 10), not traps.
- 0x5854d0 (ECX kept for the callee, EDX player, one stack arg unit; ret 4): by the
  unit's class low word: 0x50 and 0x5a call 0x5852e0 (ECX kept, EDX player id or
  -1, args unit id, 0, 2); 0x151 calls 0x584820 (EDX player); 0x98 sets mode 0; then
  `0x55_4190(player)` in each case.
- 0x585550 (EDX unit; void): class 0x151 as 0x584820 without the player test, else mode 0.

`objects_mode_calc.py`:

- 0x582800 (ECX, EDX, five stack args; ret 0x14): builds {ECX, EDX, 0, 0, a1, a3, a2, a4, a5}
  and returns `0x56_E970` on it.
- 0x582940 (ECX ctx {+8 unit}, EDX {+4 a, +8 b}): loss = (a * (stat 6 >> 8) / 100) << 8
  (unsigned divide); adds -loss to stat 6 and b * loss / 100 to stat 8.
- 0x583740 (EAX, ECX, EDX, stack (out, level); ret 8): out = `0x62_2560(EDX)`; ECX 0 halts
  line 0x963; then adds a percent: ((level - 1) * rec +0x19c + rec +0x198 + terms) *
  out / 100 (signed), where a type-0x26 `0x62_B400` result zeroes out first; a
  player (type 0, class index inside the table at `*(0x744304)`) then adds the
  class record's +0x3c.
- 0x583840 (ESI unit, EBX percent, one stack arg code; ret 4): EBX unchanged for codes
  0xb, 0x1b, 0x27, 0x29, 0x2b, 0x2d, 0x55, 0xab; 0x13: the 0x583740 result times
  EBX / 100; 0x15: stat 0x17 or 0x15 times EBX / 100; any other: that stat times
  EBX / 100 (signed divide by 100).

`objects_mode_operate.py`:

- 0x582610 (ECX ctx {game, object, player}; returns 1): OperateFn 17. An open object
  (mode other than 0) in mode 3 held by the player (`0x55_4D00`) goes to mode 1;
  a closed one: a busy player (`0x53_5060` = 1) stops; without a type-0x14 item
  (`0x58_25B0`) `0x55_3380`; with it, interact (mode 2), mode 3 and packet 0x58 {id}.
- 0x584420 (ECX game, EDX player, stack (type, id, out); ret 0xc): `*out` = 1, looks
  the object up, a player unit (type 0) not in reach, with a record +0x4c flag, or
  holding a cursor item (except class 0x10b) returns 0; OperateFn index byte (class
  record +0x1b3) >= 0x65 halts line 0xcf8; classes 0x79, 0x7a, 0x16 and empty table
  slots return 0; else calls table[0x732d18 + 4 * index] with ECX = {game, object,
  player, seed, class} and returns its EAX.
- 0x5845d0 (ECX game, one stack arg object id; ret 4): no object halts line 0xd37; in
  modes 0, 2, 5 tests the spot with `0x64_D800`; modes 2 and 5 switch to 5 when it
  is free and 2 when blocked (no call when already there).
- 0x584d00 (ECX ctx {game, unit, player}; returns 0): player not type 0 halts line 0xfb3;
  sets the unit flag byte |= 5; level 0x49 for class 0x64, data byte +4 for class 0x179;
  act >= 5 halts 0xfcb; drlg (game +0xbc + 4 * act) spot (none halts 0xfcd); nearest
  free spot (mask 0x1c09) then the warp `0x55_4EA0` (zero halts 0xfd9).
- 0x5852e0 (ECX game, EDX player id, stack (object id, item id, op word); ret 0xc):
  op 2 sends packet 0x58 {id, 1}, mode 0, stop; op 3 tests the item (class 0x98: item
  record code "hst "; else `0x55_EEA0`), fail sends byte 4; success sends 5 and a flag
  byte (1 for class 0x98, else the 0x585240 roll for item record +0x122); flag 1 goes to
  mode 1 (class 0x98: mode 2 and `0x59_DD80`; else the frame event), else mode 0.
  Missing player and object halts line 0x1109.
- 0x585580 (ECX game, EDX d, stack (id, byte); ret 8): game NULL halts 0x11dd. A class 0x3b
  object not already flagged: its data byte +4 = byte, flags |= 1, mode 3, a replacement
  made by `0x56_CF40` (NULL halts 0x11fb) with flags |= 3; a found record of another class halts 0x11ea.
- 0x585a80 (ECX unit A, EDX unit B, stack (a, b); ret 8): negative a returns 0; no spot from
  `0x55_5DA0` returns 0; else builds a zeroed 0x84-byte request and returns `0x55_8D90`.
- 0x585ce0 (ECX game, EDX unit; void): object event 9. Mode 1: re-queue in 10 frames. Mode 2:
  counter byte data +4 += 1; <= 1: `0x58_1680`, re-queue in 0x19 frames; else the drop
  `0x58_5B90`, on success mode 3 and a re-queue; mode 3: mode 4.

### ClientFn handlers (table 0x7277f0)

`FUN_004bdee0` dispatches the object's `+0x1b4` byte through the 19-entry
table at `0x7277f0` (function-ids.md); entry 0 is 0 and five more addresses
sit inside other rows' ranges. Eleven handlers had no name, no doc row and
no oracle. Each one arrives fastcall on the object in `ECX`, answers in `AL`,
keep their state in `+0x10`, their 64-bit seed in `+0x20`/`+0x24`, their
stamp in `+0xd4`, their compare word in `+0x44` and their handle in `+0xc`,
and drive the mode pair `FUN_00624690(object, word)` then
`FUN_00470610(object, word)`. Each row names the handler and what its body
does; `tools/emu/<name>.py` is the oracle.

| ClientFn | Handler | Name | Reading | Oracle |
|---|---|---|---|---|
| 1 | `FUN_004bdb90` | `clientfn_answer_one` | `MOV AL,1; RET`: no read, no call, no write | `clientfn_answer_one.py` |
| 2 | `FUN_004bd730` | `clientfn_seed_start` | one seed advance behind the one-shot `+0xc8`, stamp `seed & 0x3f`, state 1 plus the mode call when the stamp's low six bits are clear, `+0xd4 += 1`, and in state 2 a second advance adds `seed & 0x3f` and returns to state 0 | `clientfn_seed_start.py` |
| 3 | `FUN_004bd7c0` | `clientfn_seed_start_reset` | the same body, then `FUN_004cb460(object)` on each of its paths | `clientfn_seed_start_reset.py` |
| 4 | `FUN_004bd860` | `clientfn_phase_draw` | past the stamp, a draw in `[0x1b58, 0x2ee0)`, the record's `+0x12e` into `+0x44`, the pair with 3 then 0; in state 3, `+0x44` against `record->+0xe4 - 0x100` (signed) copies `+0x129` and calls the pair with 0, then the state reset | `clientfn_phase_draw.py` |
| 5 | `FUN_004bd900` | `clientfn_phase_bits` | past the stamp, a draw in `[0x59d8, 0x80e8)`, the record's `+0x12e` into `+0x44`, then a second seed advance whose low bit picks the pair word (3 or 4); in states 3 and 4, `+0x44` against `record->+0xd8 + state*4 - 0x100` (signed) copies `+0x129` and calls the pair with 0, then the state reset | `clientfn_phase_bits.py` |
| 6 | `FUN_004bd9c0` | `clientfn_phase_gap` | the same shape with `[0x4e20, 0x7530)`, the pair word fixed at 3, no second draw, and the tail test an equality from state 3 up | `clientfn_phase_gap.py` |
| 7 | `FUN_004bda60` | `clientfn_rearm_10s` | state 0 past the stamp re-arms at `time + 0x2710` with the record's `+0x12a` in `+0x44` and the pair (1, 0); later states draw in `[0x1194, 0x1d4c)` and call the pair with 0 | `clientfn_rearm_10s.py` |
| 9 | `FUN_004bdba0` | `clientfn_elapsed_gate` | a zero stamp or a gap of `0x3e8` ms or less answers 1; past that, the distance `FUN_006416d0(object, player)` above `0x19` calls `FUN_00465f00(object->+0xc, 2)` and answers 0 | `clientfn_elapsed_gate.py` |
| 10 | `FUN_004bdb00` | `clientfn_rearm_3s` | the same body as ClientFn 7 with `time + 0xbb8` and `[0x9c4, 0x1d4c)` | `clientfn_rearm_3s.py` |
| 13 | `FUN_004bdc10` | `clientfn_release_object` | five gates (a busy state, a null client player, the two `0x4b32d0(0x27, 0/4)` handles, and a `0x6416d0` distance of 0x19 or more), then the player's `+0x2c` freed, `0x481030(0x13, player, 2, handle, 0)` and the pair with 2 | `clientfn_release_object.py` |
| 16 | `FUN_004bde00` | `clientfn_compare_advance` | in state 1 only, `+0x44` equal to the record's `+0x12a` shifted into the high byte moves the object to state 2, clears `+0x44` and calls the pair (0, then the mode call) | `clientfn_compare_advance.py` |

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_004bd650` | object command 3 / 0x15 -> the shrine row's function and sound from 0x6da8c0 | calls the effect where the object is operated (World::operate): no {fnA, fnB, overlay, overlay, sound} table |
| `FUN_00550140` | InitFn 11: the portal object's data names its act's town, mode 1's end filed; d2d's portal_mode by time | its portals are pairs in World::portal (an end's twin is end ^ 1): no unit link, no state 0x62 with stats 0x161 / 0x162 |
| `FUN_00553720` | a portal's twin unit by +0x98, its room brought up first | its portals are pairs in World::portal (an end's twin is end ^ 1): no unit link, no state 0x62 with stats 0x161 / 0x162 |
| `FUN_00621c30` | sets unit +0x94 / +0x98 and the state that tells the client | its portals are pairs in World::portal (an end's twin is end ^ 1): no unit link, no state 0x62 with stats 0x161 / 0x162 |
