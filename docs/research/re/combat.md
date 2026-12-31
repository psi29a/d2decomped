# Combat — damage, poison, regeneration (1.14d game.exe)

Our port: `components/rules/monsters/monsters.hpp` (`Fighter`, `make_fighter`,
`player_blow`, `monster_blow`, `attack_ticks`, `open_wounds_per_sec`),
applied in `apps/d2d/session.hpp` (`land`, `strike`, `monster_dots`,
`apply_regen`) and `components/game/ai.hpp` (`monster_update`, `missiles_update`).
Tests: `tests/monsters/test_monsters.cpp`.

## Applying damage — FUN_0057c6c0 (SUnitDmg.cpp)

The server applies one damage record (an int array) to a unit. Fields seen
in this function, by int index:

| index | use here | call |
|---|---|---|
| 5, 6 | burning damage per tick, length | FUN_0057add0 |
| 10, 11 | poison damage per tick, length | FUN_0057ac50 |
| 0xc | cold length | FUN_0057af80 |
| 0xd | freeze length | FUN_0057b230 |
| 0x11 | stun length | FUN_0057aae0 |
| 0x12 | (life-related, FUN_0057a980) | |
| 0x13 | total damage (8.8 fixed) | subtracted from stat 6 (life) |

Life (stat 6) and this total are both in 256ths, and the unit is dead when its
life is under 0x100 after the hit (LAB_0057c865: set to 0). The elements get
there through FUN_0057c1e0: each record field of the table at 0x732980
(lightning +0x1c with resist stat 0x29, pierce 0x14e, absorb 0x90 / 0x91) goes
through FUN_0057bf80: the resistance (FUN_0057be00: the attacker's pierce
taken off, -100 at the least; a plain monster gets no difficulty penalty and no
75 % cap, LAB_0057c242), 100 % or more is nothing, else MulDiv
(FUN_00483360) of the fine value, then absorb (FUN_0057bf10). d2d keeps whole
points in `Monster::hit_points` plus `life_frac` (256ths already taken off it);
a blow's physical (melee and missile: `player_blow`, `missile_blow`) and a
missile's element rolls (FUN_005a89a0, its record's sum: missiles.md "The
roll") carry their fraction (`Blow::frac`, `rules::resisted_fine`); a melee
blow's gear elements, poison, burning, thorns, pets and mercs still deal whole
points (ponytail: not traced one by one); a heal (FUN_0057a980, `heal`) is
whole points capped at max life, and dead is life 0.
Oracle: `tools/emu/life_apply.py` against `test_game --life-apply`.

Gear absorb (FUN_0057bf10, the last step of FUN_0057bf80 on a fire, lightning, cold or
magic field, skipped when the record ignores resistances): the percent stat (142 fire,
144 lightning, 146 magic, 148 cold) is capped at 40 and takes `MulDiv(field, percent, 100)`;
then the flat stat (143, 145, 147, 149; points << 8) takes at most what is left. It runs after
the flat magic reduction and the resistance, also on a field those left under 0 (a negative
field is moved toward 0 by the percent and cleared by the flat). What it takes is added to the
record's absorbed total (+0x48; nothing else in 0x579000..0x57e000 writes it), signed.
FUN_0057c6c0 hands that total to FUN_0057a980 (0x57c844) BEFORE it takes the record total
(+0x4c) off the life (0x57c852): FUN_0057a980 does nothing for a total of 0 or less, a dead unit
or state 0x5c, else sets life = min(life + total, max life). So an absorb lowers the hit AND
heals what it took, capped at max life, one record at a time: a 100-point cold blow on a player
at 90 of 100 life with 20 percent cold absorb leaves 20 (heal to 100, then 80), and a blow that
would kill can be survived because the heal comes first. `rules::absorbed_fine`,
`rules::elemental_took`, `rules::absorb_heal`, `Fighter::absorb_pct` / `absorb_flat`,
`StruckBlow::Part::took`; used by `monster_blow`, `Fight::monster_auras` (Aura Enchanted pulses
through `FUN_0056b7e0` walk/LOS/town filter and `FUN_0056c8e0` → `FUN_0057c1e0` MDR-before-resist
plus gear absorb; oracle `tools/emu/monster_aura_pulse.py`, `test_monster_aura_pulse`), the armors'
recompute (`elemental_fine`) and `Fight::hurt_side`. Oracle: `tools/emu/gear_absorb.py` (the player's life after one to three blows,
FUN_0057c6c0 run for real) against `test_gear_absorb --life`. game.exe's functions test no unit
type (FUN_0057c6c0's own type-1 test is a MonStats flag of the class row, 0x57c76a, which the
hirelings' rows pass), so a mercenary whose stats carry absorb takes it the same:
`tools/emu/merc_absorb.py` runs FUN_0057c6c0 on a unit of type 1 of a hireling's MonStats class
(every table loaded) and its lives are the player's byte for byte (300 cases). That a hireling's
worn items put the stats on its stat list is inferred (as its gear resistances), not run.
`Fight::merc_fighter` reads the stats from the merc's worn gear and
`Fight::hurt_side` gives the merc the heal-back on its life (`test_merc_absorb --life`). Not modelled: the ignore-resistances record (flags 0x100 / 0x200 / 0x400 by
attacker kind, 0x57c309..0x57c371), state 0x5c (death_delay) on the heal, a magic field's magic
resistance (stat 37, decomp37 T3), absorb on the burn and blast paths (ai.hpp `burn`, objects.cpp)
and on a missile's own element roll.

Life after the hit below 0x100 (under 1 point) is set to 0: the unit is
dead, and result flag 2 is set. FUN_0057aa60 / FUN_0057aaa0 do the same
for mana (stat 8) and stamina (stat 10).

**Mana back: FUN_0057aa00** (cited, decompile only, no disassembly or oracle
run). The leech's mana half; called only from `FUN_0057c420`. One stack
argument, `points`; the unit is a register the decompile hides
(`unaff_EDI`, as in `FUN_0057a980`). `points < 1`: returns 0 and writes
nothing. Else `max` = `FUN_00625d60` (stat 9, maxmana), `cur` = stat 8
(`FUN_00625480`), `new` = `min(cur + points, max)`, written with
`FUN_00627260(unit, 8, new, 0)` (always, even when unchanged). Returns
`max - cur` when `new == max`, else `points`. Two readings follow from
that: a hit that fills mana exactly returns `max - cur` (= `points`), and a
unit already above max has mana pulled down to `max` and gets a negative
return; `FUN_0057c420` drops the return value, so neither is seen. Unlike
the life twin `FUN_0057a980`, there is no dead-unit test and no state test
(life has `FUN_005541b0` and state 0x5c). d2d: no function of its own; the
mana leech of a player's hit is `std::min(kMaxMana, mana + (blow.mana <<
8))` in `components/game/fight/strike.cpp:489`, the same cap (agrees);
d2d does not apply the dead-unit gate to mana because nothing there needs it.
Re-check: `python3 tools/ghidra/fn.py 0057aa00 0057c420`.

**A monster's drains and stun.** A MonStats El of type life, mana, stam or stun
(ElemTypes 6..9) has no damage field: `FUN_005a4f50` puts it in stats 0x3c / 0x3d,
0x3e / 0x3f, 0x40 / 0x41 (min / max) or 0x42 (the length) for its mode's swing.
`FUN_0057b7d0` rolls the first three into the record's +0x38 / +0x3c / +0x40
(`FUN_0057a8e0`: `min << 8` up to, not including, `max << 8`; a missile's
record, `FUN_005a89a0`, takes the min stat as it is) and adds the length to +0x44
while it is 0. Rows 9..11 of the table at 0x732980 give them no resistance and no
reduction, only the pair's percent; `FUN_0057c1e0` sums the life drain into a
monster striker's total (+0x4c), so it comes off the life with the physical.
`FUN_0057c6c0` then runs `FUN_0057c420`, takes the mana (`FUN_0057aa60`) and
stamina (`FUN_0057aaa0`) off, under one point left none, and stuns the target
(`FUN_0057aae0`). With a life or mana drain, `FUN_0057c420` heals a monster
striker by the life drain up to the physical (+8, cut to the target's life),
the mana drain up to the target's mana and the stamina drain up to its stamina,
capped at its max life (`FUN_006272b0`); a player target gives it whole (MonStats
Drain scales a monster target's). Mana Burn's stats are the same 0x3e / 0x3f,
stored `x << 8`, so a swing's El mana drain adds to them and the record rolls
the sum once, on the attacker's seed after its physical. A record runs whole
before the next (`FUN_0057d4f0`): its Energy Shield charge, its strike events
(Iron Maiden, Thorns), the heal, then its mana drain, so the next record's
shield and heal see what that one left. A merc or pet struck heals its striker
the same way, capped at its life.
d2d: `rules::kElManaDrain` and its kin, `monster_blow`, `rules::drain_hit`,
`Fight::drain_heal`, `Fight::unit_drain_heal`, `StruckBlow::mana_found`. Oracles:
`tools/emu/monster_drain.py` (FUN_0057c6c0 on made-up records,
`tests/test_monster_drain.cpp`), `tools/emu/mana_burn.py` (`test_mana_burn`).
A merc's mana (`Hero::merc_mana`) drains as a player's (`unit_drain_heal`); a pet keeps none.

**Life back: FUN_0057a980** (cited, decompile only). The twin of
`FUN_0057aa00`, called by `FUN_0057c6c0` with record int 0x12 and by
`FUN_0057c420`. One stack argument `points` (the raw units of stat 6,
which `FUN_0057c6c0` treats as 256ths: dead under 0x100), the unit in
EDI/ECX registers the decompile hides. It returns 0 and writes nothing when:
`points < 1`; or the unit is dead (`FUN_005541b0`: a null unit, a player in
mode 0 or 0x11, a monster in mode 0 or 0xc, a unit of any other type, or
unit +0xc6 bit 0); or the unit has **state 0x5c** (`FUN_00639df0(unit,
0x5c)`). Else `new = min(stat 6 + points, max)` with max =
`FUN_00625d10` (stat 7), written by `FUN_00627260(unit, 6, new, 0)`; the
return is `max - cur` when capped, else `points`. State 0x5c is set by
`FUN_005a6920` (the life regen / drain tick, stat 0x4a) when it takes life
to 0 in a unit that has state 0x36, by `FUN_0057cee0` when a hit's kill flag (record +4 & 2)
lands on a unit under 0x36 (the call at its end), and cleared by `FUN_005544b0` (state 0x36 off).
The merc's own leech heals through it (strike.cpp `land`), and d2d's merc never has
0x36 (`Monster::uninterruptable`: a whirl, a leap, a nest), so the merc is never under
0x5c there. `FUN_0057aa00`, the mana half, does the same on stat 8 up to `FUN_00625d60`
(no dying or 0x5c test). A merc's stat 8: FUN_00572840 writes no stat 9, so its gear's maxmana
(and mana per level) is its max (`Fight::merc_max_mana`); its own mana leech fills it
(`Fight::merc_mana_back`), Redemption (FUN_005d0d70) and a monster's drain move it, and nothing else
does (a non-player's cast costs nothing, FUN_0056bfe0; mana after kill is a player killer's,
FUN_005c0130 0x5c0145; a healer fills a merc's life alone, FUN_00578ca0). What reads it: a friendly
aura's passivestats on its caster (FUN_005cf010, mana over the cost: a merc's Fanaticism) and the
enemy auras' (FUN_005cf3a0 / FUN_005d0920, mana at least the cost, which is 0).
It is not preventheal: that is state 0x34 (`FUN_0057d810`), which the
regen `FUN_005a6920` and the teleport mod's heal `FUN_005b11f0` test
themselves and this function does not. d2d: `ai.cpp` `heal` caps at max
life and refuses a dead monster (agrees), keeps `no_heal_until` (state
0x34) as a caller's gate (agrees with where game.exe tests it), and has no
state 0x5c. Its header calls `points` "whole points"; game.exe's `points`
from a hit's record are stat 6 units (256ths), so the comment is true for
d2d's own callers only. Re-check: `python3 tools/ghidra/fn.py 0057a980
005541b0 005a6920 005544b0`.

## The game behind a unit — FUN_00554010

(cited, decompile only.) `__fastcall`, ECX the unit: a null unit fails the
usual fatal check (`FUN_00408090(0xa29)` message, `FUN_00408a60`, then
`FUN_00681e09(-1)`, no return); otherwise it returns the dword at unit
+0x80. The callers cited here (not a full caller list) use the result as the game struct: the
difficulty byte at +0x6d (`FUN_00611d30`, `FUN_00637910`'s second argument,
`FUN_0057c420`'s Drain scaling) and the expansion word at +0x70
(`FUN_00558200`). `tools/emu/end_percent.py:93` replaces it with a hook that returns
the game struct, so that oracle assumes this reading and does not check it
(the decompile above is the evidence). So a **server** unit's +0x80 is
the game pointer. Client units use +0x80 differently (a sound time: the
Neutral timer and the Gibbet's call frame, unit-sounds.md "Monsters" and
"Objects"), so `structs.tsv`'s `unit 0x80 neutral_time` row (and 0x7c / 0x84)
describes the client layout, not this one; the table has no server/client
column yet, and its `components/game/ai.hpp:186` citation no longer shows
those names.
Re-check: `python3 tools/ghidra/fn.py 00554010 0057c420 00558200`.

## Poison and burning — FUN_0057ac50 / FUN_0057add0

Poison is **state 2** (`poison`) and burning **state 0x73**, each holding a
stat list with stat 0x4a (74, `hpregen`) set to **minus the per-tick
damage**, lasting `length` ticks (plus the current frame), ending through
FUN_0056e900. The unit's regen event (event 3) is scheduled for the next
frame.

One of each at a time: when the state is already there, the new one
replaces it (value and length) only if it is at least as strong
(`new == old || new > old`); a weaker one is ignored.

Healing potions are also `hpregen` (misc.txt stat1), in their own state, so
potion and poison add up in the same regen tick.

## Drinking a potion

C→S 0x20 (inventory, FUN_0055e170) and 0x26 (belt, FUN_00562390) both go
through FUN_005bf240, which runs the item's pSpell (Items +0x94) from the
table at 0x741790 (8 bytes an entry, the second the server's): pSpell 3,
FUN_005be3f0, healing / mana; pSpell 5, FUN_005beac0, rejuvenation.
FUN_00562390's shift flag gives a belt potion to the hireling
(FUN_00574ec0(7, 0)), types hpot 0x4c, apot 0x50, wpot 0x51 only.

FUN_005be3f0, for each of the item's stats (Items +0x9e, calc +0xa4):
- `amount = calc`; `hpregen` (0x4a) `<< 8` through FUN_0062a5d0, the
  class's life bonus (amazon, paladin, assassin ×1.5 as `v + (v >> 1)`;
  barbarian ×2; others ×1; a non-player ×2); `manarecovery` (0x1a)
  `<< 8` through FUN_0062a620 (amazon, paladin, assassin ×1.5; sorceress,
  necromancer, druid ×2; others ×1). No HealthPotionPercent in 1.14d.
- if vitality (life) / energy (mana) > 0: `r = rand(stat) >> 1`, and
  `rand(100) < r` doubles it (the unit seed, +0x20).
- `<< ISC ValShift` (0 for both); a player's life: a Blood Golem takes Param6 % (25) of it, to its own full
  (FUN_005c6870; `Fight::golem_share`).
- into the state (Items +0x98) for `len` (calc +0xb0) frames, joining
  what's left of it: `left = end − now`, per frame
  `(old × left + amount) / (left + len)`, lasting `left + len`; it ends
  through FUN_0056e900.

FUN_005beac0: each stat a percent of the max (ISC +0x32's stat) by MulDiv
(FUN_00483360), 100 the max itself, capped; no class bonus, no roll.
d2d: rules::potion_amount / potion_rate, Fight::potion.

## Picking up

C→S 0x16 → FUN_00548b00 (an item: within 5, a clear path); action 0 is
FUN_00563560's auto-place, else to the cursor (FUN_0055cf50).
FUN_00563560:
1. FUN_0055cc90 may it be taken; not: message 0x13 (impossible).
2. gold: FUN_0055c850.
3. stacking, FUN_00560020: a scroll (0x16) into an inventory tome of its
   Books kind with room (FUN_0063c3b0, FUN_0055ffa0 / FUN_0055ef20); a tome
   (0x12) into one (FUN_0055d370): past its maxstack the picked one keeps
   the rest on the ground; a stackable AutoStack type into matching stacks
   (FUN_0055d0d0: for a quiver, FUN_0062e740, equipped body stacks first via
   FUN_0063c2f0 — grid 0, slots 1..12 — then inventory stacks via FUN_0063c200;
   other AutoStack types inventory only; the match FUN_0062c850: class,
   quality, qsub, stackable, ethereal, plain quality, stats 0x15–0x18, 0x9f,
   0xa0, and 0 sockets; max FUN_006295b0: maxstack + stat 254, ≤ 511; full
   absorb carries lower durability stat 0x48; oracle:
   `tools/emu/pickup_autostack.py`), the rest placed on.
4. FUN_0055d710 (mode 0): into a free body location. Only an identified
   item the player can use (FUN_0062eaf0), of a type with BodyLoc1/2 and
   Body (FUN_0062fdf0), not broken (0x100) or flagged 0x4000
   (FUN_0062a4e0), not ItemTypes row 0x26 (tpot); ammunition (its type's
   Quiver, FUN_00628480) only when a hand (4 / 5) holds a weapon whose
   Shoots it is. BodyLoc1 == BodyLoc2: that slot if empty. Else BodyLoc1
   if both are empty; one taken: the free one when the pair goes together
   (FUN_0055d560 flags both, FUN_0055d670: two rings, bow / crossbow and
   its ammunition, a one-hander and a shield, two weapons for a Barbarian
   or two claws for an Assassin). d2d: `rules::auto_equip_slot` (pairs by
   `hands_ok`).
5. the belt: FUN_0062bad0 (own type Beltable), FUN_00628ba0 (passes any
   item with a record: its FUN_0063c560 test, a bottom match not isc /
   tsc, returns 0 or 1 and is compared with -1), FUN_0063c790 →
   FUN_0063c600: 1×1; columns 0–3 whose bottom item matches (FUN_00628a40:
   the same code, or both in hp1–5 / mp1–5 / rvs, rvl, 0x744660–0x744698)
   take their lowest free box below the belt's boxes; else, autobelt, the
   first free bottom box; FUN_0063afd0 places it.
6. the inventory: FUN_005600a0 → FUN_0063b950; no room: message 0x17.

Messages voice on the client (FUN_004cb9c0): the class's table off
0x72a008 (amazon 0x727eac), 0x13 → +8, 0x14 → +0x18, 0x15 → +0xc,
0x16 → +0x10, 0x17 → +0x14 (cantcarry, amazon sound 0xb76), 0x18 → +0x1c;
the same sound within 0x4b of FUN_0044db00's clock (DAT_007a0498, +1 each
client game frame in FUN_0044c790: 75 frames, 3 s) is skipped.
Message 0x15 is the client's own: FUN_004610c0 asks FUN_004d9fc0 →
FUN_00647960 whether the skill can go; reason 1 (short of mana:
FUN_00647540's cost `(mana + lvlmana × (lvl − 1)) << manashift` against
stat 8, or FUN_006440f0's startmana × 256, Skills +0x184) voices table 0x711ddc[reason]
(0, 0x15, 0x13, 0x13, 0x13): `<class>_needmana_1` (amazon 0xb8d). A skill
with AttackNoMana (Skills +7 & 0x10) on status 1, 2 or 4 (not only mana:
LAB_00461101) swings Attack instead, silently (skills.md "Can the skill
go now"; `tools/emu/skill_status.py client`). The
server (FUN_0056f640) just drops a skill it can't pay for. d2d:
`Fight::need_mana`.
d2d: rules::pick_up (`test_pickup_autostack`), Loot::take. ponytail: the
voice's repeat guard; the doubling rolls d2d's rng; no shift-click to the
hireling.

## Regeneration — who can die to poison

- **Players**: FUN_00580810 (event 3 callback, re-armed every frame) calls
  FUN_00580610: `life += hpregen`, capped at max life; then
  **`if (life < 0x100) life = 0x100`**. Negative regen (poison, burning) can
  never take a player below 1 life. Then mana (FUN_005806f0) and stamina
  (FUN_00580500; char-panel.md, the HUD).
- **Mana a frame** (FUN_005806f0, 256ths): unless state 0x55 (nomanaregen),
  `max(maxmana / (CharStats ManaRegen (+0x3a) × 25), 1)` (7500 frames when
  ManaRegen is 0; it's 120 for every class), times `(100 + stat 27) / 100`
  through FUN_00483360 (truncating); plus stat 26 flat; capped at what's
  missing. Integer per frame: 20 max mana regains 1/256 a frame, 0.1 a
  second, not 20 / 120. A full globe removes state 0x6a (manapot). d2d:
  `rules::mana_per_frame`, `Fight::apply_regen`.
- **Monsters**: FUN_005a6920: `life += hpregen` (less a state's own
  contribution when FUN_0063a750 says so), capped at max, clamped at **0**.
  At 0 the monster dies; the kill goes to the owner of its state 2 (poison)
  or 0x3e, and the kill runs through FUN_0057ccb0 / FUN_005c0c30.

So poison kills monsters and credits the poisoner, but never kills a player.
d2d matches both, and the one-poison-at-a-time rule.

The target kind does not gate `FUN_0057ac50`: the same state-2 stat list is
created on a monster struck by another monster. Its stat 0x4a is the negated
per-tick damage and its end is the current frame plus the record's poison
length. An existing poison is replaced, including its end, when the new
per-tick damage is equal or greater; a weaker one is left alone. d2d applies
that record from a monster foe in `Fight::take_blows`. It does not yet retain
the state-list owner needed to credit a later poison kill.

## To hit — FUN_0057ec10 → FUN_0057d9b0

- Reach first (0x57ec7e..0x57eca6): FUN_00622c40(attacker, target, extra)
  must hold, else no hit and no roll: the unit distance FUN_00641530 within
  the attacker's range + extra + 1 (always at 0 or less) and no wall of
  collision mask 0x804 on the line (FUN_00622aa0), the line's ends stepped
  in by the units' sizes. extra is 1 for a player and 3 for a monster when
  the caller's third argument is 0, as from every caller but one; a
  non-zero one takes itself and the range off (0x57ec94..0x57ec9e):
  FUN_0056e6f0 passes 1 for Blade Shield's area hits (FUN_005d7c40). A swing starts on a monster
  under the same test with extra 1 only while the monster moves (FUN_00622dc0):
  the client's walk ends there (FUN_00480c80, 0x480d0f) and the server asks
  again (FUN_00549ba0, 0x549cc8). Attack's do (FUN_0056f070) tests no other
  distance: it hits the target FUN_00553540 returns. d2d:
  `Fight::melee_reach_to` (engage and the default `hit`), checked by
  `tools/emu/player_reach.py`.
- Defense: FUN_006223f0 + stat 33 (vs melee) or 32 (vs missiles).
- Player attack rating (FUN_00622560): stat 19 + (dex − 7) × 5 + CharStats
  ToHitFactor; then × (100 + mastery to-hit + stat 119 + the skill's
  bonus) / 100 (plus vs-monster-type bonuses, stat 0xb3).
- Monster attack rating: stat 19 + dex × 5 + the skill's bonus, × (100 +
  stat 119) / 100.
- `c = AR × 100 / (AR + DEF)`; `c = c × 2 × alvl / (alvl + dlvl)`, clamped
  5..95; hit when the attacker's seed % 100 < c. A swing at a player in
  mode 3 (RN) skips the roll and lands (FUN_0057ec10); a missile still rolls.
- A missile's hit (FUN_005adf10) rolls FUN_0057d9b0 only when its row has
  ToHit (+0x18b), with the owner's stat 0x13; ToHit 0 skips the roll, and
  either way FUN_005ad730 then runs the defender's rolls (FUN_0057dfb0:
  block, avoid). A Corpse Explosion's record goes straight to
  FUN_0057c6c0 (FUN_005c4d10): no rolls at all. d2d: `MonStats::no_hit_roll`,
  `monster_blow`'s `sure`.
- A passed roll by a player (unit type 0) with stat 117 (Prevent Monster
  Heal) puts state 0x34 (preventheal) on a monster, not the ubers (hcIdx
  0x2c0..0x2c5): FUN_0057d810, a FUN_0056e970 block of 120 000 frames,
  before the block roll, so a blocked hit still carries it. Read by the
  teleport mod's heal (FUN_005b11f0) and regen (FUN_005a6920). d2d:
  `Blow::prevent_heal`, `Monster::no_heal_until`.
- Then the defender's rolls (FUN_0057dfb0 → FUN_0057dd60), each cancelling
  the hit: **block** (the defender's seed % 100 < chance, the chance a third
  while the player runs: FUN_00622d00's moving, modes 2 / 3 / 6, and not
  mode 2, so walking keeps it whole), then Weapon Block (claws), **dodge** (stat 338,
  melee, standing), **avoid** (339, missiles), **evade** (340, walking or
  running).
- Block chance (FUN_00622720): players need a shield; `(stat 20 +
  CharStats BlockFactor) × (dex − 15) / (clvl × 2)`, clvl at least 1;
  monsters stat 20 (MonStats ToBlock of the difficulty) through one of two gates, at most 75 (V run, `tools/emu/monster_block.py`):
  MonStats NoShldBlock (the record's bit 26, mask at 0x6ce270; Mephisto, Diablo, the Baal crab, the Doom Knight, Andariel with a
  ToBlock of 0 ...), or a shield on its look: FUN_006225f0 takes the code FUN_00664860 returns for layer 7 (the MonStats2 SHv entry
  that monster data +0xb picks; an Act 2 table stands in for a BaseId 0 row, with the same shields) and FUN_00633640's item record
  must have type word 2 (ItemTypes `shie`; a torch, `nil`, `lit`, `med`, `hvy` do not). MonStats2 mBL is the animation, not the
  chance. d2d: `Monster::block_chance`.
- **A monster's missile with no physical record is not blockable.** The missile's hit
  (`FUN_005ad730`) calls `FUN_0057dfb0(defender, 1, record +8 != 0)`; with 0 the block roll
  (and its draw on the defender's seed) is skipped, the dodge / avoid / evade rolls still come
  (`FUN_0057dd60`, which also holds the claws' weapon block). The record's physical (+8) comes
  from `FUN_005a89a0` / `FUN_005a8910`: min and max (stats 0x15 / 0x16, 256ths) both over 0,
  else 0. d2d: `MonStats::unblockable`, set by `monster_shot_stats` for the MissA / MissS1 /
  MissC shots (`!(phys.low > 0 && phys.high > 0)`), by `missile_blow` from the row's own
  physical (`!(min > 0 && max > 0)`: the Fallen Shaman's fire and Radament's bolt have none) and,
  for a row that names a Skill, by `skill_missile_blow` from that skill's physical after it
  replaces the row's (`FUN_0064b860`, missiles.md "Whose skill a record takes"): a Death Mauler's maul has none in the row and 10 to 20 in
  DeathMaul, so it stays blockable. Read by `monster_blow` for a missile. Checked by
  `tools/emu/missile_block.py` against `test_monster_missile --missile-block` and
  `--missile-block-skill`. Limits: the compared shooters are `mm_diff.py`'s Act 1 / 2 rows
  (36 rows, 51 monsters, and since 2026-11-24 the Wills o' the Wisp's MissC rows: a cast carries the
  owner's damage, its S1 stats 21 / 22 as FUN_005a4f50 sets them for SC, and its enchants, as any
  shot; 3000 cases, 107 of them casts, 0 differ) and the skill launches of `mm_launch.py` (with the Death Mauler's
  maul); Act 3 to 5 shooters go through the same `monster_shot_stats` (read, not run). The
  area path (`FUN_005ad730` from `0x57e203`, a loop that copies a caller's record) uses the
  same `record + 8` rule; d2d's monster area missiles were not checked.

## Damage — FUN_0057b7d0, FUN_0057b420

- Physical (FUN_0057b420): `min` / `max` = stats 21 / 22 (23 / 24 when
  `FUN_0063d340` says two-handed, 2; 1 / 2 barehanded) + stat 111, in 256ths.
  `FUN_0063d340` on the two hand slots: both full, 1 when `FUN_0062a1e0`
  holds for either (a player Barbarian and the item's Items +0x13d,
  1or2handed), else 2 when either is 2handed (`FUN_006289c0`, Items +0x11c),
  else -1; one, 2 when it's 2handed or `FUN_0062a1e0` holds. So a 1or2handed sword is two-handed
  (2handmindam / 2handmaxdam) for anyone but a Barbarian holding something
  beside it (`rules::hands_wield`, `tools/emu/weapon_wield.py`). The weapon's own
  enhanced damage is already in them (ItemStatCost op 13 applies stats
  17 / 18 to the item's own damage). One percentage `p` = the skill's
  enhanced damage + stat 25 (`damagepercent`) + str × StrBonus / 100 +
  dex × DexBonus / 100 + mastery damage (`madm`), at least −90. Then
  `min' = min + min × (stat 18 + p) / 100`, `max' = max + max × (stat 17 + p)
  / 100`, a roll between them, times SrcDam / 128. Stats 18 / 17 there are
  the unit's own, off the weapon: armor's and jewelry's (Fortitude's 300 % in
  armor), and they join after the -90 floor. Smite builds its blow the same
  way on the shield (EDX 0, its min / max given). d2d: `rules::melee_physical`;
  `tools/emu/melee_build.py` runs the function (4000 cases, 0 differ,
  2026-12-28), its fixture `tests/melee_build_cases.inc`.
- Before that build, `FUN_0057b7d0` adds to the skill's enhanced damage
  (record +0xc) for a player, or a unit of alignment 2 (`FUN_006259b0`),
  striking a monster: the attacker's stat 121 against a demon
  (`FUN_0063e940`) when it is over 0 (0x57b857..0x57b86f), then
  `FUN_0057b660`'s against the undead: 50 with a Blunt weapon (type 0x39)
  plus stat 122, when that sum is over 0. d2d: `rules::melee_record_pct`;
  `tools/emu/melee_record.py` runs `FUN_0057b7d0` up to its call of
  `FUN_0057b420` (0x57b8a4) for a player (4000 cases, 0 differ,
  2026-11-25), its fixture `tests/melee_record_cases.inc`.
- A monster's blow (`FUN_0057b420` on its mode damage, stats 21 / 22): the
  roll is `(min << 8) + rand((max - min) << 8)` on the attacker's seed, one
  draw, the top not rolled; min is taken at least 1 and max at least min + 1
  (`0..0` rolls 1..2 and draws once, `5..4` rolls 5..6). `FUN_0057c1e0` then
  raises the absorb event on the unreduced physical, reduces the record
  (the flat, stat 34, first, then the percent, stat 36) and the life stat
  takes the total +0x4c in 256ths when it is above 0 (`0057c852`). V:
  `tools/emu/monster_damage.py` runs both on the 8 Act 1 classes (sets `roll`,
  `reduce`, `absorb`, `both`, `negpct`) and d2d's `rules::monster_blow`,
  `reduce_fine` and `absorb_blows` match it in life, pool and seed after. A
  record built without the roll (Corpse Explosion `FUN_005c4d10`, Diablo's
  cold touch `FUN_005cce80`) enters `FUN_0057c1e0` as `min << 8` and draws
  nothing (V: set `exact`; U: which callers build one, read at 005c4dc1 and
  005ccf3f). Energy Shield (`FUN_005ca6c0`) is an absorb event too (0xb): it
  takes calc1 % of each unresisted field, record by record, and the
  resistance works on what is left (`rules::energy_shield_blows`,
  `test_energy_shield`; V run: the game-side order against the real d2d
  build). `FUN_0057bf80` takes the flat / magic damage reduction off a field
  BEFORE the resistance and stores a result under 0, which the record total
  sums (V run, no shield: 100 fire at 50 % with mdr 10 deals 45);
  `rules::monster_blow` and the shield path both do that now (the fields in
  256ths, one field a type, the total clamped once; `test_combat`).
  Cyclone Armor works on the unresisted 256ths fields the same way (skills.md
  row 25, `test_cyclone_armor`). Not covered (U): elements, a missile's
  `FUN_005a89a0` roll.
- **The flat's frame rate.** `FUN_0057c1e0` takes the defender's stat 34
  (normal_damage_reduction) and 35 (magic_damage_reduction) `<< 8`, and
  when the record's +0x54 is above 0 scales each by it / 1024
  (`FUN_00483360(flat << 8, +0x54, 0x400)`, 0x57c26a / 0x57c291) before
  `FUN_0057bf80` takes them off. +0x54 is a missile's: its maker
  (`FUN_0059fa30`) puts Missiles.txt DamageRate (record +0x19c) in the
  missile's stat 327 damage_framerate, and its hit on a unit
  (`FUN_005ad730`) copies that stat into the record (`param_4[0x15]`)
  before `FUN_0057c6c0`. DamageRate is set only on the burners (fire
  walls, Inferno and the other per-frame flames: 41, 82, 205), so their
  per-frame damage loses DR / MDR x rate / 1024, not the whole flat; any
  other hit's +0x54 is 0 and takes the flat whole. d2d:
  `rules::frame_rate_flat` on a monster burner's hit (srv_do 5, the MDR
  first, then the resistance); V: `tools/emu/frame_rate_flat.py`, 2000
  records frozen in `tests/frame_rate_flat_cases.inc` (`test_frame_rate_flat`).
- **The pair percent** (`FUN_0057c060`, EAX the hit context
  `FUN_0057c1e0` builds at ebp-0x34 (0x57c1f6 .. 0x57c20c, 0x57c2a7): +0
  the game, +4 its difficulty's DifficultyLevels.txt row
  (`FUN_00611d30(game +0x6d)`: row x 0x58 + `DAT_0096c8ac`), +8
  attacker, +0xc defender; 100 when either is missing or they are one).
  On a player: 17 (0x11) from a player, a hireling (`FUN_0063ee90`: classes
  0x10f, 0x152, 0x167, 0x230, 0x231) or a player's pet (unit +0xc4 bit 31,
  `FUN_00451f30`), else 100. On anything else: 25 (0x19) hireling on
  hireling; a hireling on a MonStats boss (`FUN_0063e9f0(0, ..)`, +0xc &
  0x40) takes that row's +0x38, HireableBossDamagePercent (+0x34
  ChampionDamageBonus and +0x3c MonsterCEDamagePercent sit either side;
  100 without a row); a primeevil (`FUN_0063edc0`, +0xc & 0x80: Andariel, Duriel,
  Mephisto, Diablo and his clone, Baal and his clone, the ubers) on a
  player's pet: 200 for a hireling, 400 for any other; else 100.
  `FUN_0057c1e0` (0x57c214 on) scales each damage field of the record
  (table 0x732980's 12 rows, those with +0x20 set) above 0 by it
  (`FUN_00483360`, × pct / 100) before the absorb events and the
  reduction. +0x20 is set on rows 0-4 (physical +0x08, fire +0x10,
  lightning +0x1c, cold +0x24, magic +0x20), 8 (poison damage +0x28) and
  9-11 (+0x38, +0x3c, +0x40); not on 5-7 (cold length +0x30, freeze
  length +0x34, poison length +0x2c), read from game.exe's bytes.
  A player on a player is 17 with no call (`0x57c089` straight to
  `0x57c0b6`). d2d: `rules::player_target` (a player as a player's blow
  strikes it: its defense with stat 33 / 32, block a third running, Weapon
  Block, dodge / avoid / evade, stat 34 off the physical and stat 35 off
  fire, lightning, cold and magic before the percents, the elements kept in
  256ths, a field under 0 summed; Crushing Blow's divisor 10, `FUN_005bffc0`
  0x5c003c) and `rules::player_blow`. V: `tools/emu/pvp_reduce.py`, 4000
  records, 0 differ (2026-12-02; `test_pvp --reduce`). Vengeance's share and
  the gear's element are one field: `FUN_0057b420` writes the share in the
  record's fire / lightning / cold, and `FUN_0057b7d0` passes that field to
  `FUN_0057a8e0` (0x57b940..0x57b9b5), which adds the gear's roll to it, so
  the pair and MDR come off the sum once (`player_blow`, `test_pvp`). The
  crush is not in the record's total (above): the total is clamped at 0
  first, the crush's life after it. A player's record keeps its physical
  before the reduction (`Blow::phys_raw_fine`, `Taken::raw`), which Bone
  Armor and Energy Shield take from first (event 0xb, 0x57c2fc), and its
  total before the clamp (`Blow::sum`, `Taken::sum`), so an absorb that
  empties a physical left under 0 gives that part back to the total. The
  crush goes apart (`Taken::crush_fine`, off the life before the records),
  out of the get-hit's size. A missile's own row on a player is in the same
  record: `FUN_0057c1e0` takes the flat reduction off its physical and the
  MDR off its element as off the weapon's (`missile_blow`, `test_pvp`). Its
  element joins the owner's share of the same element in one field
  (FUN_0064b860's record, `rules::missile_record`), so the MDR comes off the
  sum once (`Blow::elem_raw_fine` / `elem_fine`).
  d2d: the prime-evil pairs in `rules::monster_blow`; the hireling on a
  boss as `Target::pair_pct` (`Fight::merc_target`: the merc's swings
  and missiles), DifficultyLevels HireableBossDamagePercent 50 / 35 / 25.
- Deadly strike (stat 141), critical strike (stat 337) and mastery crit
  (`macr`) are **separate** rolls against rand(100); any one doubles the
  physical damage.
- Item elemental damage: fire 48/49, lightning 50/51, cold 54/55, magic
  52/53, each with its mastery (329 / 330 / 331 / 357), × SrcDam / 128.
  Poison (57/58 over 59, with poison mastery 332) is split by stat 326.
  Cold length += stat 56, stun += stat 66.
- Leech: life stat 60, mana 62, stamina 64 (a monster's scaled by SrcDam).
- Conversion (record byte +0x65, the % at +0x68, last in `FUN_0057b7d0`):
  `FUN_00483360(physical, %, 100)` leaves the physical and goes to fire
  [4] (1), lightning [7] (2), magic [8] (3), cold [9] (4, cold length [0xc]
  at least 50), poison [10] (5: an eighth of it a tick, length [0xb] at
  least 50), 10 a random one of 1..10; 11 fire with burn length [6] ≥ 50,
  12 cold with freeze length [0xd] ≥ 50. d2d: `player_blow`.

The absorb events run newest first: FUN_005c0ad0 (0x5c0ad0, SUnitEvent.cpp)
puts each new event node at the head of the unit's list (+0x90), and a buff's
cast first drops its state's old nodes (FUN_005c0b50(1, state): do 18
FUN_005c9480, do 23 FUN_005c9c10) before FUN_0056e740 registers them again. So
on each record the state cast last takes first: Energy Shield cast after Bone /
Cyclone Armor takes its percent before the armor's pool sees the field; the
armor cast after the shield goes first (as d2d always did).

FUN_005c0b50 (`SUNITEVENT_RemoveEventsByQueueAndOwner`, game, unit,
queueNo, ownerKey) is driven directly over random event lists: a node
whose queue and owner both match is unlinked and freed through
`FreeServerMemory` when it isn't mid-execution (flag bit 0), or left
linked with "free pending" (bit 1) set when it is; a non-matching node
is untouched. 3000 cases plus `--mutation-check` (3 ways: keeping an
executing match linked and unmarked, ignoring the owner key, freeing a
non-matching node) pass against game.exe 1.14d. Oracle
`tools/emu/unit_event_remove.py`.

The same `+0x90` list is a general queued-event list, not only absorb
events (its nodes carry a queue number, an owner key and a skill, read by
the two functions below), and two more server functions (SUnitEvent.cpp)
round it out:

- **UNITEVENT_FreeAllEvents, FUN_005c0a90** (game, unit): walks the list
  freeing every node (`FreeServerMemory`, `.\UNIT\SUnitEvent.cpp` line
  0x3d) and clears the head. Its only caller is `FreeServerUnit`
  (LAB_00555733), so it's the list's teardown when a unit is removed from
  the game.
- **UNITEVENT_FindByCallbackParams, FUN_005c0be0** (game, unit, queueNo,
  ownerKey, eSkill): the first node whose (queueNo, ownerKey, skill) match,
  or none. Callers `STATSLISTEX_FunctionCallback` and
  `SKILLNEC_ApplySummonBuffs` use it (queueNo 2, the summon's GUID as
  ownerKey, the passive/aura stat as skill) to skip re-registering an aura
  event (`D2SetAuraEvent`) a summon already has.

d2d has no literal node list for this queue — its equivalents
(`energy_shield_blows`, `monprop_hit`) compute each effect directly rather
than scheduling and later freeing/searching nodes — so there is nothing to
port for either function; documented for the record only.

## A set's bonus list — FUN_00663b40 → FUN_00660120 (ITEMS)

game.exe keeps one stat list per set worn on its owner, in one of six
states (`0x6ee424`), found by its stat 0x47 (the Sets.txt row,
`FUN_00625d00`). `FUN_00663cc0(owner, item, off, …)` (an item of quality 5
in the owner's inventory) runs `FUN_00663b40` (ECX owner, EDX item, `off`):

- **On** (`off` 0): the set's list is cleared (`FUN_00627340`), or made in
  the first free state (`FUN_006251f0`, `FUN_00626e10`, `FUN_006252d0`); its
  0x47 is set (`FUN_00627030`) and `FUN_00660120` refills it with **that
  item** (EDX = `[EBP-0x10]` at `0x663c98`).
- **Off** (`off` 1): the list is unlinked and freed (`FUN_006277e0`,
  `FUN_00626cd0`); nothing rebuilds it.

`FUN_00660120` (ECX owner, EDX item, the state): n = `0x6eda40[mask]`
(`FUN_0062a370`'s worn-member mask, a bit count); the partial rows 0 ..
min(n, pieces − 1) × 2 − 3 whose property (+0 of each 16-byte row, the
Sets record's +0x10) is set, then with n ≥ pieces the full rows (+0x90)
in order, **stopping at the first unused one** (`0x660206`; stock Sets.txt
has no gap). Each row goes through `FUN_0065fe10(4, owner, …)` with the
item in ESI (`0x66012e`), which hands it to the Properties funcs as their
item (`FUN_0065fd70`: ECX the kind, EDX the owner, then the item and the
mod). So dmg-min / dmg-max (`FUN_0065ecf0` / `FUN_0065ee80`, drops.md)
land by that piece's hands: all three (0x15 / 0x17 / 0x9f, or 0x16 / 0x18
/ 0xa0) for a piece that isn't a weapon (`FUN_00629bb0(item, 0x2d)`), the
weapon's own for one. With no item those funcs put nothing.

`FUN_0055c2c0` (stats on) calls `FUN_00663cc0(.., 0, 0)` for a set item;
its callers (xrefs) are ItemMode.cpp's moves: a body item on (`FUN_005606b0`, the load's
too, `FUN_00560f00`, `FUN_00561220`, `FUN_00563d20`), the weapon switch
(`FUN_005616a0`), a stack refill (`FUN_00562a30`), the corpse
(`FUN_00562f30`), the requirements pass (`FUN_0055dbc0`); a mend calls it
itself (`FUN_0055f900`). The off side: `FUN_0055c730` (.., 1, 0), a break
`FUN_0055f850` and `FUN_0057f410` (.., 1, 1). The take-off moves
(`FUN_00560cd0`, `FUN_00560420`, `FUN_0055fcc0`, ...) then run the
requirements pass `FUN_0055dbc0`, whose last loop (0x55de23..0x55de99)
walks body slots 1..10 and, for each quality 5 item neither broken (0x100)
nor flagged 0x4000, calls `FUN_0055c730(.., 1, 1)` then `FUN_0055c2c0`
(0x55de7c, 0x55de88): every worn set's list is built again, last with its
highest-slot piece the loop takes (a broken or 0x4000 piece is skipped, so
a lower one can supply the list). A break (`FUN_0055f850`) runs the pass first and
`FUN_00663cc0(owner, item, 1, 1)` last (0x55f8e3), so the broken piece's set
is left with no list until a piece's stats go on again (the next move's
pass). So after any move the list holds the highest-slot worn piece that is
neither broken nor flagged 0x4000.

Sets.txt's codes use Properties funcs 1, 3, 5, 6, 7, 8, 11, 15, 16, 17,
21, 22 and 24 only, none of the ones that write the item (2 / 4's
defence, 13, 14, 19, 20, 23); what the piece changes is dmg-max (Hsarus'
Defense FCode1, three armour pieces: all three hands), dmg-min (Death's
Disguise FCode2: all three, or one-hand when Death's Touch, a war sword,
went on last) and dmg% (Aldur's Watchtower FCode6, func 7 `FUN_0065f010`,
which reads a weapon piece's damage bytes too), and a classic (version 0)
piece takes the classic table (`FUN_0062a670`, drops.md).

d2d: `rules::stats_on` stamps an item where its stats go on
(`wield_enters`, `equip_from_bag`), `rules::set_list_piece` takes the worn
member with the highest stamp (the later in the save on a tie: a load puts
them on in its order), `rules::set_list_rows` the rows, and `set_props`
hands the piece to `apply_mod`. `settle_requirements` ends with the last
loop (`rules::restamp_worn_sets`), and each break site in
`fight/missiles.cpp` calls `rules::free_set_list` after its pass
(`Item::set_list_freed`, cleared by the next `stats_on`). The corpse's
`FUN_0057f410` frees with no pass after it, but `FUN_0057f700` runs it on
every worn piece (each hand index), so no piece is left worn: d2d's corpse
takes all the items, the same.
`tools/emu/set_settle.py` runs `FUN_0055dbc0` (3000 cases, every requirement
met; `tests/set_settle_cases.inc`; all matched, 2026-11-27) and records
`FUN_0055f850`'s calls.
Oracle: `tools/emu/set_list.py` runs `FUN_00663b40` and `FUN_00660120`
over runs of pieces going on and off (the owner's lists a Python model,
`FUN_0065fe10` logged): 0 of 19,383 lines differ from
`tests/test_set_list.cpp` (gen 2000 1, 2026-11-25).
Re-check: `python3 tools/ghidra/fn.py 00663cc0 00663b40 00660120 0065fe10
0065fd70 0065ecf0`.

### A set item's own lists — FUN_00663a20 (ITEMS)

A set item's aprop lists (SetItems add func 1 or 2: states `0x6ee424`,
0xa5..0xa9, made off with flags 0x2040, drops.md) are switched on and off
by `FUN_00663a20` (ECX item, EDX mask; fastcall, plain `RET`).
`FUN_00663cc0` calls it at `0x663d1b` when `param_4` is set or `param_3` is
0 (stats on; a break; not a plain take-off), before `FUN_00663b40`. Its EDX
is `FUN_0062a370(owner, item, 1)` when the item is in its owner's inventory
(`FUN_0063e070`) in a body grid (`FUN_0063e020` 3), else 0: bit
SetItems +0x2e of each body item of the same set (+0x2c), quality 5, flags
0x4000 / 0x100 off, the item itself included.

1. Not an item (type 4), not quality 5 (`FUN_00627e70`), no SetItems record
   (`FUN_0062a490`) or add func (+0x87) 0: returns 0, nothing changes.
2. Add func 1: own = `FUN_0062b3a0` (SetItems +0x2e). For j 0..5, j ≠ own:
   list `0x6ee424[j]`, or `[j - 1]` when j > own (signed, `0x663aef`), off
   when mask bit j is clear. So list i follows member i below its own index,
   member i + 1 from it on. An own index of -1 would read `0x6ee420`
   (0xd2f, no list has that state: a no-op).
3. Add func 2: n = `0x6ee440[mask] - 1` (0 for a mask ≥ 0x40, unsigned
   `0x663a7c`); lists 0 .. n − 1 on, lists n .. 4 off (`< 0x6ee438`). n = −1
   (mask 0) starts at `0x6ee420` too.
4. Any other add func: returns 1, nothing changes. FUN_00663cc0 ignores
   the result.

`0x6ee424`: 0xa5, 0xa6, 0xa7, 0xa8, 0xa9, 0xaa (the sixth only reachable by
add func 1 with an own index past 5), then 0. `0x6ee440`: 64 dwords, the
bit count of the index (0, 1, 1, 2, … 6).

`FUN_006279a0(item, state, off)` (stdcall 3): with a state and the item's
stat list (+0x5c, an extended one, flag 0x80000000), the sub-list of that
state (`FUN_00625650`: the +0x3c chain, then +0x40, next at +0x2c, state at
+0x14); off and not 0x2000, or on and 0x2000: unlinked (`FUN_006269f0`),
flag 0x2000 flipped, relinked (`FUN_00626e10(item, list, 1)`); returns 1
when it flipped one.

`FUN_0055dbc0`'s last loop takes off and puts back on (`FUN_0055c730(.., 1,
1)`, `FUN_0055c2c0`) every body item of quality 5 with 0x100 / 0x4000 off,
so every worn piece's lists are redone from the mask whenever it runs (its
callers in `game-calls.tsv` are ItemMode's moves; not every move checked).
d2d: `game::set_bonus_props` (character.cpp) computes them from what's worn:
add func 1, list i while member i (below its own index) or i + 1 is worn;
add func 2, list i with i + 2 members worn. Oracle: `tools/emu/set_item_lists.py`
runs FUN_00663a20, FUN_006279a0 and FUN_00625650 for real over add func
0..3, own index −1..6 and masks 0..0x7f plus four large ones: 0 of the 1,536
cases d2d's data can hold (own 0..5, mask < 0x40) differ
(`tests/game/test_set_item_lists.cpp`, 2026-11-26). The 512 others that
differ are add func 2 with a mask ≥ 0x40 (game.exe: all off); d2d's loader
gives at most 6 members (0..5), so its mask stays below 0x40.
A piece taken off keeps its lists as last set: FUN_00663cc0 (.., 1, 0)
skips FUN_00663a20. The client's copy does the same: its equip handlers
(`FUN_004c3380`, `FUN_004c3760`, `FUN_004c23e0`, `FUN_004c4740`,
`FUN_004c4c70`) call FUN_00663cc0 (1, 1) on the piece each puts on, and
on nothing else, never the one coming off. FUN_00663cc0 tests no flag of
the piece's own (only FUN_0062a370's mask leaves flagged members out), so
a piece going on gets its lists however the pass then flags it; the pass's
last loop skips a piece flagged 0x100 / 0x4000, which keeps its lists worn
or not (`set_lists_going_on`, `Item::lists_worn`). FUN_004c3380 also clears
0x4000 on a piece it takes to the cursor (Item.cpp line 0x69c); `FUN_004c0d20`'s (0, 0) and
`FUN_004c2270`'s (S->C 0x7d, item flag 0x100) re-run it on the item
they update. d2d: `Item::set_on` (not saved; made off, flags 0x2040),
written for each worn piece by `game::refresh_set_lists` after a move
(FUN_0055dbc0's last loop) and read for a piece not worn
(`test_set_item_lists`).
Re-check: `python3 tools/ghidra/fn.py 00663a20 00663cc0 006279a0 00625650
0062a370 0055dbc0`.

## Corrections applied (phase 0)

1. Hit chance rounds as game.exe does: percent first, then × 2 × alvl /
   (alvl + dlvl); negative defense adds to the attack rating.
2. Critical strike (337) and deadly strike (141) are separate rolls, either
   doubling; the mastery crit joins them with skills.
3. Enhanced damage counts only from the weapon and what's socketed in it
   (op 13); stat 25 joins the strength/dexterity bonus, stat 111 adds to
   both ends; barehanded gets no stat bonus.
4. Defense vs melee / missiles (33 / 32) apply to swings / spikes.
5. Dodge (standing, swings), avoid (missiles) and evade (moving) roll after
   block; they're 0 until passive skills give them.
Not needed: monster AR's `dex × 5` (MonStats monsters have no dexterity).

## Hit recovery: the get-hit test (FUN_0057cb00)

`FUN_0057cee0` (a unit takes damage) calls `FUN_0057cb00(unit, record, hit
class)` on result flag 4 (the hit landed) unless the unit has state 21
(stunned: a sure get-hit), for a player at 0x57d37a (mode 4 through
`FUN_005809d0`) and a monster at 0x57d0c8 (mode 3 through `FUN_005a7e60`).
A monster's record (not in mode 0 or 0xc, no state 0x36) takes the first of
flags 2, 8, 0x10, 4, 0x4000 it has: only 4 reaches the test. A record with
0x4000 and no 4 (Static Field's 0x4001, written at 0x5c97d2 in
`FUN_005c96a0`; Thorns' 0x4021 from `FUN_005bf670`) only refreshes the unit
(`FUN_0064c040`, +0xc4 |= 0x8000) and raises event 4 (`FUN_005a43a0`):
no get-hit, stunned or not. d2d: `record_gets_hit`, `hurt`'s
`rolls_get_hit` (Thorns and Iron Maiden's records in the monster's swing, and
Iron Maiden's on a player's blow in `Fight::hurt_side`),
`tests/game/test_soft_hit_no_get_hit.cpp`, oracle `tools/emu/soft_hit.py`.
Static Field's own blow (`Fight::spot`) does not pass it yet.

It returns 1 (too small) for a frozen unit (state 1, `FUN_00639df0`), a
record whose poison [10] equals its total [0x13], or a total under 0x100;
else the divisor d comes from the hit class through the jump table at
0x57cbf8 (8 for classes 2, 6, 10, 11; 32 for 4, 8; 64 for 5; 16 for 1, 3,
7, 9, 12 and everything else): under max life / d (`FUN_00625d10`) too
small; under 2 max / d a roll of 2 on the unit's seed (`FUN_00472210`, unit
+0x20) of 0 is too small; then under 4 max / d a roll of 4 of 0 is; else a
get-hit, which a monster also needs MonStats2's GH mode for (`FUN_0046c140`
bit 3, at 0x57cbda: after the rolls, so a monster without it still rolls
its seed). The hit class is the record's +0x60 after `FUN_0057ce30` (run at
0x57cf54 when the record's +0x64 byte is 0 and the class has no 0xf0 bits):
13 for none, OR-ed with the first of cold 0x30 / fire 0x20 / lightning 0x40
/ poison 0x50 whose record field (0x24 / 0x10 / 0x1c / 0x28) is over 0,
else 0x10 for record flag 0x2000 (0x57b929: a mastery crit, critical
strike or deadly strike roll landed in `FUN_0057b7d0`). Magic (+0x20) is not
in that table. Any of those
puts the class past 12: a blow with an element divides by 16 whatever the
weapon. d2d: `rules::get_hit` (`Blow::elemental`, `hurt`'s class, the player's
and the merc's struck frame). Its oracle, `tools/emu/hit_rule.py`, runs
game.exe's `FUN_0057cee0` on each record (`FUN_0057ce30`, `FUN_0057cb00` and
the seed's `FUN_00472210` inside it) against `test_combat --get-hit`, the
decision and the unit's seed after each frame: no difference on 100,000
cases each for seeds 1 and 7. A Crushing Blow's life is not in the record's total: `FUN_0057c6c0`
reads the total (+0x4c, summed by `FUN_0057c1e0` before the strike events,
`FUN_005bffc0` among them) at 0x57c852 and takes it off the life the crush
left, so the get-hit's size is the blow without the crush. d2d's `hurt` takes
the crush off the size (`Blow::crush_fine`, `blow_hurt`); its oracle,
`tools/emu/crush_hit.py`, runs `FUN_005bffc0`, `FUN_0057c1e0`, `FUN_0057c6c0`
and `FUN_0057cee0` on the same record against `test_crush_get_hit`. An armor's pool
works record by record too: `FUN_0057c1e0` raises state event 0xb
(`FUN_005c0c30`, 0x57c2fc) on each record before its resistances and its
total +0x4c, and Bone Armor (`FUN_005c6370`) takes from that record's
physical field, Cyclone Armor (`FUN_005c87a0`) from its fire, cold, then
lightning, the pool carrying to the next record; the get-hit then reads what
is left, an element emptied no longer marks. `FUN_0057ce30` reads the
fields in 256ths, so an element with under a point left still marks. d2d:
`rules::absorb_blows`. Its oracle, `tools/emu/hit_absorb.py`, runs
`FUN_0057c1e0` on each record of a frame with either armor's handler, then
`FUN_0057ce30`, against `test_combat --get-hit-absorb` (each record's total
and mark, the pool after the frame): no difference on 100,000 records each
for seeds 1 and 7. It has no reduction and no resistance on the defender
(`monster_damage.py` and `cyclone_armor.py` have those).

## Thorns' damage back (FUN_005d10c0, FUN_005bf670)

Thorns' percent (stat 0x83, `thorns_percent`: its aura's event `FUN_005d10c0`,
raised as a melee hit lands on its holder) is a record of its own: nothing at
a percent of 0 or less; a player striker or a hireling (`FUN_0063ee90`) takes
(pct + 4) / 8 (0x5d10e3..0x5d1101), nothing when that is 0; else +8 =
`FUN_00483360`(the hit's +8, pct, 100) (0x5d1122), flags 0x4021, +0x60 0x8d,
through `FUN_0057c6c0` on the striker, so its damage reduction applies
(`FUN_0057c1e0`; a player's or a hireling's at most 50, `FUN_0057be00`
0x57bed5). The hit's +8 is its physical after the struck unit's reduction: the
hit's elements don't count. d2d: `rules::thorns_back_fine`, the monster's
swing (`monster_update`) and a pet's hit on a player
(`Fight::pet_hits_player`), oracle `tools/emu/thorns_aura.py`,
`tests/test_thorns_aura.cpp`. The flat thorns (stat 78, `FUN_005bf670`: +8 =
thorns << 8) and the lightning ones (stat 128, `FUN_005bf720`: +0x1c) are
records of their own the same way, through the striker's physical or lightning
resistance (`tools/emu/death_blast_thorns.py` runs the first). A hireling's
thorns on a MonStats boss take the difficulty's HireableBossDamagePercent
first, as its other records do (`FUN_0057c060` 0x57c0db..0x57c101, applied
with `FUN_00483360` at 0x57c2d4). So does a merc's Iron Maiden reflection:
`FUN_005c5f50` hands `FUN_0057c6c0` the struck unit as the record's attacker
(0x5c60a7..0x5c60b1; `tools/emu/iron_maiden.py` checks it).

## Approximations still in the port (marked `ponytail:` in code)

- FBR acts as an animation-rate bonus on the plain frame count, not the
  block branch's (50 + FBR, 100 under state 0x65).
- Damage reduced %: capped at 50, applied before the flat reduction, which
  can reach 0.
- Leech: × MonStats Drain.
- Open Wounds (stat 135) is the item event function 15, `FUN_005bfe60` (entry 15 of the table at `0x7325b0`; Crushing Blow's
  `FUN_005bffc0` is entry 16): chance `rand % 100`, then `FUN_005bfda0(level, 9, 18, 27, 36, 45)` plus 40 (`rules::open_wounds_fine`),
  halved when the struck monster's data word `+0x16 & 12` (champion, unique, superunique; `Target::special`), handed to `FUN_0056e970`
  as stat 0x4a, state 0x3e, 200 frames (`kOpenWoundsFrames`), 256ths a frame. A player struck would take a quarter (an eighth from a
  missile): not modelled, no monster of d2d wounds a player. Oracle: `tools/emu/open_wounds.py`.
- Stat sums (`gear_props`, character.hpp) cover worn slots 1..10, what's
  socketed in them (gems.txt by weapon / shield / other), inventory charms,
  and a set piece's bonus lists that are on (list i with i + 2 pieces of
  its set worn). The Fighter, the char panel, +skills (`skill_level`), the
  equip check (`wearer`) and magic / gold find (stat 0x50 FUN_005585d0 /
  0x4f FUN_005589a0, drops.md) all read them. Sets.txt's bonuses join
  them (`set_props`, FUN_00663b40 → FUN_00660120): with n distinct pieces
  of a set worn (a popcount of its piece mask, 0x6eda40), the partial
  PCode2a, 2b .. na, nb, at most (pieces − 1)'s; with every piece worn the
  full FCode1..8 too (pieces: the Sets record's +0xc). An add func 1 list (keyed to another piece)
  counts pieces. The mods go by the piece whose stats went on last: "A
  set's bonus list" below.
- Monster life regeneration: FUN_00573cb0 sets stat 0x4a = its rolled
  life (256ths) x MonStats DamageRegen (+0x1a0) >> 12 (past 0x7fffffff /
  DamageRegen the life shifts first); FUN_005a6920 (event 3, every frame)
  adds stat 0x4a, the net of regen and poison, to life up to its max, a
  gain held back under state 0x34. d2d: `MonStats::regen`, `monster_dots`.
  A summon is made as a monster (`FUN_00555230` type 1 → `FUN_00574250` →
  `FUN_00573cb0`), so it regenerates too: its stat 0x4a from the life it was
  made with, before the summoning skill's bonus (`FUN_005c4470` sets no
  0x4a), its event 3 filed by a hurt for the next frame (`FUN_0057c6c0`
  0x57c8fd..0x57c92f) and ended once a frame passes its max life. d2d:
  `rules::monster_regen`, `rules::regen_frame`, `pet_regen` (fight/pets.cpp);
  tools/emu/pet_regen.py runs `FUN_00573cb0`'s formula and `FUN_005a6920`
  (0 of 20,011 differ, seeds 1 and 2, 2026-11-24).
  The event under its states (`rules::regen_event`, `pet_regen`): `FUN_0063a750`
  is a state of data tables +0x14c, the States.txt loader's (`FUN_00618100`)
  flag bit 0x20, its column `life` (the string 0x6e7b2c): poison 2,
  preventheal 0x34 and openwounds 0x3e have it. Under one, the unit's own stat
  0x4a (`FUN_006253b0`) comes off the total. A negative rate on a life of 0xff
  or less does nothing when the unit has no room (`FUN_00620bb0`) or a town's
  (`FUN_0061ab00` -> `FUN_006426a0`), the event still filed: a summon
  poisoned under a point in town lives. `tools/emu/pet_poison_town.py` runs
  `FUN_005a6920` whole on 3000 cases (`tests/pet_poison_town_cases.inc`).
- Not in yet: skills (skills.md), the weapon swap, champions/uniques.

## Hit recovery: the length (SUnit.cpp)

- **Rate** (`FUN_00623f50`'s get-hit branch, 0x62409f..0x624385, a player's
  mode 4 or a monster's mode 3): AnimData speed x (50 + `FUN_00621740(unit,
  row 1)`: stat 99 through 120 v / (120 + v) for v != 0, truncated toward zero)
  / 100, 0..0x7fff, at unit +0x4c. The tail's multiply and divide are unsigned
  (0x62435c..0x624368): once 50 + effective FHR is negative, the wrapped product
  normally clamps the rate to 0x7fff. Native cases cross that threshold at FHR
  -35 / -36 (rate 2 / 32767 at speed 256); FHR -200 gives 896. At exactly -120,
  `FUN_00621740`'s IDIV divides by zero, so d2d leaves the stat unchanged as a
  defined fallback (deviations.md #13). The branch reads no other stat: chill
  (stat 69) and an aura's attackrate / other_animrate don't slow a get-hit.
- **End** (`FUN_005539b0`, from the player's mode-4 handler `FUN_0057fe30`
  and the monster's `FUN_005a7c20`): with the start frame 0 (`FUN_00623b10`)
  and the end at frames x 256 (`FUN_005533d0`) it adds the rate a tick while
  the frame stays under the end, n such ticks, and queues event 1 at the game
  frame + max(n, 1) + 1 (`FUN_005417d0`; a rate of 0: the next frame).
  `FUN_00581020` (event 1) plays the player's NU through `FUN_0057f020`; a
  monster's mode table (0x6e2298) ends mode 3 with `FUN_005a8030` -> NU. So a
  Sorceress (8 frames at 256) holds 16 ticks at 0 FHR, 15 / 14 / 13 / 12 / 11
  / 10 / 9 / 8 / 7 / 6 at 5 / 9 / 14 / 20 / 30 / 42 / 60 / 86 / 142 / 280
  (the client's animation, stepped by `FUN_00463390`, shows one frame fewer).
- Ported: `rules::get_hit_rate` / `get_hit_ticks` (the player's `set_pmode`,
  a monster's and the merc's GH), checked by `tools/emu/hit_len.py` (the two
  pieces run natively; `tools/emu/README.md` for the setup) against
  `test_combat --get-hit-length`: `uv run python hit_len.py gen 100000 7 > cases.tsv`,
  `... game cases.tsv > game.tsv`, `<build>/tests/test_combat --get-hit-length < cases.tsv > after.tsv`,
  `... compare game.tsv after.tsv cases.tsv` (0 differ). `tools/emu/hit_len_harness.cpp`
  is the old d2d's lines, for the same `compare` (the before).
- **A player's block** (mode 9) takes the same end event with its own rate
  (`FUN_00623f50`'s block branch, 0x62403d..0x624084): AnimData speed x (50 +
  `FUN_00621740(unit, row 3)`: stat 102, FBR, through 120 v / (120 + v) + 50
  with the state 0x65, Holy Shield, `FUN_00639df0`) / 100, at least 1. So a
  Paladin's sword block (PABL1HS, 3 frames at 256) holds 6 ticks at 0 FBR and
  3 at 86 FBR (13 / 32 / 86 are the breakpoints), 3 and 2 ticks with Holy
  Shield. Ported: `rules::block_rate` / `block_ticks` (the player's
  `set_pmode`), checked by `tools/emu/block_len.py` (the block branch and
  `FUN_005539b0` run natively on every class x main-hand weapon x FBR 0..300 x
  Holy Shield off / on) against `test_hit_recovery --block-length`
  (`tools/emu/README.md` has the commands). Not ported: a monster's or the
  merc's block, nor the block throttle.
- **A big hit inside a get-hit or block starts no new get-hit** (`FUN_0057edd0(unit, new mode)`,
  called first by `FUN_005809d0`, the server's player mode switch, from the
  hit's flag 4 at 0x57d383; on 0 nothing is set and no end event moves).
  For new mode 4 and 9 the current-mode table (0x57eea8) refuses DT, GH, BL
  and DD unconditionally, KK unless an end event is queued, S1 for the
  Amazon, S3 for the Druid; it allows the other modes, **including the
  knockback (0x13, `cmp eax, 0x12; ja` at 0x57ee0b)**. d2d draws the
  knockback as GH with `knock` set, so `Fight::hurt_side` refuses only a
  real get-hit (GH without a `knock`) and a get-hit during a slide ends the
  slide. One hit is a knockback OR a get-hit (the flag chain at LAB_0057d364),
  so a hit that started a knock in the same call starts no get-hit. Checked
  by `tools/emu/mode_switch.py` (modes 0..19) against
  `test_hit_recovery --hit-modes`. A knocking hit inside a get-hit or block
  starts no knockback either: `FUN_00580a70`, the knockback's switch (flag 8),
  calls `FUN_0057edd0` too (0x580adc, new mode 0x13, above 0x11, so the same
  current-mode table), which refuses it from DT, GH, BL and DD, and the flag
  chain then returns, so the hit starts nothing (its damage is already taken:
  callers run `FUN_0057c6c0` before `FUN_0057cee0`). `Fight::hurt_side` skips
  the knock in a real get-hit (GH without `knock`); checked by
  `mode_switch.py compare-knock` against `test_hit_recovery --knock-modes`.
  Not modelled: `FUN_00580a70`'s second gate, `FUN_0057eec0` (0x580af6, the
  used skill), which decides a knock during a swing or cast, nor the
  `unit + 0x60` branch (a player holding a cursor item is refused mode 4 from
  modes 0..20: run; mode 0x13 the same way: read).
- **Next hit always misses** (bugs.md 146, issue #863). An attack that comes in a get-hit or block
  starts nothing: `FUN_0057edd0` refuses A1, SC and SQ from GH (4) and BL (9) whether a mode-end
  event is queued or not (run in the emulator, as `mode_switch.py` with new modes 7, 10 and 0x12),
  and `FUN_00580a70` returns with nothing sent (0x580ae3 -> 0x580b63). game.exe's client starts the
  swing on its own player before it sends the click (`FUN_00481030` -> `FUN_00480c10`, then
  `FUN_00480b40`) and gates the click on its own copy of the mode (`FUN_00464600`: 4 and 9 refuse),
  so a click between the server's get-hit or block and the client hearing of it is drawn as a swing
  that never happens. Nothing carries to the next attack: an attack start clears unit +0xc4 bit
  0x40 (`FUN_0057fe90`, `FUN_0057fef0`, the flag that holds a mode's do) and GH clears the used
  skill (`FUN_0057fe30`, `FUN_00620210(unit, 0)`). d2d drops a command in GH or BL
  (`World::apply`, `actor->pmode >= 0`) and its local client draws the World's mode, so it
  doesn't arise there. Not checked: d2d's net client against a game.exe host.
- **A hit interrupts a swing or cast only if its skill's `interrupt` is set** (`FUN_005809d0`
  asks `FUN_0057edd0`, then, as its fifth argument is 0, `FUN_0057eec0(unit, new mode, 1,
  used skill 0)`; the call at 0x57d383 is the get-hit). `FUN_0057eec0` refuses mode 4 and 9
  when the unit's used skill (`FUN_00620250`) has Skills.txt `interrupt` clear (the row's flags
  byte +7 against the mask at 0x6ce284, 0x57ef46) unless the unit is idle; with no used skill
  it allows. 22 of the 357 rows have it clear: Kick, Jab, Strafe, Fend, Smite,
  Zeal, Charge, Concentrate, Frenzy, Whirlwind, the Identify and Townportal scroll and book rows,
  Werewolf and Werebear, and the monster rows QueenDeath, Cry Help, BearSmite, Delerium Change,
  SerpentCharge and Trap Nova (Skills.txt names; V run, `interrupt_swing.py`). The used-skill pointer is cleared by idle,
  walk, run and the end of a swing, so it only holds during the swing or cast. d2d's
  `Fight::hit_interrupts` reads the row's `interrupt` for the swing and cast modes and
  `cancel_swing` drops the swing's repeats, sequence and movement. The gate tests state 0x36
  (uninterruptable: a Leap, Leap Attack or Whirlwind under way, `Fight::uninterruptable`) first
  (0x57eec7) and refuses new mode 4 (V run: the 357 rows in the 8 modes), so `hit_interrupts` returns false for it; the barrel
  kick (`World::operate`: KK with no skill id) is game.exe's Kick (`FUN_005868a0` ->
  `FUN_00580a70`, whose `interrupt` is blank) and refuses the hit too. Checked by
  `tools/emu/interrupt_swing.py` (357 rows x A1 A2 SC TH KK S1 S3 S4 x state none and 0x36,
  and the barrel kick) against `test_hit_recovery --interrupt`. Not modelled: the two other
  state branches of the gate, state 0xf (Concentrate) and state 0x2a (the Paladin's
  Concentration aura), which refuse a get-hit when `rand(100)` on the unit's seed is below
  stat 0xa4 (`skill_concentration`, 20 for Concentration; `0x57ef51..0x57ef8f`; the oracle
  counts those cells, `interrupt_swing.py game` states 2 to 4), whether the struck cue still
  plays for a hit that is refused (LAB_0057d383 sets no flag 0x8000 on this path; d2d's
  soft-hit branch plays it), the swing's queued weapon cue (not dropped by `cancel_swing`),
  a knockback on a cast whose `interrupt` is blank (new mode 0x13, same gate; `tick.cpp`'s
  knock line), the `unit + 0x60` cursor-item branch. d2d reads scrolls and tomes at once,
  with no cast mode, so the gate's answer for them (refused) has no d2d counterpart.
- **Drawn frame** (the client): `FUN_004b1280` on the monster mode table's
  get-hit row (0x7252e0 + 3 x 12, [0, 1, 2]; `FUN_004af400`) tests "over"
  (`FUN_006217c0`: +0x44 + rate >= +0x48) and, not over, steps (`FUN_00623e00`:
  +0x44 += rate); the draw shows +0x44 >> 8 (`FUN_00621810`, 0x4715ca). The
  animation plays once at the get-hit rate and stands on its last stepped
  frame; it never loops (a Zombie: 0 0 0 0 1 1 1 2 2 2 2 3 3 3 4 4 4 over its
  17 ticks). A player's `FUN_00463390` (row 4 of 0x711e00, [0, 1, 2]) steps
  the same way and, re-testing after the step, ends the mode a tick before
  the server's event. Ported for monsters and the merc: `rules::get_hit_frame`
  (`Unit::get_hit_rate` in the renderer; the player's own in `session/draw.cpp`, a knockback slide aside), checked by the oracle `tools/emu/hit_render.py`
  (game.exe's step and draw run natively on hit_len.py's cases and its rate and ticks) against
  `test_combat --get-hit-frames`: no difference on the 55,089 monster cases of `hit_len.py gen 100000 7`. A joined
  game's merc has no FHR on the wire.

## A player's attack swing: the start frame and the strike tick (FUN_00623b10, FUN_005539b0)

V (`tools/emu/swing_start.py`, game.exe's functions run natively, 11,270 cells of `test_swing_start --swing-start`).

- `FUN_005539b0` files a mode's events from `start = FUN_00623b10(unit) << 8`: it walks the animation at the unit's rate (+0x4c) and
  files the action event (an AnimData flag byte, 1, 2 or 4) on the tick its frame is reached and the end event (type 1) when the
  position reaches frames x 256. In closed form, from the tick the mode starts: strike `max(1, ceil(256 (flag - start) / rate))`, end
  `max(1, ceil(256 (frames - start) / rate))` (`rules::frame_tick`, `attack_ticks`, `attack_action_tick`). The strike is that tick
  itself; it is not the flag frame scaled by the rounded swing length.
- `FUN_00623b10` is 0 for a monster and for a player mode other than A1 and A2 (S3 and S4 only for a Barbarian or Assassin (`FUN_006235a0`, a class test),
  whose table entries are 0 anyway). For A1 and A2 it takes the weapon in hand (`FUN_00623990`: slot 4, else slot 5, a weapon that is not broken and whose requirements are met,
  `FUN_0063c9b0` -> `FUN_0062a4e0`), its class key (`FUN_00629fe0`: weapons.txt `wclass`
  through the 8-entry map at 0x7446a0: bow 1, 1hs 2, 1ht 3, stf 4, 2hs 5, 2ht 6, xbw 7, ht1 12; nothing in hand 0; a key the map lacks also 0) and reads the
  dword at `0x6e8e60 + 4 (row x 7 + player class)`. Only an Amazon and a Sorceress are not 0: 1 barehanded, 2 with a 1hs, 1ht, stf, 2hs
  or 2ht weapon, 0 with a bow, crossbow or claws (`rules::attack_start_frame`, `kAttackStart`; `swing_start.py table` prints it).
- d2d played the whole animation (no start frame) and scaled the action frame by the rounded swing length: an Amazon or Sorceress
  swing was 1 to 3 ticks too long (815 of 840 cells with a start frame), its strike 1 to 4 ticks late; the other classes' swing length
  was right but its strike one tick late in 1,068 of 8,120 cells (1,176 of the 10,430 cells without a start frame).
- d2d applies the start frame to a plain swing and to a skill whose `anim` is A1 (Power Strike, Charged Strike, Lightning Strike, Fend,
  the bow skills; `Fight::set_pmode`), as game.exe does. A skill whose `anim` is TH (a throw: d2d plays the A1 record) gets the strike rule
  only, start 0, as the game's TH mode has; its record is still d2d's A1. Jab and Impale (`anim` SQ, `start_sequence`) keep their length.
- Two weapons average their speeds: in the attack branch, before the SQ term, a two-handed class (`FUN_006235a0`: a Barbarian
  or Assassin player, MonStats 0x1a1 / 0x1a2) with a usable (`FUN_0062a4e0`) type-0x2d weapon in each of slots 4 and 5 adds
  `(slot 4's stat 68 + slot 5's) / 2 - slot 4's` (`0x624251..0x62428e`; `cdq; sub; sar`: toward 0), each item's stat 68 minus its
  speed. d2d: `rules::dual_wield_rate`, onto the player's `sias` (`test_two_hands_blow`) and a Shadow's `made_attack_rate`
  (`test_shadow_gear`).
- A player's attack sequence (anim SQ, mode 0x12) runs 30 points slower than a plain swing: FUN_00623f50's attack branch takes 30 off the
  percent `effective IAS + stat 68` (`0x624290..0x62429b`: unit type 0, mode 0x12, `sub esi, 0x1e`) before the clamp to 15..175, for a skill
  whose UseAttackRate is set (FUN_00621580: record +6 against the mask at `0x6ce274`) and whose seqtrans is not SC (FUN_006216e0 sends SC to the
  cast branch, which has no such term). `seq_rate.py table` runs the function on each sequence record: Jab, Impale, Double Swing,
  Double Throw, Frenzy and the four Assassin finishers take the 30 points; Lightning and Chain Lightning are casts; Charge, Leap Attack,
  Whirlwind, Inferno and Arctic Blast (no UseAttackRate) take another stat's rate. For Leap and Leap Attack it is the last
  branch's: AnimData speed x stat 69 (other_animrate) held to 15..175, neither stat 93 nor 68 read (V: `tools/emu/leap_rate.py`,
  `rules::other_rate_speed`). A joined client rates another player's so, from the 100 its unit starts with (`FUN_00460bf0`) and its
  states' stat lists (0xa8 / 0xaa). U: `Fight::start_sequence` still gives its own player's Leap the weapon's attack speed.
  The other three are not checked here. `rules::sequence_sias` is the term;
  `Fight::start_sequence` adds it to the skill speed. U: Double Throw reaches d2d through `cast_missile` (mode SC), not `start_sequence`, so the term is not applied to it in play yet. A Jab at 0 IAS with bare hands lasts 19 ticks, not 13; Frenzy 25, not 17. The AnimData
  record a mode 0x12 sequence is counted at is the class's `GH` for the weapon class: FUN_00620f00 -> FUN_0066a9b0 -> FUN_0064f5b0, whose
  override table (0x745900) gives player modes 0x12 and 0x13 the mode token `gh` (compcode.md). d2d: `Fight::start_sequence`'s record;
  `seq_rate.py compare` agrees on all 7600 cells with it (the claws' GH speed, not A1's 208).
- The end event's floor in game.exe is 2 ticks (`frame + max(n, 1) + 1`), not 1: the two differ only when one tick covers the whole rest of the
  animation (rate >= 256 (frames - start)), which no player record reaches; d2d's closed form gives the same for the real records.
- U: which frames the client draws for a swing that starts in; d2d keeps drawing the whole animation over the shorter swing.

## A shapeshifted player's swing (FUN_00623f50 under a disguise, FUN_00646170)

- **The record.** `FUN_00624390` (a mode's start) and `FUN_00623f50` (its rate) both run the unit's type, class and mode through
  `FUN_00645270` (the disguise look, `GameData::disguise_of`) first. A player in Werewolf's or Werebear's state is then type 1 and the
  wolf's or bear's MonStats class: `FUN_00620f00` keeps that monster's AnimData record at +0x50, the frames come from it
  (`+0x48 = record +8 << 8`, 0x6244ed..0x6244f4) and the speed too (+0xc), the switch at 0x624408 takes the type-1 arm, and
  `FUN_00623b10` gives no start frame (it reads its table for a type-0 look only). d2d: `Fight::player_anim` takes
  `npc_timing` of the look; the client's get-hit draw takes `Scene::disguise_anim`'s GH.
- **The rate.** In the attack branch (`FUN_00621580`), a unit with a state of the `meleeonly` set (`FUN_0063a7b0(unit, 0x26)`:
  data tables +0xcc + 4 x 0x26; `FUN_00618100`'s descriptor gives States.txt `meleeonly` bit 0x26 at 0x61842d; the wolf's and the
  bear's rows) takes `FUN_00646170(unit)` for the AnimData speed when that isn't 0. FUN_00646170: 0 unless a player
  (`+0`) with `+0xc8` bit 3 (`FUN_0063a400`, a disguise held); the weapon from `FUN_00623990(unit, 0)` (19 with none); its time
  through `FUN_0062a710`, the class's own A1 with the weapon's class, IAS (stat 93) and WSM (`FUN_0064f5b0` has no disguise
  call, so the human's record); a time below 1 gives 0; else `(+0x48 & ~0xff) / time`, `cdq; idiv` (0x6461b8..0x6461c1). The
  rest of the branch is the player's: `x (effective IAS + stat 68)%`, clamped 15..175.
- **+0x48 is the mode before.** The type-1 arm calls `FUN_00623f50` (0x6244de) before it stores the new record's frames
  (0x6244f4), so FUN_00646170 divides the frames of the mode the swing starts from: the stand's after a stand, the run's
  after a run. d2d: `Fight::set_pmode` takes the mode it leaves (`owner_mode` for a stand or walk) into `Fight::shifted_rate`;
  `rules::shifted_attack_speed` is FUN_00646170's division: `uv run python shifted_speed.py` (in tools/emu) prints the cases
  that match (all 4000 on 2026-12-17), and its `inc` mode writes the frozen cases `test_shifted_speed` checks.
- Not ported (`ponytail:` in `gamedata.cpp`): under a look `FUN_006213d0` takes the monster's MonStats Velocity / Run
  (+0x36 / +0x38) for a walk's or run's base, and `FUN_00623f50` sets the path's velocity from `FUN_00621360` on the same look.
  A Barbarian's or Assassin's weapon here is the skill's weapsel pick (`FUN_00623990`'s switch on Skills +0x168), d2d's the first
  usable one in hand (`ponytail:` in `setup.cpp`).

## Cold, freeze and poison lengths (SUnitDmg.cpp)

The damage record (ints): [9] cold, [10] / [0xb] poison per tick (256ths
of life) / length, [0xc] cold length, [0xd] freeze length.

- **Building it** (`FUN_0057b7d0`): [0xc] += stat 56 coldlength when cold
  damage > 0; [10] = roll(stat 57, 58), [0xb] += stat 59 (over stat 326 when
  above 1, or stat 101 instead). A monster's El per mode
  (`LAB_005a502b` / `LAB_005a5245`): cold 54 / 55 = min / max, 56 = Dur;
  poison 57 / 58 = min × 10 / max × 10, 59 = Dur × 2; frze (12) has no
  case.
- **Before resists** (`FUN_0057c140`): cold or freeze length: stat 153
  (cannot be frozen) zeroes both, else 118 (half freeze duration) halves
  them. State 0x85 zeroes the poison length, 0x83 the burn's.
- **Resists** (`FUN_0057c1e0`, the table at 0x732980: 12 × 44 bytes {record
  offset, resist, max, attacker pierce, absorb %, absorb flat, ...}, read
  by `FUN_0057bf80` → `FUN_0057be00`): value × (100 − res) / 100, res at
  most 100. Cold and freeze length use cold resist (43 / 44 / pierce 335);
  the poison length uses stat 110 poison length reduction (pierce 336),
  poison resist only the per-tick damage. `FUN_0057be00`: stat − pierce;
  a player adds the difficulty penalty to all but physical / magic, caps
  at 75 + the max stat (≤ 95; 75 with none, so PLR's 75), −100 the least;
  monsters use the same −100 floor, including physical and magic, with no
  upper cap before the immunity check. `tools/emu/sk_resist.py` compares
  the effective resistance and the magic missile's damage with 1.14d.
- **Applied** (`FUN_0057c6c0`): chill `FUN_0057af80` ([0xc]), freeze
  `FUN_0057b230` ([0xd]), poison `FUN_0057ac50` ([10], [0xb]).
  - Chill: state 11, −50 on stats 67 velocitypercent, 68 attackrate, 69
    other_animrate for a player; a monster's MonStats coldeffect
    (+0x168 + difficulty), none at 0, the length over DifficultyLevels
    MonsterColdDivisor (+0x18) when negative, 20 % for state 0x6b. At least
    1 tick, only ever lengthened; then `FUN_00623f50` re-rates.
  - Freeze: a player's is chill. A monster's is state 1, the length over
    MonsterFreezeDivisor (+0x14).
  - Poison: state 2, hpregen −per tick; a new one at least as strong
    replaces the old.
- **Rates** (`FUN_00623f50`): walk % = effective FRW (table 0x6e8e24) +
  stat 67 (100; running run × 100 / walk), at least 25, on the walk
  velocity and on the walk's animation (RN 0x65, WL / TW 0xd5, char-select.md
  "Unit animation timing"); attack % = effective IAS + stat 68, 15..175 (attack_ticks'
  eias, chill as −50 SIAS). Only stat 93 (item_fasterattackrate, by the
  table 0x6e8e24's row: `FUN_00621740`) goes through 120 v / (120 + v);
  stat 68 (attackrate: a weapon's speed as its own stat 68, the auras' and
  skills' SIAS, chill's −50) is added as it is (0x6241e7..). So an aura's
  attackrate (Fanaticism) is SIAS, not IAS (d2d: `Fighter::sias`; V:
  `tools/emu/player_attack_rate.py`, `test_player_attack_rate`). A monster (0x623f50 on): its cast mode (SC, 7:
  `FUN_006216e0`) runs at min(100 + effective FCR, 175) % of its AnimData
  speed, stat 68 / 69 not read; an attack mode (`FUN_00621580`: A1 / A2,
  and S1..S4 / SQ while the unit's current skill has UseAttackRate) at effective IAS + stat 68
  (attackrate, 100 base), clamped 15..175; a moving mode (`FUN_006214a0`:
  WL, RN, and S1..S4 too for a class under 0x19a that isn't a MonStats npc,
  the mode row's +4) at stat 67 + effective FRW, at least 25, of its
  MonStats +0x36 (+0x38 in RN), not of the AnimData speed: the loader
  derives those (`FUN_00650f00`) from its BaseId row's AnimData WL speed x
  Velocity / the base row's, and the run one from the base row's walk one /
  2 (rows under 0x19a) or its AnimData RN speed, x Run / the base row's; a
  get-hit (GH, 0x62409f) at 50 + effective FHR; a block (BL) at 50 (100 in
  state 0x65) + effective FBR, at least 1; a knockback (KB) at the walk
  base; DT / DD (the row's +0x10, `FUN_00621630`) at the AnimData speed;
  any other at stat 69 (other_animrate) clamped 15..175. The rate is at
  most 0x7fff, 0 when not above 0. SQ (and S1..S4 from class 0x19a) is a
  moving mode too while the unit's skill instance has flags & 1 and not
  0x1000 (`FUN_006446a0`; DiabRun's do-func sets it, 0x5cd498): not in d2d,
  which keeps no instance flags. d2d: `rules::monster_mode_rate`,
  `MonType::walk_base` / `run_base`, `mode_rate`; V:
  `tools/emu/mode_rates.py` (`test_mode_rates --mode-rates`).
  `FUN_00621580` (ECX mode, EDX unit type, stack unit, class): a monster's
  row is 0x6e8b90 + mode x 0x14 (class < 0x19a, else 0x6e8cd0, the same
  for these columns). +0xc set (A1, A2): an attack mode. +8 set (S1..S4,
  SQ): an attack mode when the unit's current skill (`FUN_00620250` ->
  `FUN_006439a0`, unit skill list +0x10; its id `FUN_00643ce0`) has record
  byte +6 & 8 (`DAT_006ce274`): flags bit 0x13, which the Skills.txt loader
  (0x6169d5: {"UseAttackRate", .., 0x13}) sets from UseAttackRate. 45
  non-class rows have it, among them Fire Hit, MonFrenzy,
  BloodLordFrenzy, Teleport 2, Cry Help, Overseer Whip, Suck Blood, the
  Baal / Imp teleports, Vine Attack and the druid auras' S1 / SQ casts.
- Ported: `chill_length` / `monster_blow` (combat.hpp), `Fight::land`
  (monsters), `Fight::chill_rate`; the merc and the chill's 0x6b roll aren't.

## Cures

- **NPC heal** (`FUN_00578d30`, from `FUN_00578e70` / `FUN_00578ed0`):
  life, mana, stamina to max; states 2 (poison) and 1 (freeze) off, and
  every state flagged at DataTables+0xfc (`FUN_00578c20` →
  `FUN_0063a460`: the curses). Pets: `FUN_00578ca0` (life, curses,
  poison, freeze). Chill stays.
- **Well** (`FUN_00585720`, in OperateFn 22 `FUN_005858a0`): life / mana
  Parm1 / 256, stamina; the same states off, each one counting as a
  drink. Pets: `FUN_005856a0`.
- **Antidote / thawing** (misc.txt pSpell 6): states antidote / thawing
  for len 750 (+50 poison / cold resist, +10 max), clearing cstate1 / 2
  (poison; freeze, cold). Akara stocks both. The state (`FUN_005beda0`):
  a second drink adds len to what's left; its stats set while it lasts.
- **pSpell 6 in full** (the server entry of the table at 0x741790,
  `FUN_005bef90`). The misc.txt columns are FUN_006315d0's: `state` +0x98,
  `cstate1` / `cstate2` +0x9a / +0x9c, `stat1..3` +0x9e / +0xa0 / +0xa2
  (ItemStatCost link 0x96c800), `calc1..3` +0xa4 / +0xa8 / +0xac and `len`
  +0xb0, the four calcs compiled by `FUN_00631530` (skills.md "An item's
  calc").
  1. Each cstate with an id from 1 up to the States count is ended: its
     state list off the unit (`FUN_006256b0`, `FUN_006277e0`,
     `FUN_00626cd0`) and its bit cleared (`FUN_00639df0` / `FUN_00639db0`).
  2. `FUN_005beda0`: nothing unless `state` is from 1 up to the count and
     `len` (`FUN_00627c20` on the drinker and the item) is at least 1. A
     state already on keeps going: the end frame is now + what it had left
     + len (`FUN_006260b0`); else a new list (`FUN_006251f0`, ended by
     `FUN_0056e900`) and its bit set. Then each stat with an id in range
     and a calc that isn't 0 is set to that value in the list
     (`FUN_00627150` -> `FUN_006270b0`, a set, not an add); a stat whose
     calc is 0 keeps what it had. staminarecoverybonus (0x1c) above 0 also
     sets stamina (10) to max stamina (11) + 0x100 when it is under the max.
  A row whose `state` is also a cstate ends its own state first, so a
  second drink starts over at len rather than adding to it.
  d2d: `Fight::drink_state` for the player (calcs: `GameData::state_spells`);
  the merc still takes only the antidote / thawing shape (`merc_drinks`).

## Death

- **As the player dies** (the death mode, `FUN_00580ec0` → `FUN_00535ab0`;
  a monster's kill):
  - the save's died bit: `FUN_00538650(client, 8, 1)` at `00580f7c` sets
    0x08 in client `+0xa`, the save's status (`+0x24`), softcore or
    hardcore. `FUN_0057fca0` sets it again when the death has played
    (`0057fd3f`); with a realm (`DAT_00883d50`) and a hardcore character it
    then saves at once (`FUN_00532400`);
  - experience (`FUN_005359f0`): DifficultyLevels DeathExpPenalty (0 / 5 /
    10) % of the level's span, exp_next[level] − exp_next[level − 1] (the
    Experience.txt thresholds, `FUN_00611800`), never below the level's
    start + 1;
  - gold (`FUN_005357d0`): min(level, 20) % of the purse and the stash
    together; in single player (game type 3) no more than what leaves level
    × 500, and only from the purse; the rest of the purse falls where the
    player dies (`FUN_00535510`, split into piles by `FUN_0055a090`); the
    purse goes to 0 and goldlost (stat 175) holds the loss. Killed by a
    player (the killer of type 0, or of type 1 whose owner `FUN_0058f0d0`
    is a player: the flag at `[ebp-8]`, 0x535850 / 0x53586f), the loss
    itself falls instead (0x53590d), its piles taken off the purse
    (`FUN_00535510` → `FUN_00530ea0` on stat 0xe), and the rest of the
    purse stays: the jump to 0x5359b4 skips the zeroing at 0x5359a8.
    Outside single player a loss over the purse takes the difference from
    the stash first (0x5358b1..0x535908). d2d: `World::death_penalty`, a
    pet's owner by `Fight::pet_owner` (tests/game/test_pvp_world.cpp,
    tests/game/test_pet_strikes_player.cpp).
- **The slain message** (`FUN_0054d8a0`, from `FUN_00580ec0` only when it has
  a killer, 0x580ff2): a player's death puts it in mode 0 through
  `FUN_0057cee0` (`FUN_00580a70(0, 0, attacker type, attacker id)`), the
  attacker that dealt the record, so the death mode's unit is the killer; a
  monster owned by a player (`FUN_0058f0d0` returns a type-0 unit; a monster owner stays as it is, 0x54d8a0..0x54d8d6) is put on that player. A player's own blow names that player (killer type 0: `Fight::hit_player`, `Fight::player_missile_hits`, `World::killer_name`); a revived pet's swing at a player its owner is hostile to (its search's enemy test `FUN_005dca70` → `FUN_00554200` takes both to their owners: `Foe::hostile`, `Fight::pets_turn`, `Hero::pet_hits`) names its owner (`Fight::pet_owner`, tests/game/test_pet_strikes_player.cpp). A NecroPet's search (golems, skeletons, mages, the Valkyrie) takes those players too (`Fight::pet_nears`, room-ordered with the monsters; a player size 2, threat 14), and its swing or shot at one is the pet's (`Fight::pet_attack_player`, `Fight::pet_hits_player`, a shot's `Missile::pet`): no leech for the owner; on a melee hit Clay Golem's item_slow (`FUN_005c0310`, at most 50 on a player, 0x5c034d; state 0x18 for 0x2ee frames, 0x5c0400) and the player's thorns on the pet; Blood Golem's steal (`FUN_005c6530`) takes nothing off a player, whose alignment 2 fails `FUN_006259b0` (tests/game/test_necropet_strikes_player.cpp). The traced pets (`Fight::pet_think_turn`: wolves, bears, vines, sentries, the Hydra, the Shadows) take them too: the mode 5 foe, a sentry's or vine's mode 6 (`FUN_005dc970` takes a player: `Fight::pet_second_foe`), and the Shadow Master's unit list (a player of type 0, its foe, never worth chasing: `FUN_005eb650` takes monsters); their swings, shots, breaths, Vine Attack and a Shadow's missiles at a player are the pet's (tests/game/test_traced_pet_strikes_player.cpp). A pet's enemy aura (`Fight::pet_aura`: `FUN_005cf3a0` / `FUN_005d0920` → `FUN_0056b7e0`) takes them through its aurafilter (`player_takes`: kPlayers, kEnemies), the record the pet's; Holy Freeze's callback (`FUN_005d07c0`) gates only a monster on its coldeffect, and its shatter roll steps the player's seed (tests/game/test_pet_aura_player.cpp), d2d has no merc blow on a player, and its minions' owners are monsters. The
  builder fills S->C 0x5a at 0x54d91f: event 6, colour 4, +3 the killer's
  class (unit +4, -1 none), +7 its unit type (6 none), the dead player's
  name, and the killer's name (a player) or SuperUnique row (+0x18, a
  monster with `FUN_005a0180`); `FUN_0054aa40` sends it. With no killer
  there's no message. The client's line is net-packets.md's 0x5a event 6.
  d2d: `Foe::striker_id` (each blow's `Monster::id`, `Foe::take`), `Hero::struck_by`
  (a trap object's or barrel's blast too), `Fight::die` keeps it as
  `Hero::killer`, `World::killer_name` names it (test_slain_message). Cited,
  no oracle run.
- **A player's kill leaves an ear** (`FUN_0055a200`, `FUN_00580ec0`'s death
  mode; cited, decompile only, no disassembly or oracle run). `FUN_00580ec0`
  calls it, after the died bit and the experience and gold losses, when the
  dying unit is a player (type 0) and the killer is given and is not the
  dying unit, and the killer is either a player (type 0) or a monster
  (type 1) whose owner (`FUN_0058f0d0`: the summoner behind a pet or a
  merc) is a player other than the victim. Then, for the victim (EDX; ECX is
  the game, `FUN_00580ec0`'s own ECX, which the decompile hides at the
  call):
  1. victim missing or not a player: nothing;
  2. `FUN_00633640(0x20726165, &index)` ("ear " as a little-endian code)
     finds the item row (stride 0x1a8); no row: nothing;
  3. the victim's x, y (`FUN_00620870`) and room (`FUN_00620bb0`), then
     `FUN_00555da0` finds a free spot (the same call as a dropped item,
     drops.md "Where a drop lands"): the search starts from (x + 2, y + 3),
     or from (x, y) when that offset is off the rooms (`FUN_00463740`), not
     from the victim's own coordinates; none: nothing;
  4. `FUN_00559ce0` makes the item (the create record of drops.md, level =
     the victim's stat 0xc through `FUN_00625480`, so its item level is the
     victim's level; the other literals 4, 2, 1, 1 and the zeros are as the
     decompile shows them and are not resolved here);
  5. `FUN_00558aa0` puts it on the ground at the spot in the room
     `FUN_00555da0` returned (items.md "ground placement").
  What the ear holds is set in `FUN_00558d90`'s unit-type-7 branch (a record
  whose +0x2c is 0): the name is `FUN_006221a0(record unit)` (the player's
  name, `FUN_00628370` copies it to item data +0x4a), the level is that
  unit's stat 0xc (`FUN_006283d0`, data +0x48); the record's unit must be
  a player, else the item is thrown away (LAB_005590e2). Which unit the seed
  puts in the record is not visible in the decompile (the ECX of the call);
  the ear carrying the victim's name and level is the reading that fits
  steps 1 and 4, not a traced fact. d2d: not ported (no ear is ever made;
  `d2s` only reads and writes a saved one, items.md "compact reader").
- **When the death has played** (mode 0x11: `FUN_00581020` →
  `FUN_0057fca0` → `FUN_0057f700`, PlrModes.cpp): a corpse unit, the
  player's class in mode 0x11, at most 16 a player. Everything worn (body
  locations 1..12) and the item in hand go onto it; its experience stat is
  75% of what the death took.
- **Resurrecting** (C → S 0x41, `FUN_0054c0e0`): hardcore ends the game;
  otherwise life, mana and stamina full, and the player goes to the act's
  town at its start.
  Taken in mode 0x11 alone (`0x54d7a2` in the dispatcher `FUN_0054d750`,
  `0x54c107` again), which the death's end sets (`0x57fd8e`) after it makes
  the corpse (`0x57fd1c`): nobody gets up with their gear on
  (`tools/emu/respawn_corpse.py`).
- **Taking one's corpse** (`FUN_0057fb70`): its experience, when not 0, back to the
  player as an award (`FUN_0057eab0` -> `FUN_0057e510`: lastexp, the cap, the level-up;
  `tools/emu/corpse_exp.py`); `FUN_00562f30` then runs two phases — Phase 1 repeats body
  locations 1..12, deferring gear short of its requirements for a later
  pass while sending wearable gear whose slot is blocked straight to the
  inventory, and Phase 2 auto-equips/belts then stows whatever remains;
  the corpse goes when nothing's left on it.
  The worn pass (`FUN_00562f30`): body locations 1..12 of the corpse, in
  order, passes repeated while one moved something (`0x562f70..0x563179`;
  `tools/emu/corpse_pickup_passes.py`). An item short of its requirements
  (`FUN_0062eaf0`) stays on the corpse for the next pass so a later slot's
  `+Str`/`+Dex` can unlock it; one whose requirements pass goes to
  `FUN_0055f2d0(player, item, &A, &B, &loc)`, A the player's item at its
  location, B the one at the other side's (`FUN_0055f240`: 4 <-> 5,
  6 <-> 7 the rings, 0xb <-> 0xc). Both free: it fits. Both taken: no.
  A taken, B free (0x55f32f..): it goes to the other side instead, with A
  as its pair. For a hand the pair is then checked (a bow with what it
  Shoots, a quiver only with its bow, two weapons only for a Barbarian
  (class 4) or an Assassin with two claws (type 0x43), else one weapon;
  a monster unit (the merc) any two); a ring needs nothing more. Active
  slots 1..10 (`mode 3`) run `FUN_0063d1d0` and apply item stats
  (`FUN_0055c2c0`); weapon-switch slots 11..12 (`mode 4`, `0x5630fa`)
  skip both. Blocked: to the inventory now (`FUN_005600a0`); fits: worn
  (event 4, `FUN_00543d80`). Phase 2 (`0x56319d..0x563335`) then walks
  whatever remains (still-unwearable worn gear and any held cursor item),
  first trying auto-equip (`FUN_00562e00`) and belt (`FUN_0062bad0` /
  `FUN_0063c790`) while one moved, then the inventory grid
  (`FUN_005600a0`), and ends with `FUN_0055dbc0`.
- **Saving:** the d2s keeps a corpse list after the player's items ("JM",
  count, then 12 bytes and an item list each; `FUN_00533850` makes them
  again on joining).
  - Which corpse (`FUN_005697f0`): over the player's corpse list
    (inventory +0x34, oldest first, `FUN_0063d570` / `FUN_0063d610`),
    each corpse with items (`FUN_0063cd60`) scores 1 + the repair cost
    at Malah (`FUN_0062fdc0` -> `FUN_0062efb0` mode 3, npc 0x201, the
    player's quest flags for the game's difficulty, 0x5698a8..0x5698b4) of
    each item that isn't gold (`FUN_00629bb0(item, 4)`); the highest
    score is written, a tie to the later (`local_18 <= score`). None with
    items: count 0. The 12 bytes: a word, then the corpse's x and y
    (`FUN_0045adf0` / `FUN_0045ae20`).
  - Read back (`FUN_00533850`): a corpse unit (`FUN_00555230` type 0,
    the class, at 0, 0, no room, mode 0x11) with the items, on the
    player's corpse list with flag 1 (`FUN_0063d470(.., 0, 1)`); the
    saved x / y aren't read.
  - Laid when the player comes into the game (`FUN_005394a0`, after the
    player stands: `FUN_0053bc10`): each flagged corpse at the player's
    act's town (`FUN_0061ab70`) start, spawn index 0 (`FUN_0061b060`,
    tile x 5 + 3), then `FUN_005352c0`: the nearest free spot by
    `FUN_0064e7e0(room, &xy, 2, mask 0x9c19, 4)` -> `FUN_0064dea0` with
    test 2 (`FUN_0064d9b0` case 2: the plus, `FUN_0064d100`) against
    0x9c19, which holds the player's own 0x1000 footprint, and a step of
    4 (rings of radius 1, 5, 9, ..., 49, the last under FUN_0064dea0's
    limit of 50: `corpse_spot.py limit`; spots 4 apart along each edge;
    `FUN_0064e7b0` steps 1); with the player on the start the corpse lands
    at (x - 1, y - 1) (tools/emu/corpse_spot.py). Mode 0x11.
- **The look:** a death COF has only a TR layer and only LIT pieces (no
  BATRHVYDTHTH); a composite piece missing in a mode is drawn as LIT.

d2d: `World::death_penalty` / `make_corpse` / `take_corpse_items`
(server.hpp), the View's `corpses` (drawn lying, clickable as -3000 - k),
d2s `parse_corpse` / `write_save(..., corpse)`.
ponytail: the gold pile isn't split; a saved corpse lies by the camp's
start (the save's x / y aren't read); goldlost isn't kept.

## A unit's hit records — unit +0xac (SUnitDmg.cpp)

A melee skill's start builds its blow's damage record against the unit it
swings at, and its do (the action frame) resolves that record. Between the
two the record waits in the attacker's own list: unit +0xac is the head of
a singly-linked list of 0x88-byte nodes from a pool (`FUN_0040b430`
/ `FUN_0040b480`, the allocator's alloc / free with the pool in ECX, the
size or the node in EDX, file and line on the stack, `RET 0xc`; as in
`path.md`'s `STRUCT_FreePath`); each of the three that change it takes in ECX a
context whose +0x1c is that pool (what it is was not traced). A node: +0
that context, +4 / +8 the attacker's
type and id as it was added, +0xc / +0x10 the struck unit's, +0x14 the
0x70-byte damage record (a copy), +0x84 the next. The record's +0 holds the
hit flags (2: built, so `FUN_0057dbf0` skips `FUN_0057b7d0`) and its +4 the
result flags: bit 0 the blow landed (the to-hit roll passed and nothing
stopped it: `FUN_0057ec10` clears it when `FUN_0057dfb0` returns any bit,
setting 0x10 / 0x100 / 0x80 / 0x8000 for its bits 1 / 2 / 4 / 0x10), bit 1
it kills (`FUN_0057dbf0`: the record's damage over the unit's life).

- **`FUN_0057ca80`** (ECX the context, EBX the attacker, EAX the struck unit,
  the record on the stack, `RET 4`): only for a struck unit of type 0 or 1
  (a player or a monster; the test for an object of class 7 / 0xb before it
  can't change that), allocates a node (SUnitDmg.cpp:0x7cb), fills it as
  above and makes it the list's new head. A null struck unit faults reading
  its type (0x57ca9f); a null attacker, once the struck unit passes, reading
  its type (0x57cac5). One caller: `FUN_0057dbf0`, the build's end (34
  callers: the melee starts, `FUN_005d7ea0` the Bash family's, `FUN_005d5880`
  Dragon Talon's, `FUN_005d7090` Dragon Tail's, and dos that build a record
  of their own, `FUN_005d3490`, `FUN_005d7850` ...), the record added
  whether the blow landed or not.
- **`FUN_0057d690`** (ECX the attacker, EDX the struck unit; no stack
  args): read-only. Null either: 0. Else the first node from the head (the
  newest) whose +4 / +8 equal the attacker's type and id now (`FUN_0044be50`
  / `FUN_00451f50`) and +0xc / +0x10 the struck unit's; returns its +0x14,
  the record, or 0. Callers: the Bash family's start itself (`FUN_005d7ea0`
  adds calc2 x 256 to the record's +8 after the build) and the dos that
  read the record before resolving it: `FUN_0056f1f0` (srvdofunc 2: its
  srvoverlay, Skills.txt +0x4e, on the struck unit through `FUN_00621e40`
  when the record's +4 bit 0 is set; its auratargetstate, +0x82, the same
  way, which no 1.14d do-2 row has; with neither column it doesn't look and
  no record means no blow), `FUN_0056f115`, `FUN_005ce8e0` (Sacrifice),
  `FUN_005d0350` (Conversion), `FUN_005d3490`, `FUN_005d5a30`, `FUN_005d7850`
  and others.
- **`FUN_0057d4f0`** resolves it: the same lookup (through the accessors),
  a copy of the record, the reach test (`FUN_00622c40`, range 3 for a
  monster attacker, else 1), then the hit's effects and `FUN_0057cee0`
  (the damage), and last `FUN_0057c9f0` on the pair; out of reach it only
  drops the pair. No record: nothing. A landed blow by a player or monster
  in mode 0 (its death) returns before the drop, leaving the record.
- **`FUN_0057c9f0`** (ECX the context, EDX the attacker, the struck unit on the
  stack, `RET 4`): frees (SUnitDmg.cpp:0x79f) every node whose +4 / +8 /
  +0xc / +0x10 equal the two units' raw +0 / +0xc, unlinking each first.
  Null either or an empty list: nothing. Callers: `FUN_0057d4f0`, and
  `005caf30`, `005cbfc7`, `005cdf10`, `005d8e00`, which drop a record they
  won't resolve.
- **`FUN_0057c980`** (ECX the context, EDX the attacker; no null check, a null
  one faults reading +0xac): frees (SUnitDmg.cpp:0x769) every node whose
  +4 / +8 equal the attacker's raw type and id, whatever it struck. Two
  callers, both teardown: `FUN_005349d0` (a unit's removal) and
  `FUN_00553570` (freeze, `tools/emu/freeze_resume.py`). A node names
  another type or id only after the unit's own changed since it was added.

So the newest record of a pair wins, a swing cut short leaves its record
in the list until the pair's next resolve or the attacker's removal frees
it, and a record against an object (a barrel's) is built but never kept.
- **`FUN_0057e240`** (`__fastcall`, ECX / EDX plus two stack args, `RET
  0x8`): forwards the same four arguments, unchanged and in the same
  order, first to the already-ported `FUN_0056e170` (physical/leech
  portion of a skill's damage) then to the already-ported `FUN_0056e0c0`
  (elemental portion). No branch of its own; one caller, `FUN_005d3140`
  (Static Field, skills.md:1129, already ported), which builds a damage
  record from the result with `d2d_objects_take_blast`. d2d: no function
  of its own found for this pairing; not flagged as a difference since
  the two pieces it combines are already ported separately and the
  combiner adds no logic.

`FUN_0056e170(skill, level)` (ECX the caster, EDX the damage record) does
nothing for an id outside `0 <= id < count` or a null row. Otherwise it
takes FUN_00647bc0 (the minimum, by its use below) and FUN_00647d00 (the
maximum), both called as (unit, skill, level, 0); then
FUN_0045c3e0 on the caster's seed (`+0x20`) with bound `max - min` (so
the roll is `0..max-min-1`: the maximum itself never comes up; a bound under 1
gives 0 and leaves the seed alone); and adds `min + roll` to the record's `+8`.
The decompile hides the bound argument (it is EDX at the call; seen in the
disassembly, `0056e1c1`). Run with FUN_00647bc0 / FUN_00647d00 hooked (logged,
scripted results) and the real seed draw, 36 cases:
`tools/emu/skills_combat_helpers.py`. Their formulas and d2d are not compared.

d2d: `rules::HitRecords` (hit_records.hpp; `tools/emu/hit_records.py`,
`test_hit_records`), one per player (`Hero::hit_records`). A do-2 skill's
swing builds its blow as it starts (`Fight::start_swing`, `build_blow`: a
miss with no roll out of reach or at no foe) and its action frame lands
that one (`Fight::hit`): none, no blow; a landed one plays the srvoverlay
on the monster (`test_hit_records_swing`). Every other skill still builds
and lands its blow at once on the action frame. A player's list goes with
its `Hero`; nothing calls `drop_self` yet (d2d has no player freeze).
ponytail: the monsters', merc's and pets' blows keep no record.
Re-check: `python3 tools/ghidra/fn.py 0057ca80 0057d690 0057c9f0 0057c980
0057dbf0 0057ec10 0057d4f0 0056f1f0 005d7ea0 0057e240 0044be50 00451f50
005d3140`.

## A unit's +0xdc field — FUN_00553980 (SUnit.cpp)

`__fastcall`, ECX the unit: null-safe getter, `unit[0xdc / 4]` (byte
+0xdc) or 0 for a null unit. No caller outside `.\UNIT\SUnit.cpp`'s own
sequence/overlay helpers (`00540df0`, `00540e60`, `00540ea0`, `00540ee0`,
`00540f30`, `005415a0`); the field itself isn't named here, not traced
further. d2d: no function of its own; not flagged as a difference, since
nothing was found reading or writing this field outside that same
cluster.
Re-check: `python3 tools/ghidra/fn.py 00553980`.

## Hurricane active pulse — FUN_005c8380 (`srvactivefunc` 145)

- **`FUN_005c8380`** (`__fastcall`, ECX the game, EDX the caster, stack `(skill_id, level)`, `RET 8`):
  1. Validates `skill_id`, `level > 0`, valid `aurastate` (`+0x80`), and active state (`FUN_00639df0`); on failure cancels event 5 (`FUN_00540e60`) and returns 0.
  2. In-town gate (`0x5c83e3..0x5c8436`): if `!(skill->flags[+5] & byte[0x6ce268])` (`InTown` bit 0) and `FUN_0061ab00(FUN_00620bb0(caster))` is nonzero, frees the state's stat list, clears the state (`FUN_00639db0(..., 0)`), cancels event 5, and returns 0 without rolling RNG.
  3. Radius check (`0x5c844e..0x5c8462`): evaluates `aurarangecalc` (`+0x64`) via `FUN_00646ca0`; if `radius <= 0`, cancels event 5 and returns 0 without rescheduling or rolling RNG.
  4. Reschedules event 5 for `game->frame (+0xa8) + FUN_004efc80(skill_id)` (`Param4`, `+0x154`), then checks `FUN_0061ab00(room)` a second time (`0x5c8496..0x5c84a8`): in town even with `InTown` set it keeps the state and timer but returns 0 without rolling or striking.
  5. Zeroes one `0x70`-byte stack damage record, rolls physical (`FUN_0056e170`) then elemental (`FUN_0056e0c0`) ONCE on `caster->seed` before the area walk, ORs `ResultFlags` (`+0x12e`) into `+0x04` and `HitFlags` (`+0x130`) into `+0x00`, and calls `FUN_0056bad0(game, caster, 0, 0, radius, &dmg, skill->aurafilter (+0x50))`.
- **`FUN_0056bad0`** defaults a 0 `aurafilter` to `0x8583` (`0x56bada`) and calls `FUN_0056b7e0` with callback `FUN_0056ba90` and `check_no_aura = 0`: `FUN_0056b7e0` tests integer-subtile squared distance (`FUN_006492a0 <= radius^2`) and `FUN_0056b3e0` (`aurafilter`; Hurricane's `42883 = 0xA783` enforces `kClearLine 0x200`, `kEnemies 0x8000`, `kSkipTownRooms 0x2000`, `kNotInTown 0x100`, `kUnitFlag4 0x80`, `kUnitFlag8 0x400`); `FUN_0056ba90` copies the single pre-rolled `0x70`-byte record (`rep movsd`) for each target and passes it to `FUN_0056b9c0`.

Oracle: `tools/emu/hurricane_pulse.py` (`PASS 15/15`, `MUTATION PASS 5/5`, frozen into `tests/hurricane_pulse_cases.inc`).
d2d: `Fight::buff_tick` (`components/game/fight/states.cpp`), verified by `tests/game/test_hurricane_pulse.cpp`.

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_004af6a0`, `FUN_004afbc0` | rows {walk?, stat, kind} by mode, 3 tables 0x725220 / 0x7252e0 / 0x725328; end-of-mode: stand again unless the class keeps its mode | its monsters have one mode, the World's (Monster::set_mode): no client table of what each mode does |
| `FUN_0057fdc0` | target set, mode, rate and action event filed, the used skill cleared (block has none), then FUN_0056faf0 | its players take a mode through Fight::set_pmode and start their skill there: no table of mode entries by target kind (0x6e1740) |
| `FUN_005a78a0` | picks a mode's row of functions (0x6e2260), with rows of their own for the Diablos, Baals, trapped souls and the Shadows' modes | its World steps each monster's mode itself (monster_update, Monster::set_mode): no table of per-mode start / action / end functions |
| `FUN_005a7b30`, `FUN_005a7ba0`, `FUN_005a7be0` | calls the mode's entry 1 or 2 of FUN_005a78a0's row, or clears the used skill and goes back to standing | its World steps each monster's mode itself (monster_update, Monster::set_mode): no table of per-mode start / action / end functions |
| `FUN_00621870`, `FUN_00621920` | +0x44 / +0x48 and AnimData's byte + 0x10 + frame, or a sequence's event; an object's length from its row's FrameCnt | works a unit's frame, length and frame events out from AnimData and the MonSeq rows at the time asked (mode_ms, action_due_ms, d2d::rules::sequence): no frame words on the unit |
