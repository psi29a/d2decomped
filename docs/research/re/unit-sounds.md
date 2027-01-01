# Unit sounds: swings and impacts (UnitSnd.cpp)

Traced 2026-10-21 from game.exe 1.14d (client side, `.\UNIT\UnitSnd.cpp`).

## The mode dispatcher, FUN_004cc5b0 (unit, mode)

A unit starting a mode plays its sound by unit type (FUN_004ca320):

- **Player**: DT (0), GH (4), KB (0x13) → FUN_004cc410 (struck);
  A1 / A2 (7 / 8) → FUN_004cb6a0 (the swing); BL (9) → FUN_004cb860 (below);
  KK (0xc) weapon_kick (below); S3 (0xf) a Barbarian's swing, S4 (0x10)
  an Assassin's. SQ (0x12) plays nothing (the byte table at 0x4cc74c), so a
  sequence skill (Jab, Charge, Whirlwind) has no swing; d2d's `set_pmode`
  skips it when `Fight::skill_sequence` has frames.
- **Monster** (MonSounds.txt): DT (0), GH (3), KB (0xd) → FUN_004cc410;
  A1 / A2 (4 / 5) → FUN_004cb6a0 (Attack1/2 at its probability, Weapon1/2);
  S1..S4 → FUN_004cb890; DD (0xc) → FUN_004cb2c0. A mode MonSounds
  remaps (+0x7c / +0x84 / +0x8c with a negative +0x80 / +0x88 / +0x90)
  plays as the other.

FUN_004b9a00 (sound ECX, unit EDX, delay, ...) queues a Sounds.txt row,
`delay` ticks on (entry +0x34 = now + delay). The row's Group Size picks
a random member.

### The dispatch key, FUN_004ca2c0 / 004ca320 / 004ca380

Three near-identical functions (confirmed by decompile, each `pUnit == 0`
giving `UNIT_COUNT` / classId / mode `-1`) read a unit's dispatch key off
`eUnitType` and `nClassId`, then `GetAnimOrSeqMode` for the mode, and for a
**player** only (`eUnitType == UNIT_PLAYER`) call
`SKILLS_GetStateTransformGfx(pUnit, &eUnitType, &nClassId, &nAnimMode,
".\UNIT\UnitSnd.cpp", line)` (0xb01 / 0xb0d / 0xb19) to let a States.txt
transform (gfxtype / gfxclass, [compcode.md](compcode.md), [gfx.md](gfx.md))
override the triple before it's used:

- `FUN_004ca320` **snd_unit_type** (Ghidra GetSndUnitType) returns `eUnitType` — the mode
  dispatcher above (FUN_004cc5b0) branches Player vs Monster on it. Verified
  against game.exe by `tools/emu/snd_unit_type.py`, which mirrors the mode
  twin's rig and hooks only `FUN_00645270`, writing a transformed type back
  through its pointer; five planted defects are caught.
- `FUN_004ca2c0` **GetSndUnitClassId** returns `nClassId` — a monster's
  MonSounds row or a transformed player's effective class.
- `FUN_004ca380` **snd_unit_mode** (Ghidra GetSndUnitMode) returns `nAnimMode` — the effective
  mode (SQ masked to a plain attack mode by a transform, for instance). The
  unit arrives in ESI; a null unit defaults the type to 6 and the class to −1.
  Verified against game.exe by `tools/emu/snd_unit_mode.py`, which scripts the
  unit's fields, lets `FUN_00621190` run for real and hooks only
  `FUN_00645270` as a recorder (it may write a transformed mode back through
  the mode pointer); four planted defects are caught.

So a Druid under a States.txt transform (werewolf / werebear, or any
other state with a gfxtype) picks its swing and impact sounds as the
*transformed* class and mode, not the caster's own. d2d's sound dispatch
(`Fight::set_pmode`, `components/game/fight/setup.cpp`) reads
`actor->character.character_class` and the real `mode` directly and has
no equivalent `SKILLS_GetStateTransformGfx` override: a shapeshifted
Druid's swing/impact table lookup in d2d always uses the human class.
Not ported — the override needs the transform's gfxclass/gfxtype plumbed
into `Fight`, which touches more than sound; left for a future gfxtype
pass (compcode.md already carries the general transform reading).

## The swing, FUN_004cb6a0

The player's weapon hit class (FUN_00623c20: the weapon's
`Weapons.txt hit class` via FUN_0062a180, none: 1 hand to hand) indexes
the 8-byte table at **0x727ed8** {sound, frames}:

| hit class | sound | frames |
|---|---|---|
| 1 hth | 251 weapon_punch | 6 |
| 2 1hss | 262 weapon_1hs_small | 6 |
| 3 1hsl | 268 weapon_1hs_large | 6 |
| 4 2hss | 274 weapon_2hs_small | 8 |
| 5 2hsl | 280 weapon_2hs_large | 8 |
| 6 1ht | 286 weapon_1ht | 6 |
| 7 2ht | 292 weapon_2ht | 8 |
| 8 club | 268 weapon_1hs_large | 6 |
| 9 staf | 298 weapon_staff | 6 |
| 0, 10..13 | none | |

Its delay (FUN_004ca500) is `(frames x 256 + 128) / speed` ticks, speed
being the animation's rate (unit +0x4c, 256 = a frame a tick; IAS in it).
A swing plays hit or miss.

## Block and kick

- **Block** (BL, FUN_004cb860 → FUN_004ca810): the low nibble of the
  player's hit class (unit +0xb0): 1..9 → 398 block_weapon, 10 / 11 (bow,
  crossbow) → 401 block_arrow, anything else none (claw 12, overhead 13,
  none 0; the byte table at 0x4ca864). It sets the unit's last sound (+0x7c)
  too. The class is the last landed hit's, not the blocked attack's: a
  block sets result flag 0x10 and clears flag 1 (FUN_0057ec10, from
  FUN_0057dfb0's 1), and FUN_0057cee0 copies the hit class into the server
  unit's +0xb0 only with flag 1. A landed hit reaches the client either as
  the GH, or, too small for one (FUN_0057cb00, no stun), as unit flag
  0x8000, which makes FUN_00598220 send S→C 0x0c (FUN_00597cf0, +0xb0 at +7).
  No hit packet goes out for a block, so the client keeps the class of the
  last hit. A block before any hit plays nothing.
- **Kick** (KK, in FUN_004cc5b0): 255 weapon_kick on the player, an
  Assassin's 4 ticks on (FUN_004b9a00's delay), any other class's at once.

d2d: `sound_ids::block` / `kKick` / `kKickDelayMs`, `Fight::set_pmode`;
`Hero::shown_class` keeps the last landed hit's class, a GH or not (none
again in a new game, `Fight::new_game`).

## Struck, FUN_004cc410 → FUN_004ca560

The struck unit's hit class (unit +0xb0, the last hit's) gives two
sounds, both at once:

- **Impact**, the low nibble: 1 → 321 impact_punch; 2..5 → 341
  impact_blade_swing; 6, 7 → 335 impact_blade_thrust; 8, 9 → 329
  impact_blunt; 10, 11 → 347 impact_arrow; 12 → 325 impact_claw.
- **Element layer**, the high nibble (a skill's HitClass, OR-ed into the
  hit): 0x10 → 0x17b with an impact; 0x20 → 0x164 with one, else 0x161
  (impact_fire); 0x30 → 0x167 without one, else 0x16a unless dying (the
  mode passed is DT, 0); 0x40 → 0x174 / 0x170; 0x50 → 0x178 unless an
  impact and dying; 0x60 → 0x17e; 0x70 → 0x18b; 0x80 → 0x956; 0xb0 → 0x187.
- A monster whose MonStats2 flags have **bit 13, `critter`** (FUN_004638a0
  over the record at +0xa90, +4; checked under tools/emu: exactly the 10
  critters) plays neither. Zombies and Fallen (`soft`) do.
- Then a monster's MonSounds HitSound / DeathSound; a monster in state
  0x92 plays nothing (not ported).
- Diablo's death (0x4cc520): when the row just played is 0x2e9
  (`diablo_death`), the next two rows follow on FUN_004b9a00's delay:
  0x2ea `diablo_death_schwing` at 0x6a ticks, 0x2eb `diablo_death_hit` at
  0xc1 ticks (`sound_ids::kDiabloDeath*`).

The hit class: Weapons.txt `hit class` (hitclass.txt codes: hth 1, 1hss 2,
1hsl 3, 2hss 4, 2hsl 5, 1ht 6, 2ht 7, club 8, staf 9, bow 10, xbow 11,
claw 12, over 13), Missiles.txt HitClass for a missile (a number, not a
code: FUN_00661b20's column list reads it as type 4, a byte, into record
+0x94; arrow 10, javelin 6, goospit 0xb0), Skills.txt HitClass (+0x134, a
number) OR-ed in (Bash 112 = 0x70).

## Skills (Skills.cpp, client)

Skill record (`[0x744304]+0xb98`, 0x23c bytes): +0xfc stsound, +0xfe
stsoundclass, +0x100 dosound, +0x102 / +0x104 dosound a / b, +0x10a tgtsound,
+0x10e prgsound, +0x122 ItemCastSound; flags (+4): bit 13 stsounddelay, bit 14
weaponsnd.

- **Start** (FUN_004c6140, any unit starting a skill): stsound, or
  ItemCastSound when cast from an item; stsounddelay holds it back the swing's
  frames less 3 ticks (FUN_004ca500 − 3); weaponsnd plays the weapon's swing
  (the 0x727ed8 table) at the swing's delay; stsoundclass when the caster is a
  player of the skill's charclass (+0xc), unless an item cast has its own.
- **Do** (FUN_004c6680, its client do-function done): dosound on the caster,
  tgtsound on its target (FUN_004648f0), none without one.
- **dosound a / b** (+0x102 / +0x104): only two places read them: an
  objdump of game.exe's .text for 16-bit loads of `[reg+0x102]` /
  `[reg+0x104]` finds 0x4c9c00 (FUN_004c9b40), 0x4f45c7 and 0x4f45e8
  (FUN_004f4590), and no others. Jab's cltdofunc 16
  (FUN_004f4590, table 0x727ba8) plays dosound a on a player, dosound b on a
  monster, when the unit's frame event (+0x4e, set from the sequence or
  AnimData frame) is 3. The client runs the do on each event 1..4 frame
  (LAB_004af4d0 → FUN_004c68f0 → FUN_004c6680; 1..3 only until the start
  call has run), so Jab's weapon_1ht / weapon_2ht plays on its sequence's
  event-3 frames: 3 with a javelin (1ht) or a spear (2ht), none bare-handed.
  Of the monsters with Jab only Duriel's MonSeq (seq_durieljab) has event-3
  rows; the scarabs', the Act 2 guards' and hirelings' and the lancers' play
  nothing. Cltstfunc 25 (FUN_004c9b40, table 0x727a90: Charge,
  SerpentCharge) reads dosound a too, but Charge's is empty; a monster's
  plays its MonSounds Skill1..4 for the MonStats slot holding the skill
  (FUN_004f4f40). Strafe's and Vine Attack's dosound a / b are never read
  (neither reaches those two functions).
  d2d: `Skill::do_sound_a` / `do_sound_b` / `clt_do_func`; the player's in
  `Fight::strike` (`Hero::seq_sounded`), a monster's through
  `Monster::seq_sounds` (ai.cpp's sequence rows) in `Fight::monster_sounds`,
  dropped for a monster that is dead or away from the players.
- **A monster's start.** The server's skill start sends S→C 0x4c / 0x4d
  for monsters too (builder `FUN_00597d70`); the client's unit commands
  0x16 / 0x15 (`FUN_004c6eb0` / `FUN_004c6f40`) call FUN_004c6140, whose
  sounds (0x4c64a4..0x4c65d3) test the unit type only for the class sound
  (type 0, at 0x4c6581): a monster plays the stsound as a player does, with
  the weaponsnd swing and stsounddelay timed by its MonStats2 HitClass
  (+0x14, `FUN_00623c20`) and its rate (+0x4c), and no class sound. A
  cltstfunc that gives 0 silences a stsuccessonly skill (flag bit 12,
  0x4c649e). The zero path first clears the selected skill
  (`FUN_00620210`) and, for a player or monster, runs `FUN_00480e70`;
  stsuccessonly then returns before every start sound and the cast-overlay
  block. Without stsuccessonly, the sounds and overlay still run even though
  the function eventually returns 0. Oracle `tools/emu/skill_start_sound.py`
  covers the caller's sound gate (unit types 0, 1, 2; item casts; the three
  flags; a cltstfunc giving 1, 0 or none).

  The two stsuccessonly cltstfuncs are checked by
  `tools/emu/skill_start_success.py` against `rules::client_start_succeeds`:

  - Hydra's **FUN_004e39a0** gets the caster's room from `FUN_00620bb0`,
    resolves the selected unit or path point through `FUN_004c52e0`, and
    searches the caster room and its neighbours for that point through
    `FUN_00463740`. A missing caster room, unresolved target room, invalid
    Skills.txt id or null row returns 0. With a row, its `InTown` bit
    (record `+5 & 1`) permits the point; otherwise `FUN_0061ab00` returning
    town refuses it. It writes no unit or global state.
  - Charge's **FUN_004c9b40** first needs the selected skill node
    (`FUN_00620250`), a valid Skills.txt row and the unit's dynamic path at
    `+0x2c`. It refuses the local player's already-selected node when that
    node has flag 1. A player whose current target is already in melee
    (`FUN_00622c40`) queues the target command (`FUN_004c7630`) and returns
    1. Otherwise it may play dosound-a for a player or the matching
    MonSounds Skill1..4 for a monster (`FUN_004f4f40`), stores either the
    target type/id or 6/0 when no target or state 0x36 is present, sets field
    `+0x24` to 7 (15 for Duriel), and builds the client path at
    `max(velocitypercent, 100) + Param1` percent. It then marks node flags
    `0x1001`, clears `+0x20`, attaches FUN_004c7950's kind-6 target stat list
    with callback FUN_004c7890, and returns 1. Those sound, selected-skill,
    path, node and target-list changes are client-side effects; none can turn
    the accepted path back into a failure.

  d2d: `rules::sound_ids::skill_start`; `Monster::skill_sound` set where
  the AI starts a skill (`ThinkCtx::use`, teleport, Charge's start,
  DiabRun), played in `Fight::monster_sounds`. Mephisto's, Diablo's, the
  Council's and the Summoner's casts, Zakarum priests, Fallen Shaman's
  resurrect and the sand maggots' burrow / emerge are the classic ones.
  `Fight::monster_sounds` evaluates the status before both effects. Hydra
  uses the recorded cast point and level rooms; Charge starts are recorded
  only after the authoritative server path or in-reach swing succeeded, so
  their live monster has the skill/path prerequisites and is not the local
  player special case.
- **prgsound** (+0x10e, a word; empty loads 0): the readers of `[skill
  +0x10e]` in .text are six client functions, each playing through
  `FUN_004b9a00` (ECX the sound, EDX the unit, 0 none: unplaced), and only
  for a sound above 0:
  - cltprgfunc 12 (`FUN_004f30a0`, Tiger Strike) and 13 (`FUN_004f31a0`,
    Cobra Strike), table 0x727ba8 [12] / [13]: `FUN_004c6ac0` writes the
    charge count into the aurastate's (+0x80) list as its stat (+0x54,
    aurastat1) and runs cltprgfunc[count - 1]. Each plays prgsound +
    min(count, 3) - 1 on the caster (assassin_chargeup_tiger_1..3, Sounds.txt
    2297..2299; cobra 2282..2284), the count read only for a progressive skill
    (+4 & 4, `gadwBitMasks[2]` at 0x6ce270: the six progressive rows) whose
    state and stat are in range and whose list is on the unit, else the first
    row. 12 plays nothing without a target (`FUN_004648f0`); both put the
    prgoverlay (+0x10c, the same offset) on, 12 on the target, 13 on the
    caster (`FUN_00470390`, not ported). V (`tools/emu/charge_up_sound.py`,
    300 cases; `tests/test_charge_up_sound.cpp`). d2d:
    `rules::sound_ids::charge_up`, cued by `Fight::charge` (the player's and a
    Shadow's).
  - cltstfunc 15 (`LAB_004e3060`, Inferno and Arctic Blast, table 0x727a90
    [15]; fastcall unit, skill id, level): with the skill id in range and
    state inferno (0xc) not on the unit (`FUN_00639df0`), the prgoverlay
    (+0x10c) on the unit (`FUN_00470390`, mode 2) and the prgsound (+0x10e)
    unplaced (`FUN_004b9a00`, EDX 0). Then it looks for the state's stat list
    on the unit (`FUN_006256b0`): found (only ever the client's own: States.txt
    inferno is nosend, which `FUN_005711d0` tests at 0x5712f0, so no state
    packet brings the server's 0xc to the client), it sets the unit's sequence frame 8, its frame count
    (+0x48) 0x500 and the list's timeout 7 (`FUN_006260b0`: flag 2, +0x18) and
    returns 1; not found, it makes the client's own (`FUN_006251f0(0, 2, 0x15,
    unit type, id)`: flags 2, timeout +0x18 = 0x15), attaches it (`FUN_00626e10`),
    sets its removal callback `LAB_004e3050` (clears state 0xc on the owner,
    `FUN_00639db0`), its state 0xc (`FUN_006252d0`) and the unit's bit on.
    The timeout is counted down a frame at a time for the local player (any other
    unit the client steps does too: `FUN_00480810` -> `FUN_00627460(unit, 0)`: minus 1, and at 0 or
    less the list is removed, `FUN_00626c00` -> `FUN_006269f0` calls the
    callback). So a start while the list is on is silent and holds it 7 more
    frames; one 0x15 frames after the first (or 7 after the last) plays the
    prgsound again. Only Arctic Blast has a prgsound (druid_windcast, not a
    loop). d2d: `Fight::set_pmode` at the start, `Hero::inferno_list` the
    client's list's end, placed at the caster;
    `tests/game/test_inferno_list.cpp`. Not ported: the overlay, the sequence
    frame and frame count. The server's `Hero::burning` doesn't count:
    `tools/emu/state_nosend.py` runs `FUN_005711d0` over every state (on and
    off), and inferno is never sent. The cltstfunc itself is read, not run.
  - cltstfunc 46 (`FUN_004f0160`, Baal Taunt): quests-act5.md.
  - cltdofunc 78 (`FUN_004f0cd0`, 'mon death sentry'): after its cltmissile
    (+0xea, corpseexplosion) is made at the skill's target spot
    (`FUN_004cdb40`, the spot from cltstfunc 50 `FUN_004f0c20`: the corpse),
    the prgsound on that missile (necromancer_corpseexp_1). d2d: at the
    corpse, in the Death Sentry's blast (`Fight::pet_cast`). Cited.
  - state setfunc 7 (`FUN_004d9090`, table 0x72a690 [7]) and remfunc 4
    (`FUN_004d90f0`, 0x72a710 [4]): the state's skill (its list's stat
    0x15e) has its prgsound played on the unit as the state comes on, and
    stopped as it goes when `FUN_004ca900` finds it still on the unit
    (`FUN_004ba790`). Only state hurricane has them: druid_hurricane, a loop.
    d2d: `ClientSession::state_loops`, the player's own (draw.cpp). Cited.
  Nothing else reads +0x10e as a skill's: `FUN_00466870` and `FUN_005a3d20`
  read other records.
- Not ported: a monster's Charge start sound (FUN_004f4f40).

## Missiles

Missiles.txt record (+0xb64, 0x1a4 bytes): +0x12 TravelSound, +0x14 HitSound,
+0x34 ProgSound. TravelSound plays on the new missile (FUN_004cd540), so a
looping one lasts its life; HitSound on it as it strikes (FUN_004d2d70).

## States

States.txt record (+0xbc, 0x3c bytes): +0x26 onsound plays on the unit as the
state comes on (FUN_004d9b20, S→C state packets), +0x28 offsound as it goes
(FUN_004d9c30).

## The player's own

Per class (0x72a008 → 11 dwords): hit, death, impossible, needmana, needkey,
cantcarry, cantuseyet, not_in_town, chat_a, the first quest line
(act1_complete_andariel), the first footstep (light / medium / heavy walk
dirt). The row pointer FUN_004ca3e0 (`UNITSND_GetBaseSoundId`) returns for
each class, and the row's hit / death / step dwords, match `kPlayerVoice`
for all 7 classes (oracle `tools/emu/unit_snd_tables.py`). FUN_004cc410
plays hit on GH / KB and death on DT, after the impact;
the hit (modes 4 / 0x13) not while one of the player's speech lines plays
(FUN_004b9e90 → FUN_004b9700: a playing instance, state 1, rows 0xb76..0x1230,
the unit in its list +0x28). FUN_004cb9c0's 0x13..0x18 (below) take the same
guard, then skip the line when it's the last one played (DAT_007c88c8) within
75 client frames of it (DAT_007c88c4); the chat lines 0x19..0x20 only the
guard. d2d: `Cues::Cue::hush`, `Fight::class_voice`.

Unit sound events (server FUN_00553380(unit, id) → client FUN_004cb9c0):
0x13 impossible, 0x14 cantuseyet, 0x15 needmana, 0x16 needkey, 0x17 cantcarry,
0x18 not_in_town; 0x19..0x20 the chat lines (+0x20 − 0x32 + 2 id); 0x21.. a
quest line (+0x24 − 0x21 + id), some delayed (FUN_004dcd40). Quest
completions seen: 0x21 Andariel, 0x23 Den, 0x24 Tools, 0x25 Tower, 0x30 Cain,
0x30 Cain, 0x32 Radament, 0x33 Summoner, 0x34 Tainted Sun, 0x36 Tombs,
0x40..0x43 Act 3, 0x48 Jade Figurine found, 0x4a Izual, 0x4b Diablo. d2d now
plays the matching class cues for Cain's rescue (0x30), the Seven Tombs
aftermath (0x36), Act 3 completions (0x40..0x43) and the first pick-up of
the jade figurine (0x48, FUN_005ba6a0, quest 20 bit 6). Act 1's
`act1_find_tree` is event 0x2d when the Inifuss Tree gives the scroll;
`act1_find_cairn` is event 0x27, throttled to every 64th Cairn Stone use
without the scroll.

**A held quest line and event 0x5c.** Some quest events start the
client's quest-line sequence (FUN_004dcd40; ECX, EDX, then five on the
stack): the music off (FUN_004ba8f0), sound ECX at now + EDX, the event's
line kept (`DAT_007c89f4`) and played at now + the fourth stack argument
if the fifth is set, the music back at now + the first stack argument;
the sound tick (FUN_004dcaa0, 0x4dcb6a..0x4dcc16) runs it, a line playing
on the player (EDX) unless FUN_00464820 says no. Event 0x25 (the Tower,
0x4cbaad) passes ECX 0, EDX 0, 0x5dc, line, 0, 0: the music off for 1500
ticks (60 s) and **the line not scheduled**. It's the Countess's treasure
that plays it: the towerchestspawner (FUN_005af300) at 1 frame left sends
unit event 0x5c on its chest (0x5af381), and the client's 0x5c
(FUN_004cbde0 → FUN_004dce10, ECX 0x19, EDX 1), while a sequence runs,
schedules the kept line at now + 25 ticks (1 s) and the music back 50
ticks after that. No 0x5c within the 60 s: the music comes back with no
line.

**Find lines (client, FUN_004cc270).** The other `find` lines never go
through the server: the client's sound tick (FUN_004dcaa0) notes when the
player's level (FUN_00481780) changes, and once it has stayed 62 ticks
(`> 0x3d`) calls FUN_004cc270 for it once (0x7c8a04). That one skips the
level last looked up (0x7c88cc) or already marked (0x7c78b8, a dword per
level, cleared for a new game by FUN_004ca280), and finds the row holding
it in the table at 0x72a2c4: 14 pointers, 0-terminated, to 0x30-byte rows
{10 level ids, 0-terminated; +0x28 a quest flag-word address (0x723f38's rows +0; its +4 the quest id); +0x2c the u16 event}. Every
level in the row is marked, whether it then speaks or not. It speaks
(FUN_004cb9c0) when:

- FUN_004a4180(quest): the quest is open in this game (S→C 0x5e,
  FUN_004b92e0), its flag word (the quest id's row of the 16-byte table
  0x723f38) has the game's bit 13 clear and the player's bits 1, 0 and 14
  clear; the Den also needs its log state (FUN_004a1950, +0x265) under 5;
- the player's last sound (unit +0x7c, set by FUN_004cb6a0) is over 62
  frames old (`0x3e < now - +0x7c`, so 63 on) and no class voice (Sounds
  0xb76..0x1230) is playing (FUN_004b9c20: it walks the playing-sound list
  at 0x7c5458 and answers 1 for a record whose state +0x30 isn't 2 and
  whose id +4 is in that range). The only writer traced is FUN_004cb6a0, the
  swing (above); FUN_004cb860's block stores the frame to 0x7c88bc in the
  decompile, not +0x7c (the line above says +0x7c: not re-read).

| Levels | Quest word | Event | Line |
|---|---|---|---|
| 17 | 2 | 0x26 | act1_find_burial |
| 34–37 | 6 | 0x28 | act1_find_catacombs |
| 8 | 1 | 0x29 | act1_find_den |
| 29–31 | 6 | 0x2a | act1_find_jail |
| 26, 27 | 3 | 0x2b | act1_find_monastery |
| 20–25 | 5 | 0x2c | act1_find_tower |
| 38 | 6 | 0x2e | act1_find_tristram |
| 2–7 | 1 | 0x2f | act1_find_wilderness |
| 74 | 13 | 0x37 | act2_find_arcane |
| 58 | 14 | 0x38 | act2_find_clawviper |
| 110 | 35 | 0x4c | act5_find_wilderness |
| 121 | 38 | 0x4d | act5_find_nihlathak |
| 120 | 39 | 0x4e | act5_find_mountaintop |
| 132 | 40 | 0x4f | act5_find_worldstone |

d2d: `rules::kFindLines` (checked against game.exe in test_exe_tables),
`World::find_voice`. "The last sound" is the swing's start (`Player::swung_at`,
latched from the player's A1 / A2, a Barbarian's S3 and an Assassin's S4
mode start with no SQ sequence; test_find_voice_wait). "No class voice
playing" is still the class's last line within 62 ticks (`voice_at`): the
World has no sound lengths or playing list. Not run as an oracle (the client's
sound globals).

Nine `find` lines still have no trigger: Act 2's radament, summoner,
tomb_decoy, tomb_true (0x39–0x3c) and Act 3's beneath, blackened, drain,
guardian, lamesen (0x44–0x47, 0x49). No server call to FUN_00553380 makes
those ids (all 97 sites read, computed ones included; it's the only writer
of the unit's event, +0x6e with flag 0x400), and the client's own calls to
FUN_004cb9c0 are the refusals, the mana check and this table. See
stubs.md. The same holds for two completions, act2_complete_tightspot
(0x35) and act3_complete_beneath (0x3f), and for act2_begin_tainted
(0x31), act2_near_tightspot (0x3d) and act2_trigger_field (0x3e):
no site passes them, constant or computed (checked again 2026-10-25,
and 2026-11-11: the 99 calls to FUN_00553380 in the code, each one's EDX
read back to its `mov` or `lea`;
the pass-through helpers FUN_00595420 / FUN_005455f0 / FUN_0055c9a0
only get 0x25, 0 and 0x13 / 0x17).

## Quest music (FUN_004dcd40)

The quest-line sequence above, with its arguments. `FUN_004dcd40` (ECX the
jingle, EDX its delay; then back, from_block, the line, its delay, speaks)
fades the music out (`FUN_004ba8f0`: each playing music-range sound by its
Fade Out) and, with from_block, sets the current song's next start to its
Block 1 cue (0x4dcd7e: the song record's +0x50 + 4 × from_block), else to
its start. The sound tick (`FUN_004dcaa0`, 0x4dcb6a..0x4dcc16) plays the
jingle at now + EDX (`FUN_004b9a00`, no unit), the line at now + its delay
when speaks (on the player unless `FUN_00464820` says no), and at now + back
fades the jingle (`FUN_004ba890`) and lets the level's song start again.
The clock is `FUN_0044db00` (DAT_007a0498), 25 a second. In address order:

| Address | Trigger | Jingle | EDX | Back | Line at | Speaks | From block |
|---|---|---|---|---|---|---|---|
| `0046b146` | S→C 0x89 event 3, the staff placed (`FUN_0059dd80`) | music_quest_horadric | 0 | 725 | 0 | no | yes |
| `0046b33e` | 0x89 event 14, the forge's third blow (0x5b5dfc) | music_quest_forge | 0 | 350 | 0 | no | no |
| `0046b883` | the orb monster (0x16e) dies | music_quest_compelling | 0 | 350 | 0 | no | no |
| `0046bc28` | Izual (0x100) dies | music_quest_izual | 0 | 250 | 0 | no | no |
| `004cba72` | unit event 0x23, the Den | music_quest_den | 0 | 300 | 250 | yes | yes |
| `004cba9c` | 0x22, Blood Raven | music_quest_bloodraven | 475 | 800 | 525 | yes | yes |
| `004cbac0` | 0x25, the Tower | none | 0 | 1500 | 0 | no | no |
| `004cbae4` | 0x21, Andariel | music_quest_andariel | 0 | 475 | 425 | yes | no |
| `004cbb0e` | 0x32, Radament | music_quest_radament | 475 | 1100 | 525 | yes | yes |
| `004cbb35` | 0x34, the Tainted Sun | music_quest_tainted | 0 | 425 | 375 | yes | yes |
| `004cbb5c` | 0x42, Mephisto | music_quest_mephisto | 0 | 425 | 375 | yes | no |
| `004cbb83` | 0x4b, Diablo | music_quest_diablo | 0 | 475 | 325 | yes | no |
| `004cbbaa` | 0x50, Shenk | music_quest_shenk | 0 | 500 | 475 | yes | yes |
| `004cbbd1` | 0x52, Nihlathak | music_quest_nihlathak | 0 | 550 | 400 | yes | yes |
| `004cbbf8` | 0x53, Baal | music_quest_baal | 0 | 525 | 425 | yes | yes |

The line is the class row's +0x24 + event - 0x21: for 0x50, 0x52 and 0x53,
`<class>_act5_defeat_overseer`, `_defeat_nihlathak` and `_defeat_baal`.
`tools/emu/quest_music_events.py` runs `FUN_004cb9c0` for events 0x21..0x53.
The server sends 0x4b from `FUN_005b49c0` to each player with Terror's End
bit 13 (0x5b4a20). d2d: `rules::QuestMusic`, `World::music_cue` and
`rules::quest_line_due` (the line's delay), `Audio::quest_music`
(`test_quest_music`).

**The four the client starts itself.** Two come from S→C 0x89 (handler
0x4b9330 → 0x46b630, the table at 0x7129d8): event 3's entry
(0x46b100) and event 14's (0x46b300). Each looks for its object (152 the
orifice, 376 the Hellforge) among the units of the local player's room's
near list (`FUN_00463de0`, `FUN_00620bb0`, `FUN_0065a620` over
`FUN_00619790`'s rooms) and plays the jingle only when it's there; event 14
also plays quest_hellforge_smash (0x23) on the forge. The server sends 3
from `FUN_0059dd80` (the staff placed in the orifice) and 14 from the
Hellforge's third blow (`FUN_005b5c10`, 0x5b5dfc), each to the whole game
(`FUN_00545760`). Nothing plays music_quest_horadric when the staff is
made: these four `mov ecx` sites are the only immediates of 0x124f,
0x1251..0x1253 in the code. The other two are the questcomplete mod's (22)
client hook for event 1, after a mode change: `FUN_004aff60` (the monster's
unit command) ends with `FUN_004ade50` → `FUN_004add90`, which runs the
table at 0x724e28 by mod × 5 + event; mod 22's entry is 0x4ad2f0. In mode 0
(death) it switches on the class: 0x100 Izual → 0x46bc10, the jingle; 0x16e
the compelling orb → 0x46b850, the jingle when object 386 is in the orb's
near list (the server's `FUN_005dfee0` asserts it is). The orb dies by
`FUN_005ddfc0` (mode 0) on the second hit with Khalim's Will
(`FUN_005bb980`). d2d: `World::music_cue_near`, for each player whose
room's near list holds the unit (`test_quest_jingles`). For the two deaths
that is d2d's reading of "a client that has the unit": which rooms' units
the server sends a client isn't traced here.

## Footsteps (FUN_004caf60 → FUN_004caeb0)

A walking / running unit plays a step on the tick whose animation position
(unit +0x44, 256ths of a frame; +0x4c a tick; +0x48 its length) is nearer a
footfall than the ticks either side (FUN_004e4180's distance round the
period); footfalls FsOff + k × length / FsCnt (players: 2 a cycle, from 0),
each at least ⅔ of a step after the last (+0x84). The row: the first
(players' class table +0x28; monsters' MonSounds Footstep) + 4 × (material −
1) + 24 running. Material (FUN_004cadb0): the floor tile under the unit, its
DT1 material flags 0x20 → 1 dirt, 0x08 → 2 indoor stone, 0x10 → 3 outdoor
stone, 0x40 → 4 sand, 0x400 → 5 snow, 0x80 → 6 wood; none, the level's
SoundEnviron Material 1 (FUN_004817a0 → FUN_00481920 +0x1c; 1 unless 1..6).
When several floor tiles share the cell, FUN_004cadb0 uses the first, and
the level default when that tile's flags name none. It looks in the unit's
room (FUN_004cace0: the room's floors, FUN_00619660, 0x30 bytes a record,
cell at +8 / +0xc, tile at +0x18), then in each room of its near list
(FUN_00619790). **Verified**: `tools/emu/floor_material.py` runs
FUN_004cadb0, FUN_004cace0 and FUN_004cad60 for real (20,000 cases, none
differ). The Rogue Encampment's floors never name a material: none of the
floor tiles in its DT1s (LvlTypes 1 by LvlPrest 1's Dt1Mask, FUN_0066f240)
has one of those flags, so every step there takes SoundEnviron 1's
Material 1, dirt, as d2d's do (`test_camp_floors`). `Fight::floor_material_at`
asks `floor_material_near` for the unit's room (`room_of`), then each room
of `near_rooms`, and a neighbour level's tiles are shifted by the two world
origins (`test_floor_material`). A monster's
FootstepLayer plays with it at FsPrb %.

## Monsters (MonSounds.txt, 0x96bc5c)

Record: +4 Attack1, +8 Att1Del, +0xc Att1Prb, +0x10 Weapon1, +0x14 Wea1Del,
+0x1c.. the same for 2, +0x34 HitSound, +0x38 HitDelay, +0x3c DeathSound,
+0x40 DeaDelay, +0x44..+0x50 Skill1..4, +0x54 Footstep, +0x58 FootstepLayer,
+0x5c FsCnt, +0x60 FsOff, +0x64 FsPrb, +0x68 Neutral, +0x6c NeuTime, +0x70
Init, +0x74 Taunt, +0x78 Flee, +0x7c.. CvtMo / CvtSk / CvtTgt.

- S1..S4 play Skill1..4 (FUN_004cb890); GH and KB the hit sound.
  FUN_004cb890 holds one sound: Skill 0xa84 (Sounds.txt `creature_chicken_1`, the chicken's
  MonSounds Skill1, the only row with it) within 0x19 client frames (FUN_0044db00) of the unit's
  last mode sound (+0x7c). No chicken reaches an S mode in 1.14d: the server never makes one
  (FUN_0054e490), and the client critters' moves (FUN_0046c960 / FUN_0046c7d0 from FUN_0046ccd0)
  hand FUN_004aff60 a walk whose mode argument FUN_0046c960 never reads. So the hold never
  applies, and d2d keeps none (traced 2026-12-17).
- **Init** as the monster first shows, outside town (FUN_004cc380).
- **Neutral** (FUN_004cb460), standing, walking or running: a 1-in-15 roll
  (the client's seed) when it's 30 + rand(90) ticks after any monster's last
  neutral, NeuTime after its own last mode sound (+0x7c) and neutral (+0x80),
  outside town, and within dx² + (2dy)² < 490000 client pixels of the player
  (about 31 subtiles, FUN_004b9e10).
- Dying stops its own playing sounds (FUN_004cb2c0, below: ported); attacking
  fades its neutral (FUN_004cb220). The fade isn't ported.
- Taunt and Flee arrive as S→C unit sound events (FUN_004cbde0 0x10 / 0x11)
  the AI sends. d2d plays each MonSounds Taunt on S2 and the Fallen's Flee
  when it retreats after a nearby unit dies.

### The dying stop, FUN_004cb2c0 (unit_sound_stop_own)

One unit pointer at [EBP+8], RET 4, no value worth checking. First
GetSndUnitType (FUN_004ca320): without type 1 it does nothing. Then
d2d_uniques_boss_sound(X) gives a MonSounds row R; a null R ends the
function, and a null X asserts at line 0xc2c instead. The walk visits the
unit's playing-sounds queue at +0x78 (nodes of {item at +0, next at +4}).
Per entry it searches the DAT_007c5458 list for the item (FUN_004b9ca0) and
takes that group's first row with sound_group_first_row (FUN_00481890); when
the row equals any field of R among +0x4, +0x1c, +0x34, +0x68, +0x44, +0x48,
+0x4c, +0x50, +0x70, +0x74 and +0x78 it stops the entry with FUN_004ba790
(item in ECX, X in EDX, 1 on the stack). **Verified**:
`tools/emu/unit_sound_stop_own.py` runs the function with its five callees
hooked (200 cases, mutation check). The callers are FUN_004cc410 with mode
0 (DT, for a monster: before its DeathSound starts) and FUN_004cc5b0 with
mode 0xc (DD).

The fields, by MonSounds' loader FUN_00656930: Attack1 (+0x4), Attack2
(+0x1c), HitSound (+0x34), Skill1..4 (+0x44..+0x50), Neutral (+0x68), Init
(+0x70, the string at 0x6ecd98), Taunt (+0x74) and Flee (+0x78, 0x6ecd88);
not Weapon1/2 (+0x10, +0x28), DeathSound (+0x3c) or the footsteps (+0x54,
+0x58). FUN_004ba790 with 1 takes the entry off the unit's list
(FUN_004ca8d0) and the unit off the sound's own unit list (+0x28,
FUN_00516980); a sound still held by another unit (a Compound merge's) plays
on, else FUN_004ba760 stops it, fading over its row's Fade Out (+0x40) when it
has one. An entry still waiting out its delay is on the list too (FUN_004b9a00
adds it as it's asked for), so it goes as well.

d2d: `Fight::monster_sounds` on DT / DD calls `Cues::release_on` with those
groups: the cues still due on it drop, and `play_cues` hands the release to
`Audio::release` (`rules::release_unit`, then the Fade Out). Tested by
`test_dying_stop`. A LAN joiner doesn't get it: the View carries sounds to
start, not releases.

## Objects (0x7295f8)

By objects.txt Id: 8 sounds, one as the object enters each mode
(FUN_004cb380; not as it first shows), and up to two looping rows each tied to
a mode (8 any; FUN_004cb3e0), replayed while it's in sight and in that mode.
Object 0x3d's loops are by mode at 0x728338. The 13 objects sharing record
0x729328 play only going to a later mode. Dumped whole into
`components/rules/sound/object_sounds.hpp`.

FUN_004cb380 (`UNITSND_GetModeChangeSound`) and FUN_004cb3e0
(`UNITSND_GetSpecialSoundByMode`) are each driven over every row of
0x7295f8 (`GetSndUnitClassId` hooked to hand back the row's own id) and
checked, mode by mode, against a model of their branches alone (the row's
own data, not a transcribed copy): a null row returns 0; the shared record
blocks on `prevMode > newMode`; the special-sound slots (row + 0x20..0x2c)
fall back from the first pair to the second, 8 meaning "any mode", and
class 0x3d reads 0x728338 instead. `--mutation-check` plants four defects
(swapped special-sound slots, the shared check dropped, the "any mode"
sentinel changed, class 0x3d treated like any other) and requires each to
be caught. Oracle `tools/emu/unit_snd_tables.py`.

One object calls on its own: the Gibbet (26, Cain caged in Tristram). FUN_004cb460's
object branch plays 0xe57 `cain_act1_help` on it while it's in mode 0, when the
player is under 0x14 off by FUN_006416d0 (the subtile deltas less both half
sizes, FUN_00620510: a player 2, an object its objects.txt SizeX; then the
smaller plus twice the larger, halved) and its +0x80 is still 0, then sets
+0x80 to the game frame (FUN_004cabc0): once per client unit. d2d:
`rules::unit_range`, `rules::object_call`, played by `ClientSession::object_sounds`
once per level visit.

## Items in the panels (client, UI\inv.cpp)

The item record (misc / armor / weapons.txt): dropsound +0x124,
usesound +0x126 (words, Sounds.txt rows), dropsfxframe +0x128.
- `FUN_004c1d60` (drop) / `FUN_004c17f0` (use, via `FUN_004c1e20`): the
  base's sound, then UniqueItems (quality 7: dropsound +0x84, usesound
  +0x86) or SetItems (quality 5: +0x82, +0x84) instead. A row counts only
  when its dropsound is > 0, for the usesound too.
- Use sound: as the cursor takes an item from a grid (`FUN_00487740`) or
  the belt (`FUN_00498a90`, no shift).
- Drop sound: as one goes into a body slot (`FUN_00490780` / `00490ba0`
  hands, `FUN_00490fc0` and others), the belt (`FUN_00498870`) or the
  merc's slots (`FUN_0048b7c0`). Taking a worn item off plays nothing there.
- Refused in a body slot: `FUN_0063de60` says no; if it would fit ignoring
  requirements (flag 1) and the item's class is none (7) or the player's,
  voice 0x14 cantuseyet, else 0x13 impossible (`FUN_004cb9c0`). The merc
  refused: `FUN_004cbde0(0x55)`, hireable female 0x1204 / male 0x1208
  "I can't use that" (monstats 0x10f, the rogue, is the female).
- Requirements `FUN_0062eaf0(item, unit, …, &str, &dex, &lvl)`: str/dex
  from ItemsTxt +0x10a / +0x10c, less stat 91's percent, −10 each
  ethereal; level against `FUN_0062b5b0` (the hover's Required Level);
  false for an unidentified item (flag 0x10) and a wrong class.

## The mercenary's voice (`FUN_004cbde0` 0x54..0x57), traced 2026-12-26

The merc answers an item given to it. **Not ported:** d2d plays none of these lines
(`Fight::feed_merc`, `Fight::feed_merc_item`, `World::apply(cmd::MercItem)`).

| Event | Rogue (MonStats 0x10f) | The others |
|---|---|---|
| 0x54 | 0x1207 hireable_female_thank_you | 0x1211 hireable_male_thanks_1 |
| 0x55 | 0x1204 hireable_fem_cant_use_that_ever | 0x1208 hire_male_cant_use_that_ever_1 |
| 0x56 | 0x1205 hireable_fem_cant_use_that_yet | 0x120b hire_male_cant_use_that_yet_1 |
| 0x57 | 0x1206 hireable_female_i_will_use_that | 0x120e hireable_male_i_will_use_that_1 |

- Shift and a right-click on a belt potion (`FUN_00498a90`): 0x54 for a healing,
  antidote or thawing potion (types 0x4c, 0x50, 0x51), else 0x55; the potion's own
  usesound isn't played then. The belt keys have no caller here.
- The item in hand on the portrait (`FUN_004936e0` -> `FUN_004934d0(1)`): 0x56 for
  an unidentified or broken item, 0x54 for those potions, 0x55 for a type its class
  doesn't take; nothing when it takes the type but fails the requirements (no 0x61).
  An item refused for any of these falls to the ground: `FUN_004936e0` leaves the press
  unhandled, so Storm hands it to the world's row under it (`FUN_0044bf40` ->
  `FUN_00462d00` -> `FUN_004629a0`), which sends 0x17, the drop. **Not ported:** d2d
  sends its 0x61 and keeps the item in hand (`update.cpp`, the merc's portrait).
  Oracle: `tools/emu/portrait_refused_drop.py --mutation-check`.
- The Hireling screen (`FUN_0048b7c0`) says 0x55 or 0x56 as it refuses (read, not run).
- The server's answer to 0x61 (`FUN_0054d230`, by S->C 0x2c): 0x57 once worn, 0x56
  when `FUN_0054ced0` fails, 0x55 for a type or a requirement it refuses, nothing for
  an unidentified or broken item or a potion.

`tools/emu/merc_voice.py --mutation-check` runs the belt, the portrait, the server
and the voice itself.

## NPC greetings (FUN_004e0590)

By MonStats class (FUN_004e0370's records from 0x72ae28, 0x18 bytes):
greeting, inactive, the first of three time-of-day lines, return; +0x10 the
last played, +0x14 when. Kind 2 plays the return line; else the greeting, kind
0 its inactive line in 1 of 2 (rand(2)), and the time-of-day line (Day phase
1 → first, 2–3 → second, else third) in 1 of 3 or when none was picked; the
group member drawn (FUN_00482680), redrawn up to 20 times while it's the last
one. Kind 1 is the town NPC's think greeting a player near it (S→C unit sound
0x12, on the player); kind 0 / 2 as its menu opens (FUN_004b66b0, from the
talk record's flags at 0x726850).

The menu-open greeting (FUN_004b66b0, asm 0x4b68c8..0x4b6964) looks the
NPC's class up in the talk table (0x726850, npc-talk.md): no record, it
greets (kind 0). With one:

- +0x12 set: cleared, and the greeting is kind 2 (the return line); after
  playing it FUN_004785b0(0x4d, ...) and `DAT_007c0db4` = 1.
- +0x15 clear: **no greeting at all.** Set: cleared, and it greets.

+0x15 is 1 in every record of the binary, and FUN_004b3e10 sets it in
every record again (re-picking gossip for those talked to, +0x11) when the
player's own room goes from a town to not a town (FUN_00460e70 on the room
change, FUN_0061ab00). So each NPC greets at the first menu open, then
not again until the player has left town and come back. FUN_004b4fd0 (the
menu again from FUN_004b6dd0) plays the kind 0 greeting under the same
+0x15 gate.

+0x12 comes from S→C 0x91 (26 bytes, handler FUN_0045e580 →
FUN_004b3510; the handler's copy is verified against a model, 2026-12-29:
`tools/emu/npc_returns_list_copy.py` pins the 26 bytes handed over): up to 12 u16 classes at +2 (0xffff unused); each one under
MonStats' count marks its record. FUN_004b32f0 clears +0x11 / +0x12 at a
game's start. The host sends 0x91 from FUN_00545100 (in FUN_00537340, the
level change, for acts 1, 2, 3, 5: the town NPC lists 0x7318b0 (6),
0x7318c8 (11), 0x7318f4 (7), 0x731910 (7)), listing those for which
FUN_00572470 says so: the player's congratulations bit for the class
(pcdata +0x60 + difficulty × 4, its second bitfield: the save's +0x2E5,
FUN_00572530), by the table 0x732738 ({class, bit}, `DAT_00732734` = 35
rows; a class not in it takes bit 0), LSB first (masks 0x6ce268). Nothing
is sent when none is set. The bits are set a whole town at a time by
FUN_00544fa0 (FUN_00572420 per class), on the first trip out of an act by
its end: Warriv (FUN_005467e0, quest 7 bit 0 clear) the camp's (list 0),
Meshif (quest 15 bit 0 clear) Lut Gholein's (1), the hellgate
(FUN_00546ac0, from the Durance's third level, word 0x17 bit 0 clear)
Kurast's (2). Tyrael's portal (FUN_005b5880, OperateFn 73) sets word
0x1c itself and marks none; FUN_005467e0's Tyrael branch (word 0x1c bit
0 clear) would mark Lut Gholein's again but can't run (bugs.md #116).
Harrogath's list (4) is never marked. The return line's C→S 0x4d {u16 class} (FUN_004785b0(0x4d))
clears the bit (handler FUN_0054c690 → FUN_005724c0, FUN_00410b50).
FUN_00537340's callers are FUN_005380d0 (the room change, when the
client's last room +0x1b4 was on another level) and FUN_0053aec0 (a warp
to another act), so 0x91 comes on every arrival in a town from another
level, within an act too. A game's start sends none: FUN_005394a0 calls
FUN_005381f0 (0x539577), which sets +0x1b4 to the start room before
FUN_005380d0 first runs. d2d: `rules::NpcReturns` (town_npcs.hpp),
`Player::returning`, set on each arrival in a town (`World::owe_returns`);
`tests/game/test_npc_returns.cpp`.

## Distance (FUN_004b9a00, FUN_004ba020, FUN_004dfc20)

A sound started on a unit (`FUN_004b9a00`, unit given) keeps its offset from
the player in client pixels (`FUN_004b97d0`: dx, 2 dy and 640 up; units by
`FUN_00620900`, path +8 / +0xc for types 0/1/3 and past 5, else the static
path's own +4/+8 — units.md, oracle `tools/emu/units_small.py
check_target_coords`; a d2d cell is 80 px of dx and of 2 dy). Its
record's Falloff (+0x47, Sounds.txt) picks a near and a far range:

| Falloff | near (`FUN_004825b0`) | far (`FUN_00482610`) |
|---|---|---|
| 0 | 60 | 400 |
| 1, other | 60 | 700 |
| 2 | 200 | 1000 |
| 3 | 400 | 1500 |
| 4 | 2000 | 2000 |

Every sound tick (`FUN_004ba020`) it isn't started, or is stopped
(`FUN_004df7b0`), once dx² + (2 dy)² (each clamped to ±2000) passes far².
Tracking rows (Sounds.txt Tracking, a unit list at +0x28) take their unit's
offset again each tick; others keep the one they started with. The volume
(`FUN_004dfc20`, 0..255): 255 within near, (far − d) × 255 / (far − near)
past it (d = √(dx² + 4dy²)), times Volume / 255, times `FUN_00516830`'s:
r = √(x² + y² + 2²) for (dx, 2 dy) / 320, capped at 100, and
255 / 10^(log2(r / 2) × 6 / 20), 6 dB down a doubling. Its pan is
dx × 127 / 400 + 128, clamped to 0..255. Both are amplitudes:
`FUN_005165f0` (lo, hi, v) is 2000 log10(v / hi) hundredths of a dB
(−10000 at lo, 0 at hi), so SetVolume is volume / 255 and `FUN_00515890`'s
SetPan leaves the near speaker whole and turns the far one down to
(255 − pan) / 127 (right of the middle) or pan / 127 (left).
`tools/emu/sound_falloff.py` runs `FUN_00516830` and `FUN_005165f0`;
`tests/test_sound_mix.cpp` holds the answers (`rules/sound_mix.hpp`). d2d
plays a world sound as two sources, one silent side each, straight to the
speakers (`AL_SOFT_direct_channels`), at those two amplitudes.

The level's ambient events (`FUN_004e42e0`) are placed the same way, kept
where they start: `FUN_004b99a0` (x, y, 0) → (x, y, 0 + 640) with x =
±(450 + rand(301)) (the sign rand(2) first) and y = rand(201) − 100, both as
`FUN_004b98f0` takes them (y is already 2 dy).

An object's loop starts as it enters a mode (`FUN_004cb460` returns at once
while its mode is unchanged). Stopped past its far range (state 2 in
`FUN_004ba020`), a sound whose record loops (+0x3e), has no Duration (+0x43)
and wasn't told to stop (+0x3d) goes back to waiting (state 0) instead of
being freed, and starts again the first tick it's back in range: walking
back to a torch brings its crackle back. (Record offsets: the Sounds.txt
field table in `FUN_00481950`: Volume +0x3c, Loop +0x3e, Duration +0x43,
Compound +0x45, Falloff +0x47.) A local game paused under the game menu
keeps playing sounds: `FUN_0044efa0` still runs the sound tick
`FUN_00482c20`.

`sample_slot_pick` (`FUN_004dfb50`, the 16 sample slots at `0x7c8a78`,
0x20 bytes each) first takes a slot with no sound (`+8`), the key at
`+4` equal to EBX and `FUN_00515710` 0. Failing that, it ranks the
sounds in the slots with that key with
`FUN_004b9da0` (ECX sound a, EDX sound b, two stack flags; `ret 8`): 1
when a's byte `+0x3c` is above b's, 0 below; equal, with the first flag,
1 when b's float `+0x18` is above a's and 0 below; then, with the second,
a's u32 `+0x34` above b's gives 1 and below 0; else 1 when b's address is
below a's (1: a ranks above b). The slot loop (flags 1, 1, `0x4dfba6`)
keeps the lowest-ranked sound; the new sound (flags 0, 0, `0x4dfbcb`)
takes its slot only when it ranks above it. Then, with a sample in the
slot (`+0`), the bumped sound's `+0x41` = `stream_samples_left` of it
(`0x4dfbdf`, only when the slot has a sound) and `sample_stop` on it
(`0x4dfbec`); the bumped sound goes to state 2 (`+0x30`), its `+0x2c`
and the slot's `+8` = 0, and the slot is returned to `FUN_004e01b0`
(not read here). No candidate, or a new sound that doesn't rank above
it, returns 0. `FUN_00515710` takes part only in the first pass. Oracle
`tools/emu/sample_slot_pick.py` verifies the pick: the rank comparator, the
key getter, the samples-left getter and the stop hook, with the record
fields and the 512-byte slot region read back after the run.

No call, jump or pointer reaches four helpers here (byte scan for the
address and E8 / E9):

- `FUN_004b9340` (a, b floats, `ret 8`): b when b ≥ a (or unordered),
  else a: the larger. `FUN_004b9370`: b when b ≤ a, else a: the smaller.
  `float_clamp` (`FUN_004b93a0`) does both inline.
- `FUN_004b9640` (ECX id): how many sounds in the `0x7c5458` list are
  playing (state `+0x30` 1) with that id at `+0x60` of their Sounds.txt
  record (`sound_row` of the sound's `+4`).
- `FUN_004b9b80` (ECX a 0x59-byte sound slot, EDX, two stack values;
  `ret 8`): `+0x49` = its `+0x1c`, `+0x4d` = EDX, `+0x51` = the first
  value, `+0x55` = their sum, `+0x45` = 1. Nothing traced reads them.

## In d2d

`tools/sound_coverage.py` lists the base install's sounds d2d can't play yet
(3,416 / 3,520 covered). Energy Shield, Barbarian Leap, restricted town skill
attempts, successful life / mana leech, missile ProgSound, and ten classic
quest music cues now have event paths. Andariel death and Diablo arrival now shake the camera and play the quake loop; Diablo also taunts when its arrival missile has 50 frames remaining. The music cues fire on the quest
completion event and play as one-shots.

The remaining 104 rows have these causes:

| Rows | Why they are still silent |
|---|---|
| 70 class quest phrases | 14 per classic class (with their Group Size rows): act 2's begin_tainted, complete_tightspot, find_radament, find_summoner, find_tomb_decoy and find_tomb_true, unit sound events 0x31, 0x35 and 0x39..0x3c (the class row's +0x24 + event - 0x21, FUN_004cb9c0). The find table (0x72a2c4) has no row for them and the server xref audit found no quest sending those events, so stock 1.14d never plays them; assigning them to nearby quest milestones would invent behavior. |
| 5 `event_desert_night_1..5` | The ambient event (`FUN_004e42e0`) plays the SoundEnviron row's Day / Night Event (+0xc / +0x10) as it is: `ecx` is that id at the play (0x4e4579, `FUN_004b9a00`), no offset by the time of day. Desert (13) and Valley of Kings (14) name event 100 for both (1.14d's patched table too), whose Group Size 5 is rows 100..104; no row names 105. No code passes 0x69..0x6d as the id (the one `push 0x6a` before a play, 0x4cc52c, is an argument; the id there is 0x2ea). So stock 1.14d never plays them. |
| 8 `rogue_confirm_*` | Unit sound event 0xf on a Rogue (class 0x10f, FUN_004cb9c0). The server sends it only from C→S 0x46's handler (FUN_0054c4b0 → FUN_0054c430: the player's merc sent to a unit), and the stock client never builds 0x46, so stock 1.14d never plays them. |
| 13 NPC speech rows | Alkor, Asheara, Cain's act 4 greeting, Guard, Hratli, Iron Wolf, Ormus, Tyrael and Warriv rows. None is in the speech table (0x72b0e0), the only way a dialogue string plays a voice, and no client code plays their numbers (where game.exe has them, they're string ids or line numbers: 0xe8d in FUN_004a1950 is a string), so as traced stock 1.14d never plays them. |
| 1 `monster_diablo_taunt_2` | The arrival plays `monster_diablo_taunt_1` as an immediate (`mov ecx, 0x121e` at 0x4d6576 before `FUN_004b9a00`), Group Size 0; the realm event 0x12 the expansion row `monster_diablo_taunt_ex`. 0x121f appears nowhere in game.exe's code and no excel table (MonSounds, MonStats2, Skills, Missiles, Overlay, States, Objects, Levels) names the row, so stock 1.14d never plays it. |
| 6 monster / skeleton rows | `monster_cast_lightning` (421), `monster_meteor_impact` (437), `skeleton_cast_cold` / `_lightning` / `_poison` (1799..1801) and `monster_izual_taunt_2` (4644). No table column names them (Skills stsound names their siblings `monster_cast_cold` / `_fire`, MonSounds Weapon1 / 2 `skeleton_cast_fire` for every skeleton mage, all four rows being `firemage.wav`) and game.exe has no `mov ecx, <id>` / `push <id>` before a play for them (the 0x1a5 / 0x1b5 / 0x706 / 0x708 immediates are FUN_00477170's monster classes, screen-coordinate compares in FUN_0049a*/0049b*, assert line numbers for FUN_00408090, and a (string, number) record at 0x640d6e). The swing, FUN_004cb6a0, plays Weapon1 / 2 (+0x10 / +0x28) as they are, with no element offset; the taunt, FUN_004cbde0 event 0x10, plays +0x74 Taunt alone (`monster_izual_taunt_1`, Group Size 0). So as traced stock 1.14d never plays them. |
| 1 `scene_tavern_interior` | Sounds.txt row 66, whose file is `ambient\scene\cathedral.wav`, the same file as `scene_cathedral` (row 53). No SoundEnviron row names it (Day / Night Ambience) and no other table does; of the four 0x42 immediates loaded as a call's argument (0x431445, 0x43dca2, 0x494558 and `mov al` at 0x42b159) none reaches a sound play (`FUN_0042f430` loads a front-end image, `FUN_005052b0` and `FUN_004f6480` aren't sound calls). So stock 1.14d never plays it. |

All 104 are traced as never played by stock 1.14d: the 70 class quest
phrases, the 8 rogue confirms, the 13 NPC rows, the 6 monster / skeleton
rows, the 5 desert-night events, the tavern scene and Diablo's second taunt
(the code audit: `tools/emu/disasm.py --all`, each id as `mov ecx` / `mov
edx` / `push` within ten instructions before a start, `FUN_004b9a00`, or a
placed start, `FUN_004b99a0`). So d2d plays every row the original does.

These are trigger or feature gaps, not missing audio files. The two shrine
sounds are covered by shrine activation cues; the audit counts code cues even
when a same-named overlay/state field also appears in the tables.
`rules::sound_ids` (kSwing, impact, hit_class), `Fighter::hit_class` →
`Blow::hit_class` (+ `Swing::hit_class`, a missile's row) → `Monster::hit_class`
in `Fight::land`; `Fight::monster_sounds` plays the impact on GH / KB / DT,
`Fight::set_pmode` the swing, the skill's start sounds and the player's cry
and impact (`Hero::struck_class`, from `Foe::hit_class`: the last landed
blow's, a melee monster's MonStats2 HitClass or a missile's HitClass),
`Fight::do_sounds` the do. Missiles: a `Missile::sound` id each, its
TravelSound cued with it as owner, stopped by the client when it's gone from
the View (`Audio::stop_owners`). States: `StateClock` in `dress()`. Footsteps:
`World::footstep_frame`, `Fight::monster_sounds`. Objects: the client's
`ClientSession::object_sounds`. Greetings: `World::greet_sound`. Sound rolls use
`Fight::sound_rng`, apart from the game's. In a joined game the host sends no
MonSounds (game.exe's client makes them from the unit's mode), so
`ClientSession::net_overlay` runs each host monster through `Fight::monster_sounds`
too: its mode from the host's unit command, its Init (not a corpse's: one
already dead as it comes waits), Neutral and footsteps. A monster the host
removes is dropped, so one that comes back plays its Init again.
A host monster's hit class is the last S->C 0x0c's (+7, the handler at
`0x45cc70` keeps it at unit +0xb0), so its impact plays on GH / KB / DT as
game.exe's client plays it (`NetGame::Unit::hit_class`).
Left: the player's quest lines, state 0x92, the town's floor material (its DS1 tiles
aren't in `room_floors`: dirt). Cursor item sounds (identify, repair, break,
point-drop and convert) are cued at their successful actions; only the
convert-ready cue remains. The identify-ready one is d2d's own: game.exe plays
Sounds.txt 12 (cursor_identify_ready) only for unit event 5 (`FUN_004cb9c0`,
0x4cbd1b), and no sender of 5 was found (2026-12-26; identify done is 6, 0x562649).
Searched: every rel32 call or jump to `FUN_00553380` and to `FUN_004cb9c0` in the
image, with EDX traced back at each, through the wrappers `FUN_005455f0`,
`FUN_00595420` and `FUN_0055c9a0`; every dword equal to either address (none, so no
table or loaded pointer); the events the client's own tables hold (0x711ddc, the
level phrases at 0x72a2c4). Not ruled out: an S->C 0x2c another host builds with 5,
and the plays of `FUN_004b9a00` whose row isn't a constant. A right-click on the scroll or the tome
plays the item's own usesound instead (`FUN_00487740`, the belt's `FUN_00498a90`:
`FUN_004c1e20` then `FUN_004b9a00`; misc.txt isc `item_scroll`, ibk `item_book`),
and S->C 0x3f's handler (`FUN_004c4620`) plays nothing.

Player attack modes follow the Skills.txt `anim` token: S3 (the Barbarian's
Left Hand Swing and the Druid's Rabies / Hunger) and S4 are attack modes too,
so their attack timing and sound dispatcher run as for A1 / KK / S1.

### Screen shake and quest control missiles

`rules/shake.hpp` implements FUN_00476a80 / FUN_00476d40: a ramp, hold
and fade in milliseconds; a zero hold leaves the current shake alone.
Each rendered frame draws two random offsets in [-strength, strength),
using a client seed apart from gameplay. `ClientSession::draw_view` applies their
inverse isometric projection to the camera, including the player's sprite.
FUN_004769d0 starts an unplaced `andariel_quake_loop`, sets its instance
volume toward min(strength × 255 / 20, 255) by six units per rendered frame,
and stops the channel at zero. The divisor is **20**, correcting the prior
note's 10. The dedicated channel follows world pause, duck and cleanup.

Andariel's client death effect (FUN_0046ba50) makes `andycontrol0`, client
function 29 (FUN_004d5310). At frame 90 it starts strength 8, ramp 2000,
hold 3000, fade 2000 (stock CltParam2=7 seconds; CltParam1=25 controls fire
frequency). Diablo's all-seals flag 12 (FUN_005b5230 → FUN_00545760;
S→C 0x89) calls FUN_0046b290 only in the Chaos Sanctuary: `diablo appears`,
client function 37 (FUN_004d6540). FUN_0064a380 reads remaining frames: at 50 remaining (elapsed 250,
10 seconds) it plays `monster_diablo_taunt_1` unplaced; at 150 remaining
(elapsed 150) it starts strength 25, hold 4000, no ramp or fade.
Andariel uses FUN_0064a3b0, which reads total minus remaining instead.
Duriel's death hook (0x4ad368 → FUN_0046bb90) makes `durieldeathcontrol`,
client function 36 (FUN_004d7400; Range 400). At 325 remaining (elapsed 75,
0x4d741e) it starts strength 20, hold 6000, no ramp or fade. d2d starts it
from the kill (`rules::QuestQuake::duriel`).
The native view carries these effects once to the client; a stock joined
host's 0x89 and Andariel's or Duriel's dying mode also start them. Local co-op shares one
screen sequence. Crossing levels clears pending effects, offsets and loop.
Skipped render ticks process crossed control frames once.

`tools/emu/shake.py` captures the original envelope/mixer and, with
`--controls`, the three missile callbacks. `test_shake` consumes those fixtures.
The executable SHA-256 is pinned by the oracle. This is instruction-level
execution under Unicorn with stubbed clock, random offsets, unit lookup and
audio backend; it does not establish live visual or by-ear parity.

Andariel's columns, floor fires and roof (`andycontrol0`, with
andycolumnfirebase's ProgSound at age `0x13b`) are `client/shows.cpp`'s
`andariel_burns` (`test_client_shows`, `test_andariel_control`).

Not done: the other control missiles' fire/debris visuals, horadricstaff (31),
royalstrikechaosice (58), skill
client function 145 and the Diablo Walks the Earth realm event's shake.

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_004df630`, `FUN_004df800`, `FUN_004df870`, `FUN_004df880`, `FUN_004df890`, `FUN_004df900`, `FUN_004df9b0`, `FUN_004df9d0`, `FUN_004df9e6`, `FUN_004dfa40`, `FUN_004dfa60`, `FUN_004e0050`, `FUN_004e00c0` | the 16 sample slots 0x7c8a78 and their getters | its mixer owns its channels (apps/d2d/audio/audio.hpp: OpenAL sources; play_sfx picks a free one, keep-by-priority as sound_ids.hpp:93) |
| `FUN_004e4240` | six volume ticks at once | its mixer steps its fades by time |
