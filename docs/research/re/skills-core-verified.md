# Skills.cpp functions run against their oracles

Stock 1.14d's own code (Unicorn, tools/emu) for functions of
`.\SKILLS\Skills.cpp` that had a d2d port or a doc entry and no oracle.
Not the whole file: see "Not covered".

## The ammo a skill's start asks for (FUN_0056c4e0, client FUN_004c54f0)

Who calls it: srvstfunc 4 (LAB_005da8b0), Strafe's start (0x5dacd0),
srvstfunc 65 (0x56cab0: Throw, Left Hand Throw) and srvstfunc 1
(FUN_0056ca40: Attack, with a bow or crossbow). The client's copy answers
cltstfunc 1, 2 (FUN_004c5f70), 11 and 13.

A unit in ECX. Null: 0. Not a player: 1. Then:

1. The weapon: the skill's, FUN_00535bc0 (the client's FUN_00623990, hand
   0). None: the server answers 0, the client 1; FUN_004c5f70 then asks for
   a weapon itself and answers 0.
2. A weapon that shoots (FUN_0062e6f0): with the used skill Attack (id 0)
   and the weapon's stat 157 (item_magicarrow), 1. Else the right hand
   (slot 4), then the left (5): the first item that is stackable
   (FUN_006289f0), Throwable (FUN_0062ba80) or has stat 125.
3. Any other weapon: only the hand holding that weapon, under the same
   three tests.
4. The item's answer is FUN_0062a310's (some left), and an empty quiver in
   the right hand isn't passed over for a full one in the left.

So Left Hand Throw, weapsel 1, asks the left (not wielded) weapon alone.

Checked: `tools/emu/skill_ammo_start.py`, exhaustive (9248 cases) over the
weapon, Shoots, skill, stat 157 and both hands, for all three functions;
callees hooked, `--mutation-check` 8 ways.

**d2d differs, not changed.** `Fight::ammo_index` (fight/missiles.cpp) is
not run against this; read beside it, a bow or crossbow agrees, and any
other weapon takes the right hand's throwable, else the left's, whatever
the skill. With a throwing weapon in each hand, Left Hand Throw
(`Fight::cast_missile`'s check) asks the right one. The change, for a
weapsel 1 skill and no bow: take
`rules::throw_hand(tables, items, nullptr, true)` and only that item.
It is left out because the start is half of it: with the right weapon
broken at 0, game.exe's do (FUN_0056f550) still picks that broken item as
the other hand's and hands it to FUN_0056ecb0, while d2d's throw (`quantity > 0`) flies
nothing, so accepting the start alone would charge a cast that throws
nothing. The do path for a broken item is not traced.

## The client's nova ring (FUN_004c70d0)

ECX the unit, EDX what the ring starts at; row, second row, skill, level,
velocity on the stack (`ret 0x14`). The request is 0x5c bytes: flags 3 (4
more with a velocity), the unit, the row, the start spot (a unit's path
coordinates, or +0xc / +0x10 of a type 2, 4 or 5 unit's +0x2c), then 64
calls of FUN_004cd540 with the aim from the client's own tables 0x6dacc0
(x) and 0x6dabc0 (y). For Missiles.txt row 0xb0 (diabfire), bit 0x4000 of
the flags flips before each call, so it is set on the first, third and so
on; FUN_004cd540 makes no light with it (0x4cd540's test of the flags).

The 64 aims are `rules::kNovaRing`, which d2d had from the server's tables
(tests/test_client_nova_ring.cpp). `Monster`'s diabfire ring darkens the
even ways (ai.cpp), as the flags here; that line was read, not run.

Checked: `tools/emu/client_nova_ring.py` (600 rings; `--mutation-check` 6
ways). Not run: a second row (FUN_004c7000, stubs.md).

## The item skill entries (FUN_00647320)

Stdcall: unit, item id, skill, level, charges, remove (`ret 0x18`). Only a
player with a skill list, a level above 0 and a skill in the table. One
entry per (item id, skill):

- A grant appends a 0x40-byte node at the list's end: +0 the row, +8 the
  row's byte +0x10 when 7, 8, 10, 11 or 18 else 10, +0x28 the level, +0x38
  the charges, +0x34 the item id, +0x3c 1. An entry already there takes the
  new level and charges.
- A remove first sends the left or right hand back to skill 0
  (FUN_00643bc0 / FUN_00643c50 with -1) when its node is this item's entry
  of this skill, clears the used skill (+0x10) when it is this skill of any
  item, then unlinks and frees the entry.

Checked: `tools/emu/item_skill_grant.py` (3000 sequences on a made-up list
and table; `--mutation-check` 6 ways). d2d's `charged_skills` gives the same
entries in the same order for one grant per (item, skill)
(tests/game/test_item_skill_grant.cpp, 200 frozen runs).

**A repeat differs, not changed.** An item with two stat 204 entries of one
skill at different levels: each grant here overwrites, so the last granted
stands; `charged_skills` keeps the item's first. The order the stat hook
(0x55b800) makes those grants in isn't traced, nor whether any 1.14d item
can roll the pair.

## The client's skill unit filter (FUN_004c5960)

ECX the caster, EDX the unit, the flags on the stack. The bits are the
server's (rules::aura_filter_takes): the unit's kind (0x1 a player, 0x2 a
monster), dead or living (0x1000), undead, boss, prime evil, unit flags 4
and 8, out of town, same or other side (FUN_004c5910, FUN_00465c60), no npc
on a friendly walk, melee reach, not in state 0x56, a clear line. A monster
whose data word (FUN_00479150) is -1 is nobody's ally.

Checked: `tools/emu/client_unit_filter.py` (20002 monster and 20000 player
cases; `--mutation-check` 4 ways). d2d's `aura_filter_takes` answers 300 of
each the same (tests/test_client_unit_filter.cpp).

## The aura's pulse event (FUN_0056fcb0)

Unit event 8, the skill in the event. -1 is the right skill's aura: its node,
id and level, the row's aura bit (+4 & 0x20), the unit not dead, then the
cast (FUN_0056f7f0) and the next pulse (FUN_0056cda0). A skill id over 0 is
one held by a state: the row's aurastate on the unit, its list, the unit's
node of the skill, the list's stat 0x15e naming the skill; cast at stat
0x15f's level and armed again. Every other case drops event 8 for the id
(0 and below -1: nothing).

Checked: `tools/emu/skill_aura_event.py` (40000 events; `--mutation-check` 5
ways). The frame it files is `rules::aura_next_frame`'s
(tests/test_aura_next_frame.cpp); the gates aren't compared with d2d.

## Small Skills.cpp functions

Read from the disassembly and run with every callee hooked; no d2d function
is compared.

- FUN_0056b6c0: life, mana and stamina (stats 6, 8, 10) over their maxima
  come down to them.
- FUN_0056bd90: a player's skill with a pet type (+0xbe) caps it at the
  highest petmax (at least 1) over the PetType row's skills it has a level in.
- FUN_0056caf0: the Kick's start hits at once for MinDam << HitShift.
- FUN_0056d810: do ids 0..0xbe index the table at 0x7322b0.
- FUN_0056d8d0: record flag 8 clear sets unit flag +0xc4 bit 31; flag 2 runs
  FUN_0056d840 and FUN_00554040; then the pet is added, the limit at least 1.
- FUN_0056de40: refreshes passives, then a player's pet caps. FUN_0056e900
  ends a state and does the same, unless a dead unit keeps it.
- FUN_0056e230: a plain attack: a player takes mode 7 with the attack skill,
  a monster an action record.
- FUN_0056e450 and the client's FUN_004c7b20: the skill's target point is
  clear of mask 5 at the missile row's size.
- FUN_00644150: 2 under state 0x86, else 0. FUN_00644360: a skill node's +8.
- Client: FUN_004c6030 (Attack's do: a bow's missile, else the melee stub),
  FUN_004c7630 (the command 0x16 on a target) and FUN_004c7890 (a state's
  callback: do 0x43 charge, 0x4c whirlwind, 0x4d / 0x4e leap).

Checked: `tools/emu/skill_forwarders.py` (`--mutation-check`, one mutant a
group).

## Not covered

No oracle was written for these here, so nothing is claimed about them:
FUN_004c7990, FUN_0056c3f0 (the spend's own pick). FUN_004c5e30 and 004c6660 have
their own checks (tools/emu/radius_scan_first.py, setup_hooks.py).
