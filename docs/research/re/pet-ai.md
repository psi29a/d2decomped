# The pets' AIs

Pets are monsters with an owner (AI control +0x28, the owner's id +0x2c;
FUN_0058f0d0). Their MonStats AI picks a row of the AI table at `0x73ca20`
(16-byte rows: think, init, a count, a special):

| MonAI | name | think | MonStats rows |
|---|---|---|---|
| 67 | NecroPet | `0x5e4cf0` | claygolem, bloodgolem, irongolem, firegolem, valkyrie, necroskeleton, necromage (wolf, bear unused) |
| 86 | Hydra | `0x5e9e60` | hydra1..3 |
| 88 | 7TIllusion | `0x5ea080` | seventombs |
| 101 | AssassinSentry | `0x5ea3d0` | the Assassin's traps |
| 102 | BladeCreeper | `0x5ea540` | bladecreeper |
| 103 | InvisoPet | `0x5ea7a0` | invisopet |
| 104 | DeathSentry | `0x5ea980` | deathsentry |
| 105 / 106 | ShadowWarrior / ShadowMaster | `0x5eafa0` / `0x5eb970` | |
| 107 | Raven | `0x5ecc10` | druidhawk |
| 108 | DruidWolf | `0x5ed710` | spiritwolf, fenris (row 0x1a4 → `0x5ecee0`, else `0x5ed2a0`) |
| 109 | Totem | `0x5ed9e0` | spiritofbarbs, heartofwolverine, oaksage |
| 110 / 111 | Vines / CycleOfLife | `0x5ec6c0` / `0x5ec8c0` | plaguepoppy; cycleoflife, vinecreature |
| 112 | DruidBear | `0x5ed730` | druidbear |

Traced and built: NecroPet (below, `necropet_think`) and Hydra, Totem,
Vines, CycleOfLife, AssassinSentry, DeathSentry, BladeCreeper, Raven,
DruidWolf, DruidBear, ShadowWarrior and ShadowMaster with their inits
(`components/rules/ai/pets.hpp`, "The other thinks" and "The Shadows").
InvisoPet, 7TIllusion and Buffy aren't any player skill's summon.

The player's other summons have AIs outside that list: Decoy's dopplezon
is MonAI 1 Idle (think 0x5b0cd0: stand 200 frames, FUN_005de080(0xc8))
and Bone Wall's / Bone Prison's bonewall MonAI 84 BoneWall (row
0x73ca18 + 84 x 16: init `FUN_005e0390`, think `FUN_005e0400`). The init
sets AI control +0x14 to the frame + its Skill1's Param2 (skill record
+0x14c; bonewall's Skill1 is Bone Wall, Param2 600; the frame alone
when Skill1 has no record); the think, once the frame is past it, puts
it in mode 0 (DT, `FUN_005ddfc0(0, 0, 0)`), else stands 15. Its first
think is 25 frames after it's made (`FUN_0056d940`, 0x56d9..:
`FUN_005417d0(2, frame + 0x19)`), so it dies on the first think after
600 frames: frame 25 + 15 x 39 = 610. Neither ever fights.
`tools/emu/bone_wall_end.py` runs the init and the think;
`test_bone_wall_end` holds d2d's end frame to theirs.

## NecroPet (FUN_005e4cf0)

`FUN_005e4cf0(ECX game, EDX pet, [8] AI params)` drops the pet's events of
type 2 (`FUN_00540e60`), then runs `FUN_005e4ac0` when AI control +0x14 is
set, else `FUN_005e4830`. +0x14 is written only by `FUN_0058ec00` from a
talk (`FUN_00548b00` case 1, C→S 0x59 `FUN_0054ca10`: 0x28), so a pet
always takes `FUN_005e4830`.

### FUN_005e4830

`tools/emu/ai_necropet_owner_distance.py` compares the distant-owner follow
and teleport branches against `necropet_think` over 72 cases, including the
29 and 50 distance boundaries and three velocity pairs. Owner lookup,
distance and the follow action are hooked; closer-owner and failed movement
paths are not checked. From the worktree root with `GAME_EXE` set to stock
1.14d:

```sh
mkdir -p build/ai-necropet-distance
uv run --no-sync --project tools/emu python tools/emu/ai_necropet_owner_distance.py --cpp > build/ai-necropet-distance/cases.cpp
c++ -std=c++23 -Icomponents -Icomponents/rules -Icomponents/d2s -Icomponents/txt build/ai-necropet-distance/cases.cpp build/components/rules/librules.a -o build/ai-necropet-distance/cases
build/ai-necropet-distance/cases > build/ai-necropet-distance/cases.txt
uv run --no-sync --project tools/emu python tools/emu/ai_necropet_owner_distance.py --cases build/ai-necropet-distance/cases.txt --exe "$GAME_EXE"
```

1. No owner: if the AI control's +0x1c (the owner's id, refreshed every
   think) still finds a unit, `FUN_005e3ea0` mode 3, else stand 10.
2. Gap to the owner (`FUN_005dc380`, the pet's size) over 50: mode 3 (a
   teleport into the owner's room). 29 or over: mode 0, at pace
   MonStats Run (+0x34) × 100 / Velocity (+0x32) − 100 (100 when that's
   over 99 or Velocity < 1; it can be negative).
3. The foe: `FUN_005dd7f0` (for a good monster: mode 5, the primary else
   the secondary) — dropped when its +0xc4 bit 30 is set — and again
   through `FUN_005dde50` (only if within 0x18). One 6 or nearer by the
   search is kept; else the first one when its gap is under 0x24. Then
   `FUN_005dc640` must find a clear line, else no foe.
4. `seed.step() % 100` (raw, not `FUN_0045c390`): under 15 lets
   `FUN_005e45d0` stay put (and its reach is 8, else 7).
5. `FUN_005e45d0(foe, owner, in melee, ctx, stay, reach)` returning 1 ends
   the think.
6. A foe, outside town: in melee, `rand(100)` over 0x4f stands 10, else
   `FUN_005ddf90(4, foe)` (A1 at it). Out of melee: pace (0, 0, 0xc) then
   `FUN_005ded40(foe, 7)`: path type 0xd, a walk (mode 2) at the unit, 1
   off. When that can't set off (`FUN_005deb60` flags 7): AI flag 0x40
   (`FUN_005dd230`: the next search needs sight), then 70 in 100 a wander
   of 4 (`FUN_005de200`), else stand 10.
7. No foe: wander 4 about itself (`FUN_005df400`).
   `tools/emu/offset_walks.py` holds d2d's offsets and seed to its own, and
   to `FUN_005df680`'s about the target.

### FUN_005e45d0 (follow or fight)

`reach += owner's pets / 2` (`FUN_00574f40`: the counts in player data
+0x44's per-pettype list), 36 at most.

- Within 1 of the owner, the owner standing (mode 1) and not in melee:
  mode 5.
- A foe and not in town: over 0x50 off mode 3, else 0 (fight).
- Else mode 2; 0 when the owner walks, runs or walks in town (2, 3, 6),
  or its path's target (+0x10, SP1) differs on both axes from the target
  the path was last worked out to (+0x18, SP3, written by FUN_00649970):
  a new target not yet planned; 1 on
  another spawn area (`FUN_0061b130`: the area id at a point, which carries
  across rooms and levels; monsters.md "The act in one game") or over
  reach; 3 over 50.
- Within 0x1c (`FUN_005dc5c0`, no size) of where the owner last arrived
  through a warp (player data +0x148 / +0x14c, written by `FUN_00554ea0`):
  1 under 30 off, and 2, become 4.
- `stay` and mode 2: return 0. Else `FUN_005e3ea0(owner, pet, mode, 0, 0,
  reach)`.

### FUN_005e3ea0 (after the owner)

The merc's `FUN_005e3930` grown: `(ECX game, EDX owner; pet, mode, run,
pct, reach)`. A walk is `FUN_005dee50`, a run `FUN_005deeb0` (a walk in
state 0x3c, Decrepify: traced against stock 1.14d,
`tools/emu/ai_pet_decrepify_probe.py`; `rules::PetView::slowed`). Returns
1 when a move set off. Mode 1's "once" extra call
below (`SetCombatAndMonStats`'s ctx) goes through the same
`FUN_005a6190`/`GetAiParamFromUnit` getter as the merc's (`merc-ai.md`
"Following"); the other modes' pace is a plain argument.

- **0**: as the merc's (8 off the owner's path end ahead of it, round the
  compass on the owner's level, pace (pct, 0x28)), each spot then the
  halfway point from the pet. None: wander 4 about the pet; with `run`,
  run halfway to the owner; walk halfway; walk to the owner
  (`FUN_005ded90`, its result returned).
- **1**: the owner walking: pace (0, 100) to its path end, then halfway.
  Then the pace is `pct`, else rand(40) + 40 on the pet's seed, and the
  footsteps as the merc's (newest first; a spot with x or y 0 skipped;
  type 0, 0xf, once 1); none: wander a quarter of the gap (4 at least,
  pace 0xf).
- **2**: rand(100) under 10: wander rand(3) + 3, then pace (0, 0x28) to
  the owner's path end. Then stand 15.
- **3**: `FUN_0054dc40` finds a spot in the owner's room
  (`FUN_00554ea0`), the pet stands 5.
- **4**: the owner's pets within 2 of this one (`FUN_00574de0` with
  `FUN_005e3900`): `FUN_00574de0` (owner in EDX, 0x5e3d92 / 0x5e44c9)
  walks every PetType row from 1 of player data +0x44, a node's unit
  found by id (`FUN_00552f60`), skipping a node with bit 0 set;
  `FUN_005e3900` counts each but the pet itself (the context's +0, ESI)
  with `FUN_005dc380(pet, unit)` under 2 (+8) and keeps the last (+4),
  which no caller reads: only `count >= 1` is tested (0x5e3da5 /
  0x5e44dc). The merc is row 7 ("hireable"): `FUN_00573270` binds it with
  `FUN_00575e90(merc, 7, ..)`, so it crowds a pet too
  (`Fight::pet_crowd`). Any: reach away from the owner on each axis
  (`FUN_005defe0`, pace steps reach when over 5), else wander reach. Then
  stand 15.
- **5**: path type 7 (`FUN_005de190` maps type 1 to 7), reach about the
  owner (`FUN_005df530`), reach away, pace (0, 0x28) to its path end.

### The line (FUN_005dc640)

`(ECX pet, EDX foe)`: k = 2 / 3 / 4 by their gap (under 3 / 11 / 25,
else 3), signed toward the pet on each axis (sx, sy). Lines
(`FUN_006229f0(pet, x, y, 0x805)`: `FUN_00622920` from the pet's size to
a size-2 end) to the foe, to (fx − sy, fy + sx), to (fx + sy, fy − sx);
the first clear one returns 1.

### Checked

- `tools/emu/necropet.py` runs FUN_005e4cf0 natively on random setups
  (owner, path, footsteps, arrival, pets, crowding, levels, town, a foe in
  or out of melee, a clear line or not, which moves find a path): 20 000
  cases, all equal to the port, effects and seed; `--dump` gives
  `tests/monsters/test_monster_ai.cpp`'s 40 cases.
- `tools/emu/pet_line.py` runs FUN_005dc640 on random walls: 1 500 cases,
  all equal.
- Port: `components/rules/ai/pets.hpp` (`necropet_think`, `pet_line_clear`),
  run by `Fight::necropet_turn`.

## The other thinks

Each runs on what `FUN_005b1740` (the AI driver) hands it: AI params [0]
the AI control (+0x14 / +0x18 / +0x1c kept between thinks), [2] / [5] /
[6] the driver's target, its distance and in melee, [7] the MonStats row.
aip1..5 are MonStats +0x56 / +0x5c / +0x62 / +0x68 / +0x6e by difficulty
(game +0x6d). "Follow" is `FUN_005e3ea0`, "decide" `FUN_005e45d0` (above).
Distances: `FUN_005dc380` (gap, the first unit's size) and `FUN_006416d0`
(each axis less half of both sizes; (short + 2 × long) / 2).
`FUN_005ddc30`'s foe (the thinks below that call it) is not the driver's
mode 5 one: the skill-set target (`FUN_005dd610`) when there is one, else
`FUN_005dd0b0` mode 6 (`FUN_005dcbd0`, monster-ai.md "Second target"): the
near rooms' units, each room's newest first, its enemies, alive, out of
town, distance (`FUN_005dc380`) under 0x31 with the line from them tested
(mask 4) always, threat 2 or more the primary, else the secondary; then
`FUN_005dd510`, which skips only a player searcher: a pet asks the type 2
path test (`rules::path_found`) as the merc does.

- **Hydra** (`0x5e9e60`): past its last frame (+0x14) it dies
  (`FUN_005ddfc0(0)`); the driver's target under 25 off, a seed step % 100
  under 60 fires Skill1 (`FUN_005dead0`); else stand 10.
- **Totem** (`0x5ed9e0`, Oak Sage, Heart of Wolverine, Spirit of Barbs): the
  search's foe within 24 in melee, step % 100 under aip1: 6 away from it
  (`FUN_005defe0`, flag 1). Step % 100 under aip2 forgets the foe. Over aip3
  from the owner `FUN_00554ea0` teleports it into the owner's room (then
  stand 25); over aip4 it follows as the owner moves (mode 0, pace 60 when
  running). Then decide (reach 6), else stand 25.
- **Vines** (`0x5ec6c0`, Poison Creeper): aip5 or more from the owner,
  follow mode 3; in town decide, else stand aip3. `FUN_005ddc30`'s foe
  under aip2: decide; a foe in state 2 (poisoned) or with poison resist
  (stat 0x2d) 100 it leaves aip4 away; out of melee a walk at it
  (`FUN_005dec80` flags 7); in melee Skill1 every aip1 frames (+0x18).
  Else stand aip3.
- **CycleOfLife** (`0x5ec8c0`, Carrion Vine 0x1aa, Solar Creeper 0x1ab):
  aip5 from the owner, mode 3. The driver's target unless dying
  (`FUN_005541b0`). A corpse (`FUN_005d2f80`, handed the vine in EDX at
  0x5ec9dc) within Skill1's aurarangecalc (Skills +0x64: CorpseCycler /
  VineCycler 10) held to 5..50 of the vine itself, by whole subtiles
  (`FUN_0065aa40`, 0x65aadd; `tools/emu/pet_corpse_reach.py`), under aip2 off: decide; in melee of it, with the owner's
  life (stat 6 < `FUN_00625d10`) or mana (stat 8 < `FUN_00625d60`) short,
  Skill1 in mode 8 every aip1 frames. Else hit by the target, rand(100)
  under 25 aip4 away from it; no corpse stand aip3; else a walk at it.
  The cast (start 63, FUN_005d2a10, its MonStats skill CorpseCycler /
  VineCycler) takes the corpse its path is at without state 0x76, puts the
  state on and makes the skill's srvmissilea from the owner at it (recycler
  delay / vine recycler delay). That missile's do (29, FUN_005afd70: life;
  33, FUN_005afec0: mana) on its Param1th frame (45): the owner alive and
  under its max in whole points takes MulDiv(max, calc1, 100) (dm12: 3..12 %,
  1..8 %) at the missile's level, up to the max (0x5afe5f), then the row's
  overlay (+0x36). d2d: `Fight::pet_cast`, `Fight::missile_tick`,
  `test_recycler_heal`.
- **AssassinSentry** (`0x5ea3d0`, init `0x5ea290`: +0x14 the frame,
  +0x18 -1, run as the pet is made: `FUN_0056d940` -> `FUN_005b0e00`) and the trap
  shots `FUN_005ea2b0`: no owner, the owner in town, or +0x18 shots spent
  (Skill1's calc when below 0) and it dies. `FUN_005ddc30`'s foe under aip4:
  rand(100) under aip1 a shot (Skill1 in its skill's mode,
  `FUN_00644360`), a shot spent; else stand aip2; no foe stand aip3.
- **DeathSentry** (`0x5ea980`, init `0x5ea290` as AssassinSentry's, so its
  last corpse (+0x14) starts as the frame it was made): no skill level, nothing. A corpse (`FUN_0056e390`) not blown last
  (+0x14) within half the radius (`FUN_004cc7c0`) of the foe: Skill1 in
  mode 9. The foe under aip4, rand(100) under aip3: Skill2 in mode 0xe.
  Else stand aip2.
- **BladeCreeper** (`0x5ea540`, init `0x5ea510`: -1, 1, 0; Blade Sentinel): +0x14 its last frame
  (Skill1's calc on); past it, dies. Its missile is made once (+0x1c,
  `FUN_0056ede0`). It walks (path type 0xf, 20 steps) to one end of its line
  (`FUN_0058ee80`'s record: +0x18 0 takes the end at +0xc / +0x10 first, else
  the end at +0x14 / +0x18), flipping +0x18 when one fails;
  else 5 about the owner (`FUN_005df530`; with no owner `FUN_005de200(2)`),
  else stand 5. No line: stand 3.
  d2d starts it at -1, 1, 0 (`Fight::summon_one`, `rules::blade_sentinel_init`,
  FUN_005ea510 read at 0x73d07c). The cast (do 44, `FUN_005d6020`, EDI the caster)
  makes it through `FUN_005d5e10`, gives it the caster's level (stat 0xc, 0x5d60c3),
  puts it on the caster's subtile (`FUN_00554ea0`, 0x5d60e7) and files its line
  (`FUN_0058ef40`: +0xc / +0x10 the caster's subtile, +0x14 / +0x18 the point).
  Its blade (0x5ea660) is `FUN_0056ede0` with EDX the owner, so its damage is the
  player's, and `FUN_00621ce0` makes the pet the unit it rides (missile do 20).
  d2d: `Fight::blade_sentinel`, `Fight::pet_blade`, `blade_sentinel_think` dispatched
  in `pet_think_turn`; `tests/game/test_blade_sentinel.cpp` runs the cast in a game,
  `tests/test_blade_sentinel_init.cpp` holds the three values.
- **Raven** (`0x5ecc10`, init `0x5ecb70`: +0x14 -1, +0x18 aip3 + 1, +0x1c
  a seed step's low bit): +0x14 its hits (-1 at first: owner's current Skill1
  level through `FUN_004efcb0`, `Param5 + (lvl - 1) * Param6` or 0 at
  `lvl <= 0`, else 3 without Skill1); 0 on a later think and it dies
  (`FUN_0057ccb0`). Its summon do (`FUN_005c6910`, srvdofunc 114) clears
  unit `+0xc4` bit 2 (`0x5c6a06`, untargetable) and zeroes stat `0x4a`
  hpregen (`0x5c6a0d..0x5c6a14`) before forcing `max(calc2, 1)` (`0x5c6a29`);
  `tools/emu/raven_summon.py` traces `FUN_005c6910`, `FUN_005ecb70`,
  `FUN_005ecc10` and `FUN_004efcb0` natively. Over 50 from the
  owner mode 3, over 28 mode 0. The driver's target past the +0x18 frame,
  rand(100) under aip4 and under aip5 off: in melee a swing (a hit spent,
  +0x18 = frame + aip3 × 10), else a walk at it. Between aip2 and aip1 off
  the owner it circles it (`FUN_005ecbc0`: path type 5 or 6 by +0x1c, 4
  steps, at the owner; a failure flips +0x1c and tries the other). Else
  (aip1 + aip2) / 2 off the owner on the line to itself (`FUN_005de6f0`),
  else follow mode 1.
- **DruidWolf**, Spirit Wolf (`0x5ecee0`, row 0x1a4): in town decide, else
  stand 33. The foe: the search's within aip4 with a clear line, else
  within aip4 by gap when the line *isn't* clear (as written). Over 50 from
  the owner Skill1 ("Teleport 2") at its spot, wait 10. Over aip5 a run
  after it (mode 0, pace 100); over aip3 after it as it moves. Decide
  (staying, 6). A foe: in melee a swing, wait aip1; one the owner has
  within aip4, a run at it (`FUN_005ded20`; a walk in state 0x3c) at the
  pet's pace; else over 10 from the owner it keeps 6 off it
  (`FUN_005de4e0`, 8 a move); else stand 15. No foe: rand(100) under aip2
  wander 10, else stand 15.
- **DruidWolf**, Fenris (`0x5ed2a0`): as the Spirit Wolf with Skill2 for the
  teleport, the fallback needing the clear line, and no foe past aip4 when
  pet and foe are both over aip4 from the owner. Its rage (Skill1, not in
  state 0x8a; with a foe and +0x14 clear only rand(100) under aip3): a
  corpse within 10 of Fenris itself, by whole subtiles (`FUN_005d2f80`, handed
  the pet in EDX at 0x5ed5c3; the owner it is also passed goes unread) under aip4 / 2 off, in
  melee Skill1 at it; out of melee a run at it (+0x14 1, +0x18 its id).
  Skill1 is fenris rage (Skills.txt 314, srvdofunc 137, `FUN_005d26f0`):
  the caster's +0xc4 gets 0x40; the unit cast at (`FUN_00553540`), if
  `FUN_00645590` passes (a corpse in DD it may raise), takes state 0x68
  (used) and `FUN_0064c040`, and the skill's aurastate (+0x80,
  fenris_rage, state 0x8a) goes on Fenris through `FUN_00570590`: auralen
  par1 (500 frames) with damagepercent par2 (100). d2d: `Fight::pet_cast`
  (a buff), `PetScene::raging`.
- **DruidBear** (`0x5ed730`): over 50 mode 3, over 28 mode 0 pace 100, over
  18 after the moving owner. The foe within 28 with a clear line (or by
  gap). Out of melee a walk at it (rand(100) under aip2 at the pet's pace,
  40 steps); in melee rand(100) under aip3 Skill1 as a sequence
  (`FUN_005de000`, mode 0xe), else a swing and wait aip1. Else stand 15
  within 16 of the owner, else follow.
- **ShadowWarrior** (`0x5eafa0`): no owner, stand 100. +0x18 (the mana
  load) drops by aip4 + 1, back to 0 under 0 or over aip8(H) × 64 (MonStats
  +0x84; aip8(NM) is +0x82, both read whatever the difficulty; shadowwarrior
  has 5 / 64). The driver's target unless over aip1 off, or the owner over
  aip2 off; decide (reach 6). With a target and an owner with both a left
  and a right skill (`FUN_00620190` / `FUN_006201d0`: the skill list's +8 /
  +0xc): one at random (rand(2) set: the left); in melee
  rand(100) under aip3 − 2 × +0x1c (5..100) takes Attack instead. Not
  usable (`FUN_005ead50`), the other; not that either, Attack (given by
  `FUN_00647280` if missing). `FUN_005ead50`: the skill's class
  (`FUN_00645040`) the owner's and its AI type allowing it
  (`FUN_005eabf0`); Attack then always; else rand(100) over 100 − mana ×
  160 / 100 fails, the frame before +0x14 fails, +0x18 held in aip8(NM)
  (1..128) .. aip8(H) × 32 (1..256), rand(+0x18) over rand(100) passes, and
  +0x18 grows by (320 − +0x1c) × mana / (+0x1c + 100). A missile kind
  (`FUN_00645460` 1) out of melee runs at the target (`FUN_005ded20`); else
  the skill in its mode (`FUN_00644360`) and +0x14 = frame + calc / 3 + 18.
  Else stand 25.

Checked: `tools/emu/pet_ais.py` runs each in game.exe with the follow /
decide answers, searches, gaps and skills from random setups and every
move down to `FUN_005a7c20`: 1 500 cases each, all equal (log, AI control,
seed). Its `--dump` writes `tests/pet_ais_cases.inc`, which
`tests/monsters/test_monster_ai.cpp` replays through the C++ (up to 16 an AI: the
literal stays under 64 KB). d2d runs
them in `Fight::pet_think_turn` / `pet_cast`.

### What a pet's think makes in a town

A revived monster runs its own MonStats think (`FUN_005c55c0` swaps no AI).
What that think makes goes through `FUN_005b2a00`, which has no town test, so
it is made in a town as anywhere. In a town no unit is an enemy (`FUN_005dc970`:
alive and out of town), so a think that wants a foe makes nothing there; one
that makes without one does. d2d keeps a monster list for a town as for any
level (`Fight::enter`, from the game's start in the camp: `World::new_game`):
the young go into it, think there (`World::tick_level`'s `monsters_about`),
and are there again after leaving and coming back (`test_pet_young_town`).

## The Shadows

AI table rows 105 / 106 (`0x73ca18` + ai x 16: a count, the init, the
think, the other think; `FUN_005b0e00` calls +4 and installs +8):
ShadowWarrior init `0x5eaf50`, think `0x5eafa0`; ShadowMaster init
`0x5eb490`, think `0x5eb970`. (Read from `0x73ca20`, as this page once did,
each row's "init" is the next row's: that gave the Warrior the Master's
init and the Master the Raven's.) Both read
MonStats aip slots by fixed offset as well as by difficulty: +0x56..+0x60
are aip1 (N, NM, H) and aip2 (N, NM, H), +0x80 aip8 (N) is the summoning
skill (268 Shadow Warrior, 279 Shadow Master), +0x82 / +0x84 aip8 (NM / H).

### Their skill lists

A new monster (`FUN_004ae8d0`, Monster.cpp) gets each MonStats Skill1..8
(+0x170) with Sk*lvl (+0x198) above 0 at Sk*lvl + DifficultyLevels
MonsterSkillBonus (row +0x10, `FUN_00611d30`), its mode Sk*mode (+0x180,
`FUN_00644340`). Both Shadows' rows list Fists of Fire, Blade Fury, Blades
of Ice, Dragon Claw, Dragon Flight, Claws of Thunder (their seq_sw*
sequences) and Attack (A2), at level 1. A skill joins the list's tail
(`FUN_00647110`, mode: Skills.txt monanim +0x11 for a monster, anim +0x10
for a player); giving one it has sets its level (+0x28, `FUN_00647280`).
The Shadow Warrior gets nothing more as it's made: its init (`FUN_005eaf50`)
gives no skills, nor does do 49 (`FUN_005d6e70`: stats `FUN_005d6cf0`, gear
`FUN_005d6b60`), nor Skills.txt (no sumskill). MonAI 143
ShadowMasterNoInit has the Master's think with init `0x5eb5c0` (not read;
no monster uses it).
A handle's kind (`FUN_00645460`) is Skills.txt range (+0x14: none 0, h2h
1, rng 2, both 3, which counts 2 with a missile weapon and 1 else); its
mode `FUN_00644360` (+8).

### ShadowMaster's init (FUN_005eb490)

AI control 0, 0, 1. With an owner that is a player: +0x1c its level, with
bonuses, in the skill aip8 (N) names (`FUN_006439f0`, `FUN_006442a0(.., 1)`).
Attack (given at level 1 if missing, `FUN_00647280`) goes on both hands
(`FUN_00643bc0` / `c50`). Then each skill of the owner's class
(`FUN_00451f60`, `FUN_00646140` / `FUN_006460f0`) it may have
(`FUN_005eab20`: no Skills.txt `summon`, or one that isn't this monster and
whose `pettype` isn't this pet's, `FUN_00574a20`) at the owner's hard points
/ 2 + +0x1c / 2, 1..24 (`FUN_005eb420`; none counts 1).

### ShadowWarrior's init (FUN_005eaf50)

+0x1c 1; with an owner (any, unlike the Master's player test) that has the
skill aip8 (N) names, its level with bonuses (`FUN_006439f0`,
`FUN_006442a0(.., 1)`). +0x14 / +0x18 stay as `FUN_005b0e00` cleared them.
Each think (`0x5eafa0`) gives itself the owner's left and right skills at
+0x1c / 3 + their level with bonuses / 2, at least 1 (`FUN_005eaf00`).

`tools/emu/ai_shadow_hand.py` compares this calculation against d2d's
`shadow_hand_level` over 5,002 nonnegative inputs, including no owner. The
skill-level lookup is hooked; skill lookup and other think behaviour are not
checked. From the worktree root, with the emulator environment set up and
`GAME_EXE` pointing to stock 1.14d:

```sh
mkdir -p build/ai-shadow-oracle
uv run --no-sync --project tools/emu python tools/emu/ai_shadow_hand.py --cpp > build/ai-shadow-oracle/cases.cpp
c++ -std=c++20 -Icomponents -Icomponents/d2s -Icomponents/txt build/ai-shadow-oracle/cases.cpp build/components/rules/librules.a -o build/ai-shadow-oracle/cases
build/ai-shadow-oracle/cases > build/ai-shadow-oracle/cases.txt
uv run --no-sync --project tools/emu python tools/emu/ai_shadow_hand.py --cases build/ai-shadow-oracle/cases.txt --exe "$GAME_EXE"
```

### ShadowMaster's think (FUN_005eb970)

Its row's P56..P60 below are the fixed aip slots above; "rand(P5c)" is
rand(aip2 (N)). The driver's target, distance and melee are AI params [2]
/ [5] / [6]; distances are squared subtiles (`FUN_005b0bd0`).

1. No skill list (+0xa8): stand 100.
2. Over P60 from its owner: decide (no foe, reach 6).
3. +0x14 above 0 (a repeat): the pet's own target (`FUN_00553540`) if any,
   else the driver's; none clears +0x14 / +0x18; else +0x14 − 1 and cast
   +0x18 at it (the cast below).
4. The driver's target over P5e off, or none: each skill it has, by
   aitype — 1 with an aurastate it isn't in (one of its State group on:
   only rand(100) < 4), 60 in 100: cast it at nothing (a kind-1 skill out
   of melee walks instead, `FUN_005ded00(0, 4)`); 6 with no left skill
   (`FUN_00620190`), 20 in 100 it becomes the left skill (`FUN_00643bc0`).
5. With an owner: the owner's target, if not dying and a foe
   (`FUN_00554200`), becomes the target (the helper). Within 12 of the
   owner: decide on the target. No target: stand 25.
6. In melee, rand(100) under aip3 − 2 × max(+0x1c, 1) (5..100): Attack.
7. The scan (`FUN_005dd0b0` mode 1, `FUN_005eb6d0` on each unit; below).
   Out of melee the target becomes the helper, else the closest foe to the
   owner, else the last one worth chasing within 32. Not worth chasing
   (`FUN_005eb650`, below): its owner instead when not dying and within 32.
8. Over 3 foes within 10 and rand(32) < 2 × that: over 6 from the owner,
   run to it; else 8 away from the target (`FUN_005df140`, path type 0xf).
9. Each skill scores aibonus + reqlevel / 4 + its level − (the target's
   resist to its EType: none 36 damage, fire 39, light 41, magic 37, cold /
   12 43, poison 45) / 10, then by aitype (near: the closest foe's
   squared distance ≤ 25; `all`: foes within 32; d²: to the target):
   - 1 (with its aurastate on, or none): −6 if near; −10 with another of
     its State group on, else +10; + rand(P5c); at itself.
   - 2 (not in its aurastate, the target not in auratargetstate): −10 if
     near; + rand(P5c).
   - 3: −2 × the side's traps when over 5; −7 if near; −10 under 3 foes;
     + all × 3 − 9 + rand(P5c).
   - 4 / 12: −10 past P56² off; + P58; +10 in melee or within 5. A
     progressive skill (Skills.txt flags bit 2, a charge-up) in its
     aurastate: the state's aurastat1, its charges (`FUN_006256b0` /
     `FUN_00625d00`), adds to a running sum and 3+ drops it. 4: + P5a with that flag, else −10 when P5a > 0 and
     it holds no charges (`FUN_0063a2b0`), else + sum × 4 + 3. 12: only at a monster whose
     MonStats Drain (+0xa0) by difficulty is 25+; + 8 under 75 % life, + 12 more
     under 50 %. + rand(P5c).
   - 5 / 11: only with a clear line (`FUN_00622aa0` mask 4); dropped when
     there's no srvmissile, a srvmissilea with Range ≥ 0, and the target's
     squared distance is at least (Range − 1)²; −5 each
     if near, within 5, or holding charges (`FUN_0063a2b0`); + rand(P5c); 11 + all × 3.
   - 6: rand(100) under 20 (6 with a left skill): it becomes the left skill.
   - 7: life over 66 %: dropped; + rand(P5c) + 10 (+20 under 45 %), at no
     unit (bug #17). 8: likewise ×2 (×4 under 45 %), at itself.
   - 13: + P58; −5 when P5a > 0 and it holds no charges (`FUN_0063a2b0`), else + the sum.
     Under 50 % life or over 3 foes near, with the owner's closest foe and
     under 4 near the owner and that foe over 5 off: +20 at it. Else under
     5 off dropped, over 18 off +10. + rand(P5c).
   - else nothing.
   A skill joins the list only beating the last one's score (the list
   starts with Attack at the target, score 0).
10. From the last: a seed step whose low 2 bits aren't 0 tries it (melee by
    `FUN_00622c40`). Cast (`FUN_005eb8b0`): not at its owner or itself;
    it has the skill (`FUN_006439b0`); a unit target must be targetable
    (+0xc4 bit 2) and the pet out of town; kind 1 out of melee walks at it
    (`FUN_005ded00(target, 4)`), else the skill in its mode. A srvdofunc 19
    skill (the channelled Inferno, Arctic Blast) cast is repeated: +0x18 it,
    +0x14 25.
11. Attack at the target, else stand 15.

**The scan (FUN_005eb6d0)**, skipping itself and the dying: its side's
traps (`FUN_00650d70`, MonStats id 0x19a..0x1a0 but 0x19e) count [8].
Else targetable foes: by squared distance to the owner, ≤ 100 count [6]
and the closest is [4] / [5]; within 1024 of the pet count [7], ≤ 100 [3],
the closest [1] / [2], and one worth chasing is [9] (the last).
**Worth chasing (FUN_005eb650):** a monster, not dying, whose MonStats
flags aren't npc but are killable, and boss, primeevil, or a
superunique / champion / unique (monster data +0x16 & 0xe).

The Assassin's skills' aitypes: 1 Quickness (Burst of Speed), Fade, Venom,
Blade Shield; 2 Cloak of Shadows; 3 the sentries, Shadow Warrior / Master;
4 the claws and kicks; 5 Fire Trauma (Fire Blast), Psychic Hammer, Blade
Sentinel, Blade Fury; 10 Claw Mastery, Weapon Block (never scored); 11
Shock Field (Shock Web), Mind Blast; 12 Cobra Strike; 13 Dragon Flight.

Checked: `tools/emu/shadow_init.py` (the Master's, the Warrior's and the
Raven's inits and `FUN_005eabf0`, 3 000 cases),
`tools/emu/shadow_master.py` (the think with the cast, group test, walk
away and distances native, 5 000 cases, every aitype scored; the scan
callback with `FUN_005eb650` native, 2 000 cases), all equal.

### In d2d

`Fight::summon_one` builds a Shadow's skill list (`Pet::skill_list`: the
MonStats skills, then the Master's `shadow_master_init`; the Warrior's AI
control is `shadow_warrior_init`, the Raven's `raven_init`).
`Fight::pet_think_turn` runs `shadow_warrior_think` on a PetScene with the
owner's left / right skills (d2s header), given as its think reaches
`FUN_005eaf00` (`give_hands`), and
`shadow_master_think` on the units round the pet (the monsters within 64
subtiles of it or its owner, its fellow pets), its world turned into a
PetAct. `Fight::shadow_cast` does the skill on the action frame: Attack and
the claws / kicks as its own blow (`FUN_0057b7d0` on the Shadow unit:
`Fight::shadow_gear_fighter`, its MonEquip gear at its level, the
right hand's claw swinging, a kick with none; its own passive skills, as
`FUN_00647280` gives each through `FUN_00646d60`, which tests no unit type)
with the skill's swing, missile
skills through `fire`, Psychic Hammer and Mind Blast through `spot`,
Dragon Flight beside the target then its kick (skills.md "Dragon
Flight"). Charge-ups charge the Shadow (`Pet::charges`, as the player's),
finishers take their bonus and release them; the AIs see a charge-up's
aurastate on it with its count. A Shadow moves as an Assassin: its state
`shadowwarrior` (States gfxtype 2, gfxclass 6) makes `FUN_00645270` read
it as player class 6, so CharStats Walk / RunVelocity (its MonStats
Velocity is 0). A pet's walk at its foe ends at it (`FUN_006503f0` at
stop 0: "Where a pet's walk at its foe ends").
Its self states (Burst of Speed, Fade, Venom, Cloak of Shadows, Blade
Shield: `Pet::buffs`, auralen frames) give it their aurastats (speed,
resists, Venom's poison on its blows; Cloak blinds the monsters round it)
and the AIs see them; its traps and Blade Sentinel are laid at its target
after the pets' turn (`Fight::pet_summons`).
`FUN_0063a2b0` (`charged`) is "in a state of the data +0xdc mask": States
pgsv, the six progressive_* states, so the Shadow holds charges. A
monster's states for the AIs are its curse / cry (their auratargetstate).
Blade Shield strikes via `FUN_005d7e10` (skips `FUN_005d7ce0` in town without rolling `caster->seed`), `FUN_005d7ce0` (`FUN_005d3da0` `prgcalc1` else `aurarangecalc`, one `FUN_0056e170` physical roll on `caster->seed`, `HitClass` `+0x134`, `ResultFlags` `+0x12e`, `SrcDam` `+0x1a5`, `FUN_0056b7e0` with `aurafilter` defaulting `0` to `0x583` — Blade Shield's `33667 = 0x8383` enforces `kEnemies`, `kClearLine` LOS mask 4, `kNotInTown`, `kUnitFlag4` — and integer-subtile squared distance, returning immediately on `radius <= 0`), and `FUN_005d7c40` (copies that pre-rolled record per target, `FUN_0056e6f0` to-hit skipping `FUN_0057ec10` when `ResultFlags & 1`, `FUN_0057b7d0` weapon `SrcDam`). Oracle: `tools/emu/blade_shield.py` (`tests/blade_shield_cases.inc`); d2d: `Fight::blade_shield` (`components/game/fight/pets.cpp`, `test_blade_shield`).

### A pet's physical roll

`FUN_0057b420` builds the physical range from the attacker's stats 21 / 22,
adds stat 111 to both ends, makes a low below one point one point and a high
not above it low + one point, then applies the damage-percent sum. At
`0x57b5f2` it passes the range difference in EDX and the attacker at
`unit + 0x20` in ECX to `FUN_0045c3e0`; the returned value is added to the
low. Thus a pet's physical roll advances the pet's unit seed. The enclosing
hit and block checks do not run in this helper. d2d passes `Monster::seed`
only for this roll (`Fight::pets_turn` and `Fight::pet_think_turn`); its hit
and block rolls remain on `Fight::rng`. `tools/emu/pet_damage_seed.py` runs
the helper natively and checks the same split.

### Where a pet's blow lands

A pet is a monster (unit type 1), so its blow lands as any monster's:
`FUN_0057ec10` and `FUN_0057d4f0` ask `FUN_00622c40(pet, foe, 3)` (the
`extra` is 3 for an attacker of type 1, 1 for a player: 0x57ec82,
0x57d577). Nothing there looks at the owner. Each melee pet's swing is
`FUN_005ddf90(4, foe)`: NecroPet 0x5e4a5b, the Spirit Wolf 0x5ed1d3,
Fenris 0x5ed677, the Grizzly 0x5ed93d, the Raven 0x5ecdda. The Shadows'
thinks (`FUN_005eafa0`, `FUN_005eb970`) don't call it: a Shadow Warrior
swings through skill 0 (Attack, do 1 `FUN_0056f070`: `FUN_0057d4f0` at
0x56f1da, the same extra), after `FUN_00647280(unit, 0, 1)` adds it. Its request
(`FUN_005a7e60`) clears the unit's current skill (`FUN_00620210(unit,
0)`), and no melee pet has a MissA1, so the action event `FUN_005a7670`
runs `FUN_005a5490` (the record, `FUN_0057ec10`) and then `FUN_0057d4f0`
(0x5a7792). The Grizzly's Maul (BearSmite: start 32, do 2
`FUN_0056f1f0`) runs `FUN_0057d4f0` at 0x56f44a on its start's record.
Out of reach, `FUN_0057d4f0` drops the record (0x57d670) and nothing
lands. In reach means the unit distance `FUN_00641530` is within
the pet's MeleeRng + 4 (`FUN_00622870`) and no wall of mask 0x804 cuts
the line. Run on game.exe's own tables, `FUN_00622870` and
`FUN_00620510` give MonStats2's MeleeRng and SizeX for the twelve melee
pets named here: SizeX 2, the Raven's 0, and a player 2. MeleeRng is 0 for the
golems, skeletons, the Valkyrie, the Raven and the Shadows, 1 for the
Spirit Wolf and Fenris, and 2 for the Grizzly.

In d2d `blow_reaches` (`components/game/fight/pets.cpp`) is that test, for
`Fight::pets_turn`'s swing, `Fight::pet_cast`'s blow (the Maul) and
`Fight::pet_attack_player`. `tools/emu/pet_hit_reach.py` runs
`FUN_005a5490` and `FUN_0057d4f0`, and `test_pet_hit_reach` runs d2d's
side. Not covered: the Shadows' skill blows (`Fight::shadow_cast`, each
its own do) and a revived monster's blow (`monster_update`).

### When a pet's think calls its foe in melee

A pet's think reads "in melee" from `FUN_00622c40(pet, foe, 0)`, with
`extra` 0. The search `FUN_005dd7f0` hands out that test at 0x5ddc0f,
with edi the searcher and esi its foe. The pet is the searcher in two
calls. The pre-think `FUN_005b1650` case 2 (MonAI kind 2: the Raven, the
Shadows, Vines, the Cycle of Life) calls it at 0x5b16b9 and keeps the flag
in AI control +0x18; the Raven reads it there (0x5ecd4e) to choose a swing
(0x5ecdda) or a walk. The kind-0 thinks call `FUN_005dde50`, which passes
ecx / edx on to it: NecroPet 0x5e495d, the Spirit Wolf 0x5ed00d, Fenris
0x5ed3cd, the Grizzly 0x5ed89d. Those thinks' own `FUN_005dd7f0` calls
search round the owner (`FUN_0058f0d0`) and their melee outs aren't read.
`FUN_005ddc30`, the second-foe search, does the same at 0x5ddcda (the Vines
call it at 0x5ec78e with the pet). Fenris (0x5ed5ef), the Cycle of Life
(0x5eca22) and the Shadow Master (0x5ec594, 0x5ec5d0) ask it themselves,
also with extra 0; the pet is in esi from 0x5ed2b0 / 0x5ec8d1 on.

In melee means `FUN_00641530`'s distance, from the pet's own SizeX, is
within MeleeRng + 1 and no wall of mask 0x804 cuts the line. At 0 or less
it is always in melee. A tentacle or its head (BaseId 0x102 / 0x105) is in
melee under MeleeRng + 8, and no line is asked. So a foe behind a wall is
not in melee: the think walks at it. NecroPet also drops a foe it has no
clear line to (`FUN_005dc640`, 0x5e4997) before it reads the flag.
`FUN_005dc640` passes when any of three lines is clear, so a foe can be
kept while the straight line to it is cut.

In d2d `think_melee` (`components/game/fight/pets.cpp`, with
`blow_reaches` on `pet_reaches`) gives `necropet_turn`'s foe and
`pet_think_turn`'s foe, driver, second foe, the flag for each unit, and
the Shadow Master's units. `tools/emu/pet_think_melee.py` runs
`FUN_00622c40` (and `FUN_005dc640` with `--necro`). `test_pet_think_melee`
runs the Raven's and NecroPet's thinks in `Fight::pets_turn`.

### Where a pet's walk at its foe ends

Not where its think would call the foe in melee. A pet think's walk at a
unit goes through `FUN_005deb60` with 1 as its fifth word (its walks to a
point, `FUN_005de200` and `FUN_005defe0`, pass it no unit):

- `FUN_005dec80` (mode 2): the Raven 0x5ece0f, the Cycle of Life 0x5ecb42;
- `FUN_005ded20` (mode 0xf): the Spirit Wolf 0x5ed219, Fenris 0x5ed639 /
  0x5ed6b8, the ShadowWarrior 0x5eb369, the ShadowMaster 0x5ebea3;
- `FUN_005ded40` (mode 2): NecroPet 0x5e4a90;
- `FUN_005ded00` (mode 0xf): the ShadowMaster 0x5ebbf6.

`FUN_005deb60` hands that word to `FUN_00649070(path, 1)` (0x5deb98),
which sets the path's stop distance +0x93 to 1 - 1 = 0 (0x649087). The
Grizzly's `FUN_005deca0` (0x5ed996) makes the same call itself (0x5decb2).
`FUN_005a7c20` makes the unit the path's target (`FUN_00648b90`,
0x5a7ce4).

The walk queues no think of its own. The driver `FUN_005b1740` queues
none. The Raven's walk branch (0x5ece0a..0x5ece1a) and the Spirit Wolf's
(0x5ed1f7..0x5ed224) queue none. Fenris's 0x5ed639 writes AI state and
returns, queuing none. The other walk calls return straight after, all
but the ShadowMaster's 0x5ebbf6, which wasn't read further. A walk's flag
bits don't act on a walk that starts: `FUN_005deb60` jumps past them when
`FUN_005a7c20` succeeds (0x5debcc..0x5debd0). So NecroPet's flags 7 (bit 4:
`FUN_00540e60(game, unit, 2, 0)` at 0x5debe3, which drops a queued think)
act only on a walk that fails to start. This doesn't rule out a think
queued before the walk set off; that isn't traced, and d2d's pet walk
has none.

So the walk goes on until the frame's chase check `FUN_006503f0` (from
`FUN_00650840`, monster-ai.md "Each frame") stops it:
`FUN_00641530(target, pet) <= 0` (0x650452..0x650460). It also ends at its
path's end or a blocked step, and the think comes at that end. At 0 or less
`FUN_00622c40` is always in melee, so the think then reads its foe in melee.

d2d: `Fight::pet_walking` leaves the end to `walk_on`'s
`rules::chase_check` at stop 0. It stops a chase early only when its foe is
gone. Before, it also stopped one where `think_melee` held: a Spirit Wolf
(MeleeRng 1) up to 2 off, a pet at a Tentacle Head up to MeleeRng + 7 off.
`tools/emu/pet_walk_end.py` runs `FUN_00649070` and `FUN_006503f0` on a
pet's path. `test_pet_walk_end` runs the Raven's and NecroPet's walks in
`Fight::pets_turn`.

## A summon's stats (FUN_005c4470)

Before it, FUN_005c49e0(game, owner; pet, forced, bonus) gives the pet its
level: a forced one above 0 as it is, else min(max(owner's x 3 / 4 + bonus,
1), owner's). Raise (0x5c4c5e), the golems (FUN_005c50c0), the Decoy
(0x5dc149) and the Valkyrie (0x5dc2c9) pass the skill level as the bonus; the
Raven (0x5c6a29) and the Druid's summons (0x5c74c9) force max(calc2, 1); the
traps pass their own (FUN_005d5e10 0x5d5fc1, not traced). Then the MonLvl row
of that level adds its defense (stat 0x1f) and attack rating (0x13) to the
pet's own, MonStats' (0x5c4ac6, 0x5c4adf), by difficulty and expansion.
`tools/emu/summon_level.py` runs it against `rules::summon_level`
(`test_summon_stats --summon-level`); d2d adds the defense and keeps MonLvl's
attack rating alone (a ponytail in summons.cpp).

Every summoning skill runs FUN_005c4470(game, owner; pet, skill, level, gear
level) on its new pet, its calcs through the owner's (FUN_00646ca0), in this
order: each passivestat (Skills +0x98) at its passivecalc (+0xa4) added to the
pet's own stats (FUN_006272b0); each non-zero aurastat (+0x54, its calc +0x68)
on one state node of the pet (FUN_006251f0, FUN_00627150), its aurastate on;
the max life (FUN_00625d10, the passives in, 256ths) plus calc1 (+0x138) % of
it, set as stats 7 and 6 (0x5c4752..0x5c4821, MulDiv FUN_00483360 inlined;
its 32-bit wrap is bugs.md 123);
each sumskill (+0xc4) at its calc (+0xd0) above 0 given to the pet
(FUN_0056deb0), the right skill when its row has flag 0x6ce27c (FUN_005701b0);
last, its MonEquip gear (FUN_005d6b60, the Valkyrie's), at the gear level
passed or min(max(3 x level, 1), the owner's level). So Skeleton Mastery's
maxhp gets the skeleton's calc1 % too, and the % leaves a fraction of a
point. Before this function, the Valkyrie's `FUN_00573cb0` stat init calls
`FUN_005739d0`. With no region set, it asks `FUN_006647c0` for each of the
sixteen MonStats2 variant counts at `+0x15`; Valkyrie's are all zero, so
`FUN_0045c3e0` returns zero without stepping the seed. Then
`0x573f83..0x573f94` rolls life over the inclusive MonStats range on that
seed. `FUN_005c4470`'s final `FUN_005d6b60` therefore begins on the second
seed state. d2d's `Fight::summon_one` preserves that order before
`rules::monster_gear`; `tools/emu/valkyrie_seed_order.py` runs the stat init
through its gear call and checks the life and seed at that boundary.
Its callers: every summoning skill's do but the Shadows' (the golems'
through FUN_005c50c0, the traps' through FUN_005d5e10, Bone Wall's and
Bone Prison's through FUN_005c58b0 / FUN_005c5bc0), and FUN_005aeda0. The
Decoy's do (FUN_005dc000) sets its life first: the owner's max life x calc3
/ 100 (FUN_00483360), so calc1 % goes on that; Revive's (FUN_005c56c0
0x5c5776..0x5c5830) rolls the corpse's life at its own level (FUN_006538a0's
range, FUN_0045c3e0 on its unit seed) and, when that level is above the
owner's, makes it MulDiv(life, clvl, level) (FUN_00483360), 1 at least, and
the level the owner's (`tools/emu/revive_life.py` against
`rules::revive_life`, `test_summon_stats --revive-life`).
`tools/emu/summon_stats.py` runs it on those summons against
`rules::summon_stats`, `summon_life` and `summon_skill_levels`
(`test_summon_stats --summon-stats`). d2d: `Fight::summon_one`, which adds
the MonEquip gear's stats before the life (a ponytail there).

Blood Golem's events (its Skills.txt auraevent1..3, hooked on the golem by
FUN_0056e740 from the table at 0x7325b0): **domeleedamage, func 23**
(FUN_005c6530) as its melee hit lands, before the struck unit's life goes
down (FUN_0057c6c0 event 5, 0x57c7e3): only off an evil unit (FUN_006259b0
0); the hit's physical (+8) through MulDiv by a monster's Drain at the
difficulty unless it is 100 (none at 0), held to the struck unit's life; the
life MulDiv(that, dm(Param1, Param2) at the skill's level, 100) (FUN_00645b70
-> FUN_00645b20); Param3 % of it to the owner first (FUN_004efc50), the rest
to the golem, the owner what the golem has no room for (FUN_005c5f10, each up
to its max). None when the owner or the golem is dying. **damagedinmelee /
damagedbymissile, func 26** (FUN_005c6690): Param5 % (FUN_004e6c70) of the
hit's total (+0x4c) off the owner (held at a point) and off the hit, of the
skill at the golem's MonStats +0x170 (row 290, bloodgolem: skill 85,
BloodGolem, Param5 0 in 1.14d), so nothing. `tools/emu/blood_golem.py` runs
func 23 against `rules::blood_golem_steal` (`test_blood_golem
--blood-golem`); d2d: `Fight::pet_strike`.

Summon Resist then goes on a raised skeleton or mage (Raise's do
FUN_005c4b00 at 0x5c4c97) and a golem (FUN_005c50c0), not on a Revive or the
other classes' summons: FUN_005c40d0(owner, pet) reads the owner's stat 0x15d
(passive_summon_resist, Summon Resist's passivestat) and, when it isn't 0,
puts one state node on the pet with that value as fire resist (0x27) unless the
pet's fire absorb percent (0x8e) is above 0, lightning (0x29) unless 0x90 is,
cold (0x2b) unless 0x94 is, and poison (0x2d). `tools/emu/summon_resist.py`
runs it against `rules::summon_resist` (`test_summon_stats --summon-resist`).

## A raised skeleton's or mage's look (FUN_005c4430)

Raise's do FUN_005c4b00 calls FUN_005c4430 at 0x5c4c7a, after the level
(FUN_005c49e0) and before the gear (`d2d_mon_equip_summon_gear_level`):
ECX the owner, EDX the pet, the skill id and the skill level on the stack
(`ret 8`; read in the disassembly of both). By the pet's class (unit +4;
a null pet counts as -1):

- 0x16b (363, a raised skeleton): FUN_005c4300, ECX the owner, EAX the
  skill id; the pet and the skill level on the stack. The variant index
  is 1, or, when the owner is in state 0x61, what FUN_00625d00 reads of
  stat 0x15f in that state's list (0x15e is read too and dropped). At a
  skill level above 2 it steps the owner's seed (+0x20) and rolls
  `seed % 100 < Param1` (the skill's row, +0x148); level 1 or 2 rolls
  nothing and passes 0. Then `d2d_pet_variant` (FUN_005c4180) with ECX the
  pet, EAX the index, the roll, and 0.
- 0x16c (364, a raised mage): FUN_005c43d0, EAX the owner, the pet on the
  stack: the same index, then `d2d_pet_variant` with the roll 0 and 1, the
  call that rolls the mage's element (fight.hpp `pet_missile`).
- Any other class: nothing.

`d2d_pet_variant` copies the index's 9-byte row of 0x741940 (clamped to
10) into the pet's monster data (+4..+8, +0xc, +0xd); the roll copies one
more byte to +0xb; a 0 last argument one more to +9, and 1 steps the
owner's seed into +0xf / +0x10 instead. Rows 0 and 1 of 0x741940 are all
zero; row 2 is 0, 1, 0, 0, 0, 0, 0, 0, 1 (read from game.exe's bytes,
`tools/emu`). The bytes are the pet's look (monster data +4 is the first
of its 16 component picks, MonStats2 HD .. S8): +4..+8 HD, TR, LG, RA, LA,
+9 RH, +0xb SH, +0xc / +0xd S1 / S2, +0xf / +0x10 S4 / S5 (a mage's
element parts pos, cld, fir, lht), written over what its stat init rolled.
State 0x61 is skel_mastery (Skeleton Mastery's passivestate), stats 0x15e /
0x15f its list's modifierlist_skill / modifierlist_level: the row index is
Skeleton Mastery's level, so the skeletons wear more as it grows.

d2d: `rules::raised_look` (`Fight::summon`), on the player's own seed
(`Hero::seed`); a mage's element is its `Pet::variant`.
`tools/emu/raised_look.py` runs FUN_005c4430 for real (4000 cases: both
kinds, mastery 0..40, levels 1..35, Param1 0..100) against
`test_raised_look`: the look and the owner's seed after.

Re-check: `python3 tools/ghidra/fn.py 005c4430 005c4300 005c43d0 005c4180`,
`uv run --project tools/emu python tools/emu/disasm.py 5c4430` (and
`5c4300`, `5c4b00` round 0x5c4c7a).

## The owner's pet lists (PlayerPets.cpp)

Traced from the decompile only (cited, no oracle): the decompiler drops
fastcall ECX / EDX and some registers the helpers take, so a register
argument below is a reading of the callers, not of the disassembly.

A player's pets live in its player data (`FUN_006221a0(unit)`, unit
`+0x14`) at `+0x44`: a pointer to a struct whose first word points to an
array of one 0xc-byte slot per PetType.txt row (the row count is
`[0x744304]+0xbf0`; `FUN_00575af0` allocates it, `PlayerPets.cpp` lines
0xa2 / 0xa6, and zeroes `count * 0xc` bytes). `tools/emu/pet_lists_alloc.py`
verifies that build: the allocator and zero-fill hooks, the free branch on
old lists and the fatal path on a null player data.

- **`FUN_00574540`** (`pet_slot`): the row number in EAX, the `+0x44`
  struct as its one stack argument. 0 when the row is under 0 or at least
  the row count, else `*struct + row * 0xc`. No assert. Its one caller is
  `FUN_00575d90`.
- **`FUN_0053cb30`** (`scmd_pet_list`, `GAME/SCmd.cpp`): builds the 13-byte
  S->C packet **0x7a** on the stack and queues it with `FUN_0053b280(buf,
  0xd)`: +1 = EDX byte (net-packets.md: 1 add, 0 removed), +2 the first
  stack byte (PetType row), +3 u16 MonStats class, +5 u32 = the fifth
  argument (the owner's id), +9 u32 = the fourth (the pet's id). That is
  the layout net-packets.md has from the client's handler (`0x45e860`).
  Callers `FUN_00574410`, `FUN_00574930`, `FUN_00574f80`. The client is
  `FUN_0053b280`'s hidden EDI.
- **`FUN_0053cb80`** (`scmd_assign_merc`, `GAME/SCmd.cpp`): the 20-byte
  S->C packet **0x81**, queued with `FUN_0053b280(buf, 0x14)`: +1 the
  first byte argument, +2 u16 class, +4 u32 owner id, +8 u32 pet id, +0xc
  and +0x10 two more words. net-packets.md has it as "assign merc"
  (`FUN_00478bb0`): the same layout. Callers `FUN_00574930` and
  `FUN_00574f80`.
- **`FUN_00574930`** (`pet_send_to_client`): the per-client callback that
  `FUN_005538d0` runs over the game's clients; its one argument is a
  0x1c-byte event: +0 pet id (-1 when there is no unit), +4 owner id, +8
  u16 class, +0xc PetType row, +0x10 / +0x14 two words (the callers
  `FUN_00575d90` and `FUN_00574ab0` fill them; `FUN_00575d90` zeroes
  them). With both words 0 it sends **0x7a** (`FUN_0053cb30`: row, pet,
  owner, class); with either set it sends **0x81** (`FUN_0053cb80`: row,
  pet, owner, class, then the event's words at +0x10 / +0x14, which land
  at packet offsets +0xc / +0x10; the event row at +0xc is the first
  byte argument, not a word). So a pet with the
  node words zero reaches the client as a 0x7a list entry and the merc
  (row 7, net-packets.md) as 0x81. The 0x33e / 0x345 beside each
  `FUN_005531c0` call are `PlayerPets.cpp` source lines Ghidra shows as an
  argument that function ignores (objects.cpp:381). `FUN_005538d0` takes
  it as the callback through EDX, which the decompile hides: the evidence
  is that `game-calls.tsv` lists `FUN_00574930` as called by
  `FUN_00575d90`, `FUN_00574ab0` and `FUN_00575e90`, while their decompiled
  bodies show no call to it (the address is pushed).
- **`FUN_006221a0`** (`player_data`, `Units.cpp` beside the checks at
  `FUN_00622150`): unit in ECX. A null unit asserts (line 0xfb4), a unit
  whose type word (`+0`) is not 0 (player) asserts (line 0xfb6); both go
  through `FUN_00408090(line)` / `FUN_00408a60` and `FUN_00681e09(-1)`,
  which does not return. Else it returns unit `+0x14`, the player data.
  `FUN_00575720`, `FUN_00575850`, `FUN_00575900`, `FUN_00574ab0` and
  `FUN_005750e0` call it first (it returns 0 only if the player data
  pointer is 0, so their `== 0` asserts are not reached on a made player). Five other callers
  (`FUN_0045a860`, `FUN_0047a210`, `FUN_00532520`, `FUN_00532590`,
  `FUN_00532be0`). d2d reads the player data directly and has no assert
  (the oracles in `tools/emu/fl_load.py` run it native).
- **`FUN_00575720`** (`pets_release_group`, owner in EDI, PetType row on the
  stack): the pets of the other rows that share this row's group word go
  before a pet of this row arrives. Guards: owner is a player (`*unit ==
  0`), row in `0..count`, the row (`[0x744304]+0xbe8`, 0xe0 bytes each)
  has a signed 16-bit `group` at `+8` above 0 (`FUN_00618d90` loads
  `PetType.txt`'s `group` column at `+8`; in stock 1.14d, rows 11
  `spiritwolf`, 12 `fenris` and 15 `grizzly` share `group = 1` and every
  other row is 0). For every other row whose short at `+8` is equal, it
  takes that row's first live pet (`FUN_00574ec0(row, 1)`, the unit found
  by id with `FUN_00552f60`) and removes it with `FUN_005750e0(pet id, 1)`,
  going on while that row's slot still has a head node. So summoning into
  a row empties the other rows that carry the same positive group value,
  leaving its own row for the cap step and ignoring rows with `group <= 0`.
  Oracle: `tools/emu/pet_group_release.py` (135 cases across all 11 native
  `PlayerPets` helpers, `MUTATION PASS 6/6`; 12 cases frozen in
  `tests/pet_group_release_cases.inc`). d2d: `GameData::PetType::group`
  (`gamedata_load.cpp`), `Fight::summon_one` (`summons.cpp`),
  `tests/game/test_pet_group_release.cpp` (zero-MPQ differential against
  the frozen oracle cases).
- **`FUN_00575850`** (`pet_set_max`, owner in EDX, then row and max on the
  stack): sets a row's limit. The player data is fetched with
  `FUN_006221a0` (a 0 result would assert, line 0x200: dead). It acts
  only when the pet struct (`+0x44`) exists, the row is in `0..count` and
  the row is not 1 unless the new max is 1 (`row != 1 || max == 1`). Then
  slot `+8` = max, and while max is under the slot's count (`+4`), the
  slot still holds pets and the row is not 7 (the merc's, net-packets.md),
  it removes the first pet (`FUN_005747b0` returns the head node's pet id,
  `FUN_005750e0(id, 1)` drops it). So a lowered limit sheds the oldest
  pets at once, except the merc. Callers: `FUN_00575d90` (the cast skill's
  petmax), `FUN_00575900` (rebuild from the skills, below), `FUN_00575a80`,
  `FUN_0056bd90`. d2d: `Fight::summon_one` (`summons.cpp`) trims at the
  cast to the cast skill's petmax (verified natively by
  `tools/emu/pet_group_release.py` and `tests/game/test_pet_group_release.cpp`);
  outside a cast `Fight::pets_recap` (strike.cpp) runs
  `FUN_00575900`'s rebuild once a frame: each type's highest petmax over
  the skill list's nodes (the skills, and each active item's charged entry
  with charges left: the stat hook at 0x55b800 drops it at 0 or with the
  item), else the type's PetType basemax (0 for the summons), the oldest
  cut first (`test_pet_caps`).
- **`FUN_00575c70`** (`pet_list_add`, slot in ESI, then the pet unit and a
  pointer to three words on the stack, `PlayerPets.cpp`): appends a pet to
  a slot. A slot's fields: `+0` head node, `+4` count, `+8` max.
  1. Max 0: `FUN_00575900` (rebuild the maxima from the owner's skills,
     below) and look again. Still 0: the pet is refused, `FUN_00574450`
     (flags it `+0xc4 |= 0x4000000` and releases it; not traced here) and
     return 0. The two branches (pet null or not) are the same call.
  2. Count equals max: an empty list asserts (line 0x312); else
     `FUN_00574850(slot, 1)` removes the head node (`0x575cdd`: `mov ecx,
     [eax+4]` passes the head node's pet id in ECX), then count still
     equal to max asserts (line 0x316).
  3. A node of six words (0x18 bytes, line 0x322) is zeroed: `+4` = the
     pet's id (`unit +0xc`; -1 for no unit), `+8 / +0xc / +0x10` = the
     three words given (all zero from `FUN_00575d90`), `+0x14` next. It is
     linked at the **tail** (the walk follows `+0x14` to the last node).
     Count + 1; above max asserts (line 0x330). Returns 1.
  So the list is oldest first and a full list loses its head: d2d's
  `std::ranges::find_if` + `erase` of the first same-pettype pet in
  `Fight::summon_one` (`summons.cpp`) matches (verified natively by
  `tools/emu/pet_group_release.py` and `tests/game/test_pet_group_release.cpp`). Caller `FUN_00575d90`
  and `FUN_00575e90`.
- **`FUN_00575d90`** (`pet_add`, owner in EDX; stack: the pet unit, the
  PetType row, the limit): the entry that records a new pet. The reading
  of the arguments is from the callers: `FUN_0056d8d0` (the summon skills'
  do-function tail) passes its pet, the skill call record's `+0x1c` (the
  skill's pettype row) and `+0x20` (petmax, at least 1); `FUN_005c56c0`
  (Revive) passes the raised monster, the skill record's byte `+0xbe`
  (the pettype, 0 if past the row count) and the petmax calc
  (`FUN_00646ca0`) **unclamped**. In order:
  1. Does nothing unless the owner is a player and `0 < row < count`: row 0
     (the first PetType row) is not recorded: the function returns at once.
  2. `FUN_00575720(row)` (the other rows of the group go), then
     `FUN_00575850(row, limit)` (the limit set, the surplus shed).
  3. The slot is `FUN_00574540(*(pdata+0x44) struct)` (row in EAX); a
     missing struct or slot ends it.
  4. `FUN_00575c70(pet, three zero words)`. When it returns 1, an event
     `{pet id (-1 for no unit), owner id (+0xc), u16 class (pet +4; 0xffff
     for none), row, 0, 0, 0}` goes through `FUN_005538d0`'s client lists
     (the callback is `FUN_00574930`; it skips a client for which
     `FUN_00639df0(client, 7)` is not 0), so those clients' pet lists get
     a 0x7a entry. A refusal sends nothing.
  d2d: **partly ported**. `Fight::summon_one` (`summons.cpp`) runs the
  group release (`FUN_00575720` via `GameData::PetType::group`) and keeps
  the pets of the cast skill's pettype within petmax, dropping the oldest
  (verified against `FUN_00575d90`..`FUN_00575c70` by
  `tools/emu/pet_group_release.py` and `tests/game/test_pet_group_release.cpp`);
  the 0x7a client broadcast is not ported, and outside a cast
  `Fight::pets_recap` handles the `FUN_00575900` limit rebuild. One possible
  difference: d2d clamps petmax to at least 1 in `summon_one`, Revive
  included, while game.exe clamps it only on `FUN_0056d8d0`'s path. A
  Revive petmax calc of 0 would store limit 0 only for a row other than
  1 (`FUN_00575850` skips row 1 unless the max is 1). A negative calc is
  stored as is (slot `+8` = max, no clamp), not as 0, so the rebuild
  below does not apply to it: `FUN_00575c70` sees a nonzero max, and
  with the count plus one above it reaches its line 0x330 assert. For a
  zero max, the raised monster is refused only if `FUN_00575c70` finds
  max 0 and one `FUN_00575900` rebuild leaves it 0; the rebuild is not
  traced to a result for Revive (it clamps each owned skill's calc to at
  least 1).
  Whether Revive's calc can be that low needs Skills.txt, which was not
  read here: possible, not shown.
- **`FUN_0056d8d0`** (d2d: summons.cpp:163, collision.md; the pet tail of
  the summon skills' do-functions; the pet is the stack argument, a
  record is in EBX, which the decompile does not show being set):
  1. Record flags (byte `+0`) with bit 8 clear and a pet: the pet's
     `+0xc4 |= 0x80000000` (the player's-pet bit, collision.md).
  2. Record flags with bit 2 set: `FUN_0056d840` then `FUN_00554040`
     (not traced here).
  3. `FUN_00575d90(pet, record +0x1c, max(record +0x20, 1))` with the
     owner register set by the caller: the pettype row and the limit.
     The limit is clamped to at least 1 here and not on Revive's path.
  d2d: bit 31 reads the same, cited from the decompile (collision.md), no
  oracle run; the registration is `pet_add` above.
- **`FUN_00574ab0`** (`pet_revive_announce`, owner in EDX, the unit on the
  stack): finds a unit already in the owner's lists and tells the clients
  it is back. The player data comes from `FUN_006221a0` (a 0 would assert,
  line 0x402: dead); no `+0x44` struct returns 0. Rows 1 to count-1 are
  scanned (row 0 is not), each row's nodes from the head along `+0x14`,
  for the node whose `+4` equals the unit's id (`FUN_00451f50`, ECX read
  from the caller). On a match: node flags `&= ~1` (bit 0 is what
  `FUN_00574ec0(row, 0)` skips), then the same event `FUN_00575d90`
  sends, `{id, owner id, u16 class (unit +4; 0xffff for none), row, node
  +8, node +0xc, 0}`, through `FUN_005538d0`'s client lists; returns 1.
  No match returns 0. Its one caller is `FUN_00579aa0`, the merc's
  resurrection placement (npc-menu.md "Done"). With the merc's node words
  nonzero, `FUN_00574930` sends this as 0x81. d2d: **not ported** (its
  merc resurrection, `resurrect_merc`, per npc-menu.md, has no node flag
  or event).
- **`FUN_005751a0`** (owner, the dead unit): a death leaves the lists.
  Called from the monster death `FUN_0057ccb0` (a monster not in mode 0
  or 0xc, `FUN_00457490` true, its last argument set, `FUN_0058f0d0`'s
  owner a player) and
  from two hireling sites (0x533c70, 0x56aa50). The unit's row is
  `FUN_00574a20`'s (the row whose nodes hold its id). Any row but 7:
  `FUN_005750e0(id, 0)` unlinks its node (`FUN_00574850`) and sends the
  removal. Row 7 (the merc): the node stays, flagged `|= 1` (with the
  resurrect cost, `FUN_0053e0e0`), and the walks `FUN_00574de0` /
  `FUN_00574f80` skip a flagged node; `FUN_00574ab0` clears it when the
  merc is raised. So a dead pet or merc is in no crowd count
  (`Fight::pet_crowd`: d2d tests alive instead; reads the same, cited).
- **`FUN_005c56c0`** (Revive, do 58; d2d: summons.cpp:175, skills.md "Do
  58"): its end is the pet's registration. The row is the skill record's
  byte `+0xbe` (`local_5`, 0 when it is at or past the row count), the
  limit `FUN_00646ca0(owner, record +0xc0, skill, level)` (the petmax
  calc), and `FUN_00575d90(monster, row, limit)` is called after the
  raised monster's stats, `FUN_005c4470` and `FUN_005c55c0`, then
  `FUN_005b1900(0, ...)` and the path repattern. Unlike `FUN_0056d8d0`
  there is no clamp of the limit to 1, and no `+0xc4` bit 31 write in this
  function (the flag comes from `FUN_005c55c0`, collision.md). d2d:
  `summon_one` does the Revive life and level by `rules::revive_life` (the oracle above); the
  registration and the missing clamp are the `pet_add` notes above.
- **`FUN_00574570`** (`pet_list_flush`, `PLAYER/PlayerPets.cpp`; oracle
  `tools/emu/pet_list_flush.py`): EAX the owner (the callers pass the player)
  and four stack words: a word the callers forward from their EDX, the row's
  slot from `pet_slot`, a spawn flag and a send flag; it answers with the slot
  pointer. It walks the slot's chain
  along each node's `+0x14` (node flags `+0`, id `+4`, word `+0xc`), one node
  per step. With the spawn flag clear the node's id goes to `FUN_00574450` and
  on to the tail. Set, `FUN_00552f60(owner, 1, id)` builds the unit (a 0 answer
  leaves the node), a seven-dword block whose first word is that id goes to
  `FUN_005538d0(owner, 0x574410, block)` (ECX the owner, EDX the per-client
  callback, the block on the stack) and `FUN_00620bb0(unit)` feeds
  `FUN_0061a270(unit, 1, its answer)`. The send flag clear runs
  `FUN_00555600(owner, unit)` and takes
  the tail; set, a node whose flags carry bit 0 keeps its place, and otherwise
  bit 0 is set, the slot's head word takes the node, and a nonzero
  `FUN_00620bb0(unit)` answer runs `FUN_005a7e60(unit, 0, local)`,
  `FUN_00552fd0(owner, unit)` and `FUN_005a7c20(owner, local, 1)` over a frame
  local. Either way the node is then counted with `FUN_006637b0`, a 0xdb-byte
  packet is taken through `FUN_005531c0(forwarded word, 0x6e15d8, 0xdb)` (the
  tag is the string `.\PLAYER\PlayerPets.cpp`) and sent with `scmd_0x9b`
  (`FUN_0053e0e0`) carrying the node's word and the count's answer. The tail
  drops the slot's two counts (`+4`, `+8`) by one and frees the node with
  `FUN_0040b480(owner +0x1c, node, 0x6e15d8, 0xe8, 0)`; a spawn flag together
  with a send flag skips that tail, so the nodes it walks stay in their slot.
  When the chain ends, a count of 0 at `+4` clears the head word. Callers
  `pet_lists_free_all` (spawn `row == 7`, send 0) and `pet_lists_refit` (both
  `row == 7`).

## Walk %

A pet is a monster unit (FUN_0056d940 -> FUN_005b2f20 -> FUN_005b2a00 ->
FUN_00555230's type-1 case): velocitypercent starts at 75 (FUN_00573cb0,
0x573f14..0x573f1a), its summoning skill's passives and its think's pace add to
it, and it walks at MonStats Velocity x that % (at least 25, FUN_00623f50).
d2d: `Fight::pet_walking`'s sum and the revived monster's walk back to its owner
from `kMonsterVelocityPct`; V: `tools/emu/walk_velocity.py` (pet cases).

**Its animation rate** is a monster unit's on the client too. S->C 0xac makes it
(FUN_00466360), whose stat set-up FUN_004ae8d0 sets velocitypercent to 75
(0x4ae99a). A move command (0x67 / 0x68) carries the host unit's stat 0x43
(FUN_0053b910 at 0x53b9a9, FUN_0053b7f0 at 0x53b8c6, clamped to a signed word);
the client's unit command FUN_004aff60 takes one that isn't 0 as its own stat
0x43 and re-rates the unit (0x4b0d38..0x4b0d7a: FUN_006272b0 by the
difference, FUN_00623f50). A mode's start re-rates it as well (FUN_00624390,
type 1: FUN_00623f50 at 0x6244c0 / 0x6244de), and the frame step FUN_004bcbb0
adds the rate (unit +0x4c) to the frame position each frame (0x4bcda1). No
step tests an owner, so a skeleton's walk plays at its walk base x the walk %
(3/4 of its AnimData speed on a plain follow). d2d: `pets_turn` sets each pet's
`walk_pct` and `UnitState::rate_pct` (`anim_rate_pct`), which the view draws;
V: `tools/emu/pet_anim_rates.py` (`test_pet_anim_rate --pet-anim-rate`).

With a player disguise (States gfxtype 2), FUN_00645270 selects the player's
movement bases (FUN_006213d0). From tools/emu run
`uv run python pet_anim_rates.py player-looks` on 1.14d. For MonStats
356/357 (dopplezon, valkyrie) and 417/418 (shadowwarrior, shadowmaster),
the command's 75% advances WL by 159 and RN by 75 at a record speed of 256.
At 125% (the 75% base plus the 9/6 run bonus) RN advances 126.
The Valkyrie's do sets state 0x5d (FUN_005dc1e0 at 0x5dc32f).
The view rounds the movement rate up to whole percentages of AnimData.
NU, A1 / A2 and SC rate as the plain monster's: at stats 69 and 68 and its
FCR, on the mode record's speed (`player-looks`: the disguised
advance equals the plain one). d2d: `pets_turn` takes the player bases only
in WL and RN; V: `pet_anim_rates.py player-modes`
(`test_pet_anim_rate --player-modes`).

## PetType lookup and client RosterPets helpers

Verified natively in `tools/emu/roster_pet_helpers.py` (`cd tools/emu && uv run
python roster_pet_helpers.py --exe <game.exe> [--mutation-check]`: 30 cases,
16 target mutations caught; `FUN_0040b3c0` hooked for the two freeing helpers,
`d2d` not compared). Rows are in address order.

| Address | Name | Calling convention | Reading |
|---|---|---|---|
| `FUN_00478a20` | `pettype_row` | `ECX` = row index (`ret 0`) | Signed bounds check `0 <= index < [tables+0xbf0]` (`tables = [0x744304]`); returns `[tables+0xbe8] + index * 0xe0`, else `0` (negative indices return `0` without reading `[0x744304]`). Callers: `FUN_0056bd90`, `FUN_00575900`, `0x56cbdf`. |
| `FUN_00478a50` | `roster_pets_free_all` | `void` (`ret 0`) | `GAME/RosterPets.cpp`. Walks the client roster-pet list `DAT_007bb5bc` (next `+0x30`), freeing each node via `FUN_0040b3c0(ECX=node, EDX=0x6d7250, 0x2f, 0)` (`.\GAME\RosterPets.cpp`, line `0x2f`), then clears `DAT_007bb5bc = 0`. |
| `FUN_00478ab0` | `roster_pets_remove_merc` | `EDX` = pet id (`ret 0`) | `GAME/RosterPets.cpp`. Walks `DAT_007bb5bc` for the first node with PetType `+4 == 7` (merc) and pet id `+8 == EDX`, unlinks it from head or middle, and frees it via `FUN_0040b3c0(ECX=node, EDX=0x6d7250, 0x59, 0)` (line `0x59`). |
| `FUN_00478e40` | `roster_pet_data_by_id` | `ECX` = pet id (`ret 0`) | Walks `DAT_007bb5bc` and returns `node + 0x24` for the first node with `+8 == ECX`, else `0`. |
| `FUN_00478f70` | `owner_has_pet` | `ECX` = owner unit (`ret 0`) | Takes `owner_id = -1` when `ECX == 0`, else `[ECX+0xc]`; walks `DAT_007bb5bc` and returns `1` if any node has `+0xc == owner_id`, else `0`. |

## Pet enemy-aura & Holy Freeze pulses — FUN_005cf3a0 / FUN_005d0920

- A summon running an enemy aura (Fire Golem's Holy Fire `do 66`, or Holy Freeze `do 81`) runs `FUN_005cf3a0` / `FUN_005d0920` with the pet monster unit (`type == 1`) as caster: skips in town (`0x5cf4fa`, `0x5d0a80`) before rolling `pet->seed`; passes the pet itself (no owner synergies) to `FUN_00646ca0` and `FUN_0056e0c0` (`FUN_00644d50` / `FUN_00644e40` / `FUN_00644f20`); rolls elemental damage once before walking (even when `radius <= 0`); walks via `FUN_0056b7e0(check_no_aura=0)` (`0x5cf638`, `0x5d0bbe`) enforcing `radius > 0`, integer-subtile `area_reach`, `aurafilter` (`0xa783` LOS/enemies/town, `0x4a283` + `kNoPrimeEvils`, `0 -> 0x583`), `MonStats.coldeffect[difficulty] < 0` + shatter roll on Holy Freeze (`FUN_005d07c0`), and `FUN_0057c6c0`'s hostility gate (`align != 2`).
- Oracle: `tools/emu/pet_aura_pulse.py` (`PASS 12/12`, `MUTATION PASS 8/8`, frozen into `tests/pet_aura_pulse_cases.inc`).
- d2d: `Fight::pet_aura` (`components/game/fight/pets.cpp`), verified by `tests/game/test_pet_aura_pulse.cpp`.

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_00554070` | player data +0x40, the Necromancer's one golem's id | its pets are values in Hero::pets, found by their skill's pettype: no per-PetType list records |
| `FUN_005749b0` | row and node lookups; 005749b0 stores the merc's seed, name and cost words, d2d's header.merc_* | its pets are values in Hero::pets, found by their skill's pettype: no per-PetType list records |
| `FUN_005752b0`, `FUN_00575590` | nodes whose unit is gone or dead are dropped; 005752b0 drops one as its room goes to sleep and says whether its id is still listed | its pets are values in Hero::pets, erased as they die or their room is left: no list node outliving its unit to drop |
