# Players and parties — counts, experience, gold (1.14d game.exe)

Our port: `components/rules/monsters/monsters.hpp` (`player_life_pct`,
`player_exp_pct`, `monster_stats`), `components/rules/combat/combat.hpp`
(`party_shares`), `components/rules/items/drops.hpp` (`roll_drops`' `nearby`),
`components/game/fight/deaths.cpp` (`Fight::killed`, `drop_counts`),
`components/game/items/loot.hpp` (`Loot::take`'s gold), `World::credit_party`.
Tests: `tests/game/test_game.cpp` (two players). The first survey is in
docs/design/net-host.md section 2; this file has the traced detail.

## Party membership — the control list

The host keeps one `D2UnitPartyControl` per game (game +0x1d2c, net-host.md):
an `nPartyId` counter and a `pSub` list of `D2UnitPartyControlSub` (one per
party), each with its own `nPartyId`, a `pPrev` link to the next sub in that
outer list (despite the name — the list is walked only that way, newest
first), and a `pSub` list of `D2UnitPartyControlSubSub` (one per member:
`nUnitGUID`, `pNext`).

- FUN_00540000 FreePartyControl: frees every member node, every party sub,
  then the control block itself (game teardown; `.\UNIT\Party.cpp` lines
  0x3f/0x43/0x47).
- FUN_005400b0 PARTY_UpdateNextPartyId: the next free id ≥ 3 not already
  used by an existing party sub, then leaves the control's counter one past
  it. Ids 0..2 are never issued (0xffff means none).
- FUN_00540100 PARTY_CreateParty: allocates a `D2UnitPartyControlSub` with
  that id and prepends it to the control's list. Halts (lines 0x7f/0x81)
  without a control block, or on allocation failure.
- FUN_00540180 PARTY_FreePartyMembers: frees every member node of one party
  sub, sending `SendAllPlayersPartyInfo` and S→C 0x8D (PLAYERPARTY) for
  each — but only while every member's GUID still resolves to a live unit;
  the first miss falls through to the halt at line 0x9a instead of being
  skipped. Then frees the sub itself.
- FUN_00540220 PARTY_DisbandParty: finds the sub by id in the control's
  list, unlinks it (patching the predecessor's `pPrev`, or the control's
  `pSub` for the head), then PARTY_FreePartyMembers it. A silent no-op if
  the id isn't found (no halt).
- FUN_005402d0 CheckUnitGUIDInAllPartyControlSubs: despite the name, checks
  one sub's own member list, not every party — true if `nUnitGUID` is
  already a member there.
- FUN_00540320 PARTY_AddUnitToParty: finds the sub by id, checks
  CheckUnitGUIDInAllPartyControlSubs first (already a member → returns 1,
  no-op), else allocates a member node, prepends it, sends S→C 0x8D
  (AssignPlayerToParty), then clears the hostile relation both ways between
  the new member and every member already in the list
  (PARTYSCREEN_ClearHostileRelation). Halts if the party, the unit, or the
  unit's type (must be UNIT_PLAYER) is invalid.
- FUN_00540460 CountPartyControlSubSize: member count of the party with
  that id, or -1 if no such party.
- FUN_00540710 GetPartyIdFromUnit: scans every party sub and its member
  list for pUnit's GUID; -1 if none. The search GUID is read through
  `pUnit->pInventory` via FUN_0063d450 when the unit has one — confirmed in
  the asm that function (named "INVENTORY_GetCursorItemGUID" by Ghidra)
  returns `pInventory->nOwnerGUID`, the inventory's own owner, i.e. the
  same GUID as `pUnit->nUnitGUID` for a normal player; it is not a
  cursor-item lookup, and not a bug.
- FUN_005407a0 PARTY_RemoveUnitFromParty: finds the unit's party
  (GetPartyIdFromUnit), unlinks its member node, sends the same
  SendAllPlayersPartyInfo / 0x8D pair as PARTY_FreePartyMembers, frees the
  node, then disbands the party (PARTY_DisbandParty) if membership drops
  under 2. Halts on a non-player or missing unit (line 0x130) or an
  unresolvable party sub (line 0x138).

Confirmed directly (already cited): FUN_00540290 FindPartyControlSub
(net-host.md:132) returns the `D2UnitPartyControlSub` matching an id by
walking the control's list, as described there; no correction needed.
The trace below adds the register convention and the halt path.

### The id lookup itself: `FUN_00540290` (batch 31)

The game pointer arrives in EAX and the id in CX; a plain `ret` hands back
the sub. The body reads the control list at `[game + 0x1d2c]`, takes its
first sub from `[list + 4]`, compares the low word of `[sub]` against CX and
follows `[sub + 8]` on a miss — the `pPrev` link of the section above —
returning the sub on a hit and 0 when the chain runs out. A null list
pointer halts on line 0xd2 through the reporter (the empty string 0x6cc837,
then exit -1), the same shape as the halts listed above.

Two details matter for a port. The compare reads a word, so the high half of
the id dword is left unread and a query above 0xffff still matches on its low
word. The walk carries no bound: it stops on the id or on a null link.

The caller FUN_005405a0 (FindUnitWithFilter) loads its ECX into EDI, keeps
the party id FUN_00554630 returned in ECX, and calls with EAX = EDI when
that id is not 0xffff; FUN_00540460 (CountPartyControlSubSize) inlines the
same walk against `[ecx + 0x1d2c]` and compares DX, which is where the "no
such party" -1 comes from. Re-checked by `tools/emu/party_control_sub_find.py
--mutation-check`, which scripts a game block, a control block and a sub
chain and compares the returned pointer, the halt's line, text and exit code,
and the untouched blocks.

Five more functions in the same file support the per-level and gold-split
math already described below and in net-host.md:

- FUN_005404c0 CountAliveUnitsLevelSum: a FindUnitWithFilter callback —
  adds the unit's level stat (`STATSEX_GetCurrentStat`, UNITSTAT_level) to
  `*pLevelSum` unless it's mode-zero dead (`CheckForModeZeroDeath`). Likely
  FUN_00540890's filter (net-host.md:132's "sums member levels");
  FUN_00540890 itself is not traced in this batch.
- FUN_005404f0 CountModeZero: a FindUnitWithFilter callback — `++*pCount`
  unless mode-zero dead. Confirmed directly: this is the "alive" counter
  already cited below for NoDrop's nearby count and for the gold split's
  member count.
- FUN_005405a0 FindUnitWithFilter: confirmed directly — calls
  `fpFilter(pGame, pMember, pData)` for every party member sharing pUnit's
  room's level id; when pUnit has no room, or no party (`GetPartyId ==
  0xffff`), it calls the filter once with pUnit itself instead — a solo
  player (or one not yet placed in a room) still counts as a party of one.
  This fallback case isn't called out in the existing citations.
- FUN_00540650 unit_gold_pickup_share: confirmed directly, with its own
  oracle — accepted = min(amount, cap − current gold) against stat 12 x
  10000 (the cap `FUN_00622e70` reads) and stat 14 gold; overflow is the
  rest. Matches the "room" check in the gold split below exactly.
- FUN_005406a0 BroadcastAutomapAllyPartyInfo: for every other party member
  found in the unit table, sends S→C 0x7F (AllyPartyInfo /
  PartyAutoMapInfo) to pUnit's own client — the automap's ally markers.

A d2d host (`d2d --host`, lan-host.md) keeps the control as `World::parties`
and `World::party_counter` (world/party.cpp: `new_party`, `add_to_party`,
`party_remove`); "The party buttons on the host" below. Joined to a
game.exe host, `apps/d2d/netgame.cpp` only mirrors the wire results (S→C
0x8b/0x8d/0x75/0x7f) into `NetGame::Unit::party` / `area` / `relation`
and the roster's records (`apps/d2d/netgame.hpp`).

### The member count itself: `FUN_00540460` (batch 32)

The name is `count_party_control_sub_size` (names.tsv); XrefsTo measured the
one call site `00540868`, in `FUN_005407a0` (PARTY_RemoveUnitFromParty,
2026-12-17). The game pointer arrives in ECX and the sub id in DX, with a
plain `ret` and no prologue. The body inlines the id lookup above against
`[ecx + 0x1d2c]`, the same word compare against DX, and on a hit counts the
member chain at `[sub + 4]` — each member's next link sits at +4, one count
per non-null step — handing the count in EAX. A miss hands -1; a null list
halts on line 0xd2 through the reporter, the empty string 0x6cc837, then
exit -1. ECX comes back 0 on the hit and the miss paths alike, EDX keeps the
incoming id, and the high half of the id dword stays unread.
**Verified**: `tools/emu/count_party_control_sub_size.py --mutation-check`.

## The unit relation list (server) — `.\UNIT\PlayerList.cpp`

The roster above (`DAT_007bb5c0`) is the *client's* mirror; the host keeps
the actual one-way relation flags per player on the unit itself: each
player's data (`FUN_006221a0`, the +0x14 player-data pointer) has a
singly-linked list at +0x38 of `{+0x0 other's owner id (from the other
unit +0xc, or -1), +0x4 flag bits, +0x8 unused (0), +0xc a bool from
`FUN_00554630() != -1`, +0x10 next}`, one node per player ever related to.
Every function below takes the "self" player's unit and the "other"
player's unit; none of the four calling conventions below is what
Ghidra's decompile shows — each hides at least one argument in ECX/EDX,
confirmed by disassembling the call sites (`CallArgs.java` from
005a5700..005a6150 against all four):

- **`FUN_0055b110(self EDI, other ESI)`** — the internal lookup used by
  `FUN_0055b140`: obtains self's player data, then walks +0x38 for the
  other's id. It returns no node for self. Its register-only arguments are
  the add function's saved operands; this is not a global toggle.
- **`FUN_0055b140(game ECX, self EDX, other stack)`** — add. A no-op for
  `self == other`, for either unit in state 7 (`FUN_00639df0`; what puts
  state 7 on a player is not traced here), or when `FUN_0055b110` finds an
  existing node. Otherwise allocates a node (pool-tagged
  `.\UNIT\PlayerList.cpp:0x6d`),
  keyed on the other's owner id, flags 0, and the `FUN_00554630() != -1`
  bool, and prepends it to self's list. Every caller below adds the pair
  both ways (self into other's list, other into self's) with two calls,
  one with the operands swapped, except `FUN_005a6080`/`FUN_005a60e0`
  (one direction only).
- **`FUN_0055b1e0(self EDX, other stack)`** — remove. Finds the node by
  the other's owner id, unlinks it (head or mid-list), and frees it
  (`.\UNIT\PlayerList.cpp:0x97`). No-op if `self == other` or not found.
- **`FUN_0055b260(self EDX, other stack, mask stack:uint, on stack:int)`**
  — set (`on != 0`) or clear the bits in `mask` on self's node for
  `other`, then calls `FUN_0053de20(other's owner id, self's new flags)`,
  which builds and broadcasts an S→C 0x8c packet (`FUN_005538d0` sends it
  to every player) — the same opcode `FUN_004dc440` reads client-side
  (party.md "The roster", above). No-op if the node isn't found.
- **`FUN_0055b300(self ECX, other EDX, mask stack:uint)`** — test: returns
  `node->flags & mask`, or 0 if `self == other` or no node. (Note: unlike
  the other three, *self* is the ECX operand here, not EDX — confirmed
  from the call sites at `005a5861`/`005a5ebb`/`005a617b`, not from the
  decompile.)
- **`FUN_0055b350`** returns the node's low 16 flag bits, or zero without a
  node. `FUN_0055b3a0` writes the node's +0xc, the party button's state
  as self sees other (0 INVITE, 1 none, 2 ACCEPT, 4 asked: "The party
  buttons on the host" below); `FUN_0055b140` starts it at 1 when other is
  in a party, else 0 (`0x55b1bb`). `FUN_0055b3f0` reads it (self gives 1;
  no node gives 0).
- **`FUN_0055b440`** sends the node's low +0xc byte through
  `FUN_0053ddc0`; `FUN_0055b4c0` sends the low 16 relation flags through
  `FUN_0053de20` (S→C 0x8c). Both are no-ops without a node.
- **`FUN_0055b540`** adds both directions, broadcasts party info, stores
  false in self's node for other and whether self has a party in the
  reverse node, sends those two +0xc values, then sends every node and its
  low 16 flags to self's client.
- **`FUN_0055b6c0(self ECX, other EDX)`** returns player data +0x160 when
  other is null; otherwise the pair node's +8 stamp, zero without a node.
  **`FUN_0055b720(self ECX, other EDX, stamp stack)`** stores the pair
  stamp when that node exists, then always writes `GetTickCount()` to
  self's player data +0x160 when self has player data.

The mask bits match the roster's own layout (party.md "The roster": 1
loot, 2 not heard, 4 squelched, 8 hostile), confirmed from the four C→S
0x5d handlers that use `FUN_0055b260`/`FUN_0055b300` with a literal mask:
`FUN_005a5750` (bit 1, loot; called from `FUN_005a57b0`, which hardcodes
mask 1 — so despite being a 4-argument "generic" looking wrapper, this
path only ever handles loot), `FUN_005a5840` (bit 2, not heard),
`FUN_005a58a0` (bit 4, squelched), `FUN_005a5e50` (bit 8, hostile — gated
on both players' level ≥ 9, `FUN_006253b0`, and on setting it, has extra
side effects: a 10 s re-declare cooldown via `FUN_0055b720` and a
corpse-drop check). `FUN_005a6080` / `FUN_005a60e0` set bit 8 one-way to
0 / 1 (no gate, no cooldown) and are what `FUN_00540320`
(PARTY_AddUnitToParty, above) calls twice, with the operands swapped, to
clear the hostile bit **both ways** between a new party member and each
existing one — matching that bullet's "PARTYSCREEN_ClearHostileRelation"
by behaviour, not by name (not confirmed as the game's own symbol).

d2d: `rules::PlayerRelations` ports the node layout, prepend/deduplicate,
remove, flag set/clear/test, the pair stamp used by hostility and the +0xc
state (`party_state`). The stock state-7 add gate and the +0xc packet
(0x8b) are not modelled there; the hosted World sends the states in its
View (`View::roster`). The S→C 0x8c / 0x8d
emission remains with the not-yet-ported hosted-client packet layer.
`tools/emu/player_relations.py` runs the six ported functions for real over
synthetic units, including allocation/free and packet boundaries, and
freezes the same operations for `tests/test_player_relations.cpp`.

## The player count — FUN_00535790

Players in the game (FUN_005538d0 over the player hash, game +0x1120,
skipping units with FUN_00639df0(unit, 7) set). `/players` (DAT_00883d70,
FUN_00535780) wins only when larger and only for game types (+0x6a) 1..3
(chat-commands.md "/players", with its oracle).
d2d: `Fight::game_players` (rules::game_players), the heroes or
`Fight::players_setting` when larger. During a split-level turn the heroes
are that level's, so `Fight::players_elsewhere` adds the other levels'
players (tests/game/test_split_players.cpp).

## Monster life and experience — FUN_00573930, FUN_00573cb0

FUN_00573930 (monster unit, type 1, its data at unit +0x14): unless the
data's byte +0x4c is set, n = FUN_00535790, life % = FUN_005738f0(n),
experience % = FUN_00573910(n); with +0x4c, n = 1 and no bonus.

- FUN_005738f0: n < 9 → table 0x6e1590, else (n - 2) x 50.
- FUN_00573910: n < 9 → table 0x6e15b4, else (n x 5 + 130) x 2.
- Both tables (read from game.exe's memory): 0, 0, 50, 100, 150, 200,
  250, 300, 350.

FUN_00573cb0 (0x573f83..0x573fdb): life = rand(max - min + 1) + min on
the unit seed (FUN_0045c3e0), then life + FUN_00483360(life, life %, 100),
at most 0x7fffff, x 256 into stats 7 and 6. Experience (stat 13) =
exp + FUN_00483360(exp, experience %, 100). Stat 100 is set to n.

FUN_00483360 is MulDiv truncated (plain integer division; 64-bit only
when the product would overflow).

The four other callers of FUN_00573930 (FUN_005e8810, FUN_005e9750,
FUN_005f0b00, FUN_005fc450) are AI thinks reading n; they don't rescale.
A monster keeps its stats when players join or leave.

Open: what sets monster data +0x4c. d2d's pets never take the bonus.

## NoDrop — FUN_0055a6d0, FUN_005408e0

n = nearby + (players - nearby) / 2 (drops.md "Rolling"): players is
FUN_00535790's; nearby is FUN_005408e0's count of the killer's party alive
on its level (FUN_005404f0), 1 without a party.

## Experience for a kill — FUN_0057e990

1. The killer resolved (FUN_0057e7b0): a pet's owner, a player as is.
2. The merc (FUN_00574ec0(7)) gets its own share: FUN_0057e480's award at
   the merc's level, 86/256 of it (to zero) when the blow wasn't the
   merc's; FUN_0057e860 adds twice that to its experience while it's under
   its owner's level and level 98 (FUN_00611830(0) - 1), then levels it up
   by Hireling.txt's (L+1)·L²·Exp/Lvl (FUN_00663790; FUN_00572840 the
   stats). d2d: rules::merc_kill_exp, Fight::merc_share.
3. No party (FUN_00554630 == 0xffff): the killer gets FUN_0057e480's
   award, added by FUN_0057e510. FUN_0057e480: 1 for a kill worth none, 0
   at MaxLvl (FUN_00611830); the level difference (FUN_0057e2f0, 256ths:
   the character 6..10+ above 207 / 159 / 110 / 61 / 13 at 0x6e1668, the
   monster 6..10+ above 225 / 174 / 92 / 38 / 5 at 0x6e1694, or clvl / mlvl
   from clvl 25); Experience.txt's ExpRatio for clvl >> the MaxLvl row's
   (FUN_0057e390, rules::exp_ratio_apply, checked against game.exe's own
   ratio and shift by tools/emu/xp_ratio.py); + stat 0x55 %
   (FUN_00483360, the truncating MulDiv with shortcuts: rules::scale); a
   merc's capped at its level's span / 64 (FUN_0057e3f0). d2d:
   rules::kill_award, its level-difference step checked against game.exe
   by tools/emu/kill_exp.py.
4. A party: FUN_0057e6c0.

### FUN_0057e510 — the award added

ESI the player (nothing for a null unit or one not of type 0), the stack
the game, the level before and the award, `RET 0xc`. new = stat 13 + the
award, a 32-bit add (`LEA EDI, [EAX + ECX]`, 0x57e533: past 2^32 it wraps),
lowered to `FUN_00611800(class, FUN_00611830(class) - 1)` (Experience.txt's
row MaxLvl - 1: 3520485254 for every class in 1.14d) when above it,
compared unsigned (`JBE`, 0x57e547). Stat 29 takes new - old (less than 0
when the old was already over the cap), stat 13 new (`FUN_00627260`); when
`FUN_00611860` (the level the new experience reaches) is not the level
before, `FUN_00570880` (full life, mana, stamina) and `FUN_005c0c30` (event
0xc) run. `FUN_00611830`, `FUN_00611800` and `FUN_00611860` read the
Experience table pointer at `0x96c8a8`; an out-of-range class uses class 0.
`FUN_00627260` updates the unit's base stat list and queues a changed stat
for a player. `FUN_00570880` also writes level, next experience, stat and
skill points, maximum life, mana and stamina, fills the three resources,
settles equipment, refreshes the unit and calls the game's level callback
at `DAT_00883d50 + 0x2c` when present. The event walk may invoke or unlink
matching event-0xc records from unit `+0x90`.

Callers are FUN_0057e6c0, FUN_0057e990 (kills), FUN_0057eab0 and
FUN_0057eb10. d2d: rules::exp_after_award, which rules::gain_exp adds with
(capped at exp_next[max_level - 1]); gain_exp keeps stat 29 and performs
the level-up with its own loop. The 20000-case tools/emu/exp_add.py
coverage run reports 0 instructions missed; fixture tests/exp_add_cases.inc.

### FUN_0057e6c0

FUN_005405a0 walks the killer's party members whose room is on the
killer's level, calling FUN_0057e5a0 on each:

- skipped when dead (FUN_005541b0: a player in mode 0 or 0x11);
- skipped when dx² + dy² > 0x1900 (unsigned), dx / dy the monster's
  subtile less the member's;
- an 8th member is a fatal error (message 0xf25).

It records each member and its character level and sums the levels.

- No member: nobody gets anything.
- One member: the killer gets the whole award (even when the member found
  isn't the killer).
- More: total = exp + ((n - 1) x exp x 0x59) / 256 (32-bit IMUL, the
  shift rounding toward zero); share = (float)(total / Σ levels) (FILD,
  FIDIV, FSTP float); each member gets _ftol(level x share) through
  FUN_0057e480 (its own level against the monster's) and FUN_0057e510.

## Gold picked up — FUN_00540900

Called from FUN_0055c850 when the gold has no player owner. Members =
the picker's party alive on its level (FUN_005404f0).

- Fewer than 2: the picker takes what their purse holds (FUN_00622e70:
  level x 10000); the rest stays on the ground. `FUN_00622e70` asks
  `FUN_00625480(unit, 12, 0)` and multiplies by 10000 in 32 bits (it wraps);
  `tools/emu/items_objects_helpers.py` runs it with the getter hooked
  (7 values, arguments asserted). Not compared with d2d.
- Otherwise share = gold / members; every other member alive on the level
  (mode not 0, not 0x11) gets min(share, room) (the split below), the rest
  coming back to the picker, who takes what fits; what doesn't stays.

### FUN_00540650 — the capped split (`unit_gold_pickup_share`)

The loop calls it once per other member at 0x540a9f: ECX = unit, EAX =
amount, and the two stack arguments are output dwords. It writes to out1
how much of the amount fits the purse — cap via `FUN_00622e70` (stat 12 x
10000, wrapping in 32 bits) minus current gold, stat 14 read through
`FUN_00625480(unit, 14, 0)` — and to out2 the rest; the caller adds out1 to
the unit's gold with `FUN_0053ff00` and keeps out2 for the next picker. The
same computation is also inlined twice inside `FUN_00540900` itself (before
the share division and after it). `tools/emu/unit_gold_pickup_share.py` runs
it with the stat getter hooked — arguments asserted, layer 0 only — over
scripted values including the wraps the unsigned compares admit (amount +
gold above 2^32, or a purse already above the cap); `--mutation-check`
plants model defects. d2d: `Loot::take` (items/loot.cpp) gives each member
`min(share, room)`, room being level x 10000 minus the gold held, at least 0,
and takes what it gave off the pile: the same split while the purse is at or
under its cap. Above the cap, game.exe's out1 goes negative where d2d's stays 0.

d2d: a player's own dropped gold is shared too (no owner is kept).


## The Party screen (UI 0x16)

UI 0x16, `.\UI\Party.cpp` (0x499e50..0x49c3d0). The key config's Party
Screen (`0x468960`, P by default) toggles it, in a multiplayer game only
(`FUN_0044db30`). It is a left-hand panel. d2d: `apps/d2d/party.{hpp,cpp}`;
the joined game's data and packets are in `netgame.cpp`. devctl `debug
party on` shows it with three sample players.

Layout came from running `FUN_0049a640` (it builds the rows) and
`FUN_0049c3d0` (it draws) in the emulator on a made-up roster, with the
drawing calls hooked.

### The roster

`DAT_007bb5c0` is a list (+0x80 next) of `{+0x10 unit id, +0x1c class,
+0x20 u16 level, +0x22 u16 party, +0x24 area, +0x30 relationship,
+0x66 name}`.

Relationship (S→C 0x8b) is 0 INVITE, 2 ACCEPT, 3 LEAVE and 4 asked, our
own invitation waiting. Flags between two players (S→C 0x8c, read by
`FUN_004dc440`) are 1 loot, 2 not heard, 4 squelched and 8 hostile.

Verified in the emulator (`tools/emu/roster_small.py`, 15 functions from game.exe 1.14d on random
rosters; the relation list `FUN_004dc320` / `004dc440` / `004dc3e0` and the lookups `FUN_004792e0` /
`0047a310` run as stock; the C->S 0x5d send, the redraws and the ignore-list singleton are hooked):

- `FUN_004792e0(id)` (EDX) returns the first record whose `+0x10` equals the id **or whose `+0x38` list
  (nodes of id, next) holds it**; -1 and an empty roster give 0. `FUN_00479320` is the same lookup for the local
  player (`FUN_00463dd0` +0xc, -1 without one) and is fatal (line 0x75) when it finds nothing.
- Record `+0x34` points at a cell holding the first relation node (`{id, mask, next}`). A relation
  query is `FUN_004dc440(mine, other, mask)`, 0 when `mine == other` or either record is missing.
  `FUN_00479d30` (custom call: EBX the record, DI the mask, EDI clobbered) adds the node when missing
  and then sets every mask bit when none of them is set, else clears them all (`neg`/`sbb`/`add 1` at `00479d80`; fatal line 0x463 on a null record).
- `FUN_00479e20` (squelch) toggles bit 4, sends C->S 0x5d with ECX 3 and the new bit-4 value (4 or 0, which
  `FUN_00478740` writes as 1 or 0), then calls the ignore-list object's slot 0 (add) when the bit is now set, else slot 1 (delete),
  with the record name `+0x66`. A null record does nothing.
- `FUN_00479fe0` (hostile): a null record does nothing; it proceeds only when bit 8 is already set or the
  record's level (`+0x20`, unsigned word) is at least 9. It toggles bit 8, sends 0x5d with ECX 4 and the
  new value, and if the bit is now set and the record's party `+0x22` is not 0xffff and equals the local
  record's, runs `FUN_00479f60` (own `+0x22` := 0xffff, `+0x30` := 1, two redraws; fatal 0x4ed without an own record). With no own record `FUN_00479fe0`
  is fatal 0x75 instead, from `FUN_00479320` called at `0047a04a` just before the party compare, so 0x4ed
  is not reached from it.
  Our own level 9 and the town are the callers' rule (`FUN_0049bb60`, `FUN_0049bdd0`); this function checks the other player's level only.
- All four boxes through their click (`FUN_0049b990`), down to the seven bytes `FUN_00478350` gets:
  `tools/emu/party_box_click.py` (5120 clicks, 13 model defects caught). d2d: `rules::party_box_click`,
  `tests/test_party_box_click.cpp` (512 cases). The LAN host does the leaving (`World::toggle_hostility`); joined to
  game.exe's, `NetGame::relation` takes our own record out as `FUN_00479f60` does (`tests/test_roster_click.cpp`).
- `FUN_0047a100(id, x, y)` stores `+0x28` / `+0x2c`; `FUN_0047a690(id, life)` stores DL zero-extended as a dword at `+0x14`
  (`movzx ecx, bl`; clears `+0x15..+0x17`; both do nothing for an unknown id); `FUN_0047a210(unit)` returns the record name for a player unit (type
  0, else fatal 0x5dc; null 0x5db), or the unit's player data pointer when it has no record (fatal 0x5e5 if that is null).
- `FUN_004795a0` (next), `FUN_004795c0` (name, fatal 0x174), `FUN_00479b90` (level), `FUN_00479ba0` (+0x1c),
  `FUN_0047a0c0` (id, -1 for null) and `FUN_0047a1e0` (+0x24).

`FUN_0049a640` makes a row for every other player, at most nine. The rows
sit at y 0x5a + 0x26·i (panel coordinates, +0x50 / +0x3c at 800×600).

### More roster functions (read from the disassembly, not run in the emulator)

Read from each function's asm: which registers carry the inputs, and the
branches. Only the callers that `game-calls.tsv` lists are named; "none" means
it has no row there. "Local" is the local player (`FUN_00463dd0`, `names.tsv`
`client_player`); its id is at `+0xc`, and `-1` stands in when there is none.
`mine` in a relation query is that id. `FUN_004dc440(ECX, EDX, mask)` is the
relation read from party.md, with ECX the first record's id and EDX the second.
Some callers pass the two ids the other way round: those rows say "swapped".
Rows run in address order. `FUN_00479c20` has since run in the emulator
(`tools/emu/roster_relation_1.py`); the other rows stay as read.

| Function | Operation | Callers |
|---|---|---|
| `FUN_00479b80` | ECX record: returns the dword at `+0x18`; null gives 0. `FUN_004796d0` sorts by this key | `FUN_00453b30`, `FUN_00453bb0` |
| `FUN_00479bb0` | ECX id: `mov edx, ecx` and `jmp FUN_004792e0`, so it is `roster_find` (the record whose `+0x10` or `+0x38` list holds the id) | `FUN_00453b30`, `FUN_00478d90`, `FUN_0049e8f0` |
| `FUN_00479c20` | ECX record: null gives 0. Else `FUN_004dc440(mine, record id, 1)`: the relation bit 1 (loot) from the local player to the record. **Verified**: `tools/emu/roster_relation_1.py` (1000 cases, 12 mutants) | `FUN_0049a090`, `FUN_0049b330`, `FUN_0049b990` |
| `FUN_00479c60` | as `FUN_00479c20` with mask 2 (not heard) | the same three |
| `FUN_00479ca0` | as `FUN_00479c20` with mask 4 (squelched) | the same three |
| `FUN_00479ce0` | ECX record: null gives 0; else 1 when the relation bit 8 (hostile) from the local player to the record is set | the same three |
| `FUN_00479d20` | ECX record: null gives 1; else the dword `+0x30` (the relationship of party.md) | `FUN_0049a090`, `FUN_0049bad0` |
| `FUN_00479da0` | ECX record: null does nothing. Else `FUN_00479d30` with EDI = 1 (toggles bit 1), then `FUN_004dc440` is read again and `FUN_00478740` sends C->S 0x5d: type byte 1, a flag byte (1 when the masked value is nonzero, else 0), the id dword. 7 bytes | `FUN_0049b990` |
| `FUN_00479de0` | as `FUN_00479da0` with EDI = 2 and type byte 2 (not heard) | `FUN_0049b990` |
| `FUN_00479fc0` | `call FUN_00479f60` (roster_leave_area: returns the local record, fatal 0x4ed without one), then `FUN_00478780` sends C->S 0x5e: type byte 9 and the record's id dword, 6 bytes | `FUN_0049bdd0` |
| `FUN_0047a0d0` | ECX id, EDX dword, stack word (`ret 4`): `roster_find`; when found, `+0x14` := EDX, `+0x24` := the word (the area of party.md), then `FUN_00479ab0` (the regroup pass below) and `FUN_0049a640` | none |
| `FUN_0047a120` | ECX record: 0 when null or `+0x22` is 0xffff. Else 1 when `FUN_00465400` of the local unit equals `+0x22`. With no local player `FUN_00465400` gets ECX 0; that is not traced | none |
| `FUN_0047a150` | ECX id: `roster_find`; returns the dword `+0x14`, or 0 when absent | `FUN_00493a00` |
| `FUN_0047a170` | ECX id: `roster_find`; absent gives 1. Else 1 when relation bit 4 (squelched) from the local player to the record is 0 | `FUN_0049f490` |
| `FUN_0047a1b0` | ECX record, EDX pointer, stack pointer (`ret 4`): `*EDX` := `+0x28`, `*stack` := `+0x2c`, the x and y that `FUN_0047a100` stores; null writes 0 to both | `FUN_0045ab60` |
| `FUN_0047a270` | ECX id, EDX, stack dword (`ret 4`): `roster_find`; `+0x3c` := EDX, `+0x40` := the stack dword. Checked by `tools/emu/party_roster_helpers.py --mutation-check` | `FUN_0045e9d0` |
| `FUN_0047a290` | ECX id: walks the roster list (`DAT_007bb5c0`) for the first record whose `+0x3c` or `+0x40` equals the id; returns record + 0x66 (the name), else 0 | `FUN_00454f30` |
| `FUN_0047a2c0` | ECX unit or null: the party word from `FUN_00465400(ECX)`; 0xffff gives 0. Else 1 when another roster record has the same `+0x22` and its `+0x10` is not the unit's `+0xc` (-1 for null) | `FUN_00493340` |
| `FUN_0047a370` | ECX id, EDX dword, stack word (`ret 4`): when `roster_find` finds the record: `FUN_004dc320(id, EDX)`, `FUN_004dc4c0(id, EDX, word)`, `FUN_0049a640`, then `FUN_00479230(id)` when EDX equals the local id. Checked by `tools/emu/party_roster_helpers.py --mutation-check` (the callees are hooked, not traced) | none |
| `FUN_0047a3d0` | ECX id, EDX dword: when `roster_find` finds nothing, allocates 0x84 bytes from pool `0x6d7268` (line 0x686, failure fatal 0x687), zeroes them, sets `+0x10` := id and links the record at the head of `DAT_007bb5c4`, the list `FUN_004792e0` does not scan. Then, unless EDX is already in the record's `+0x38` list, prepends an 8-byte node {id, next} (line 0x697, failure fatal 0x698) | none in `game-calls.tsv` |
| `FUN_0047a520` | ECX id A, EDX id B: 1 when both records exist, their `+0x22` are equal and it is not 0xffff | `FUN_00464f70`, `FUN_004c5910` |
| `FUN_0047a560` | no args: walks the roster list; 1 as soon as `FUN_004dc440(record id, local id, 8)` is nonzero (swapped) | `FUN_00496b10`, `FUN_00497c50`, `FUN_00497cf0` |
| `FUN_0047a5b0` | ECX record: 1 when the local player and the record exist and `FUN_004dc440(record id, local id, 8)` is nonzero (swapped) | `FUN_0049b030`, `FUN_0049c270` |
| `FUN_0047a5e0` | ECX record: as `FUN_0047a5b0`, with the order (local id, record id), mask 8 | `FUN_0049b030` |
| `FUN_0047a610` | ECX record: as `FUN_0047a5b0` with mask 1 (swapped) | `FUN_0049b030` |
| `FUN_0047a640` | ECX record: as `FUN_0047a5e0` with mask 1 | `FUN_0049b030` |
| `FUN_0047a670` | ECX record: null gives 1; a negative `+0x1c` (class) gives 1; classes 0, 1 and 6 give 0; any other class gives 1 | `FUN_0049b030` |

The five from `FUN_0047a5b0` to `FUN_0047a670` were run since, inside
`FUN_0049b030` (`tools/emu/party_name_hover.py`); d2d's answer to them is
`rules::party_hover` (`tests/test_party_hover.cpp`, 224 cases).

The send `FUN_00478740` takes ECX as the type byte, EDX as the id and a stack
word as the flag; `FUN_00478780` takes ECX and EDX alone and sends 0x5e. Both
are read here only as far as the packet bytes go (`FUN_00478350` is the
sender). Which server reply a 0x5e type 9 gets is not traced.

#### The party groups (the regroup pass `FUN_00479ab0`)

`FUN_00479ab0` (cited above in the names table) reads the local id, and the
party word of the local record when there is one (0xffff otherwise), then calls
in this order: `FUN_00479940`, `FUN_004799c0`, `FUN_004798c0` (DX = the party
word, EBX = the local id), `FUN_00479a00`, `FUN_004797c0`, and, only when the
party word is 0xffff, `FUN_00479a60` (ESI = the local id).

A group node is 0xc bytes from pool `0x6d7268` (line 0x1fc; the result is not
checked): `+0` the party word, `+4` the head of its record list, `+8` the next
group. `DAT_007bb5c8` heads the group chain. The record list uses the `+0x80`
link, the same as the roster list `DAT_007bb5c0`.

- `FUN_00479940` makes a group for each roster record whose party word has none
  yet (prepended), then `FUN_00479800` moves each roster record with that word
  into the group. It repeats until `DAT_007bb5c0` is empty.
- `FUN_00479800` (EDI = the group): moves each roster record whose `+0x22` equals
  the group's word to the front of the group's list, in scan order, so a group
  holds its records in the reverse of their list order. The sorts after it are
  insertions that put a tie after the records it ties with, so by the sort key
  (names are unique) records that tie trade places at each regroup.
- `FUN_004799c0` sorts each group's list. `FUN_0047a980` returns bit 1 of the byte
  at 0x712efc (not traced further). When it is set the list goes to `FUN_004796d0`
  (EAX = the head): an insertion sort by the signed dword `+0x18`, most first
  (each record goes before the first one it is greater than, `jg` at
  `004796fa`, else after the last, so a tie goes after the records it ties
  with), returning the head. The one store to `+0x18` in the roster code
  (`0x478000`..`0x47b000`, capstone) is `0x479b10` (not in Ghidra's function
  list; ECX id, DX a word): the record by `FUN_004792e0`,
  `+0x18` = the word sign-extended (`00479b1e`..`00479b40`), then the regroup
  `FUN_00479ab0` and `FUN_0049a640`. Its one caller (a scan of every `call` / `jmp` rel32) is the S->C 0x65 handler
  `0x45e6b0` (table row `0x71198c`, id 0x65 of `0x7114d0`): +1 the id, +5 the
  word. `FUN_00453b30` draws it as `%d` when the bit is set. The packet is the
  player kill count in other projects (not traced here). When it is 0 the list goes to `FUN_004795f0` (the head on the
  stack, `ret 4`): a stable insertion sort ascending by the string at `+0`, compared
  as an inlined strcmp of unsigned bytes (two per loop pass). `+0` is the player
  name: `FUN_004793c0`, which `FUN_0047a6f0` calls to fill a record, copies it
  there (and to `+0x66`, or `"%s {%s}"` with the account). Verified by
  `tools/emu/roster_record_fill.py`: the record also takes the six stack fields at
  `+0x10`/`+0x1c`/`+0x30` (dwords) and `+0x20`/`+0x22`/`+0x44` (words), the account
  string at `+0x46` and the seventh argument's string at `+0x4a`. 0x712efc is the u32
  game flags of S->C 0x01 (net-join.md); what bit 1 means is not traced. Then `FUN_00479860` sorts the group chain ascending by
  its word `+0`.
- `FUN_004798c0` moves the group whose word is DX to the front of the chain (0xffff
  does nothing), then moves the record with id EBX to the front of that group's list.
- `FUN_00479a00` sets `DAT_007bb5c0` to the group lists concatenated in chain
  order and clears each group's `+4`. It frees nothing.
- `FUN_004797c0` frees each group node to pool `0x6d7268` (line 0x22f, through
  `FUN_0040b3c0`) and sets `DAT_007bb5c8` to 0.
- `FUN_00479a60` (ESI = an id) moves each roster record with that `+0x10` that is not
  already the head to the front of `DAT_007bb5c0`.

When the regroup runs (every caller of `FUN_00479ab0`, and the packets that
reach them through the S->C table at 0x7114d0, 12-byte rows):

| Event | Function | What it does first |
|---|---|---|
| S->C 0x5b player joins (`0x45e4e0`, row `0x711914`) | `FUN_0047a6f0` (call at `0x45e525`) | a record not in the list (`FUN_00479360`) is taken from `DAT_007bb5c4` or made, filled (`FUN_004793c0`) and put at the head of `DAT_007bb5c0`; a known one is refilled where it is |
| S->C 0x5c player leaves (`0x45e530`, row `0x711920`) | `0x47a8b0` (not in Ghidra's function list; only jumps reach it) | the record unlinked and freed (none found: the regroup still runs) |
| S->C 0x65 sort key (`0x45e6b0`) | `0x479b10` | `+0x18` set, sign-extended (no record: nothing, `0x479b1c`) |
| S->C 0x75 party roster (`0x45e7e0`, row `0x711a4c`) | `FUN_0047a850` (call at `0x45e7f6`) | `+0x22`, `+0x20`, `+0x30` set, unless the id is in the record's `+0x38` list |
| S->C 0x7f party member, +1 nonzero (`0x45e990`) | `FUN_0047a0d0` | `+0x14`, `+0x24` set |
| S->C 0x8d assign party (`0x45ea90`, row `0x711b6c`) | `0x47a330` (likewise) | `+0x22` set (no record: nothing) |
| the party button | `FUN_00479eb0` | `+0x30` stepped, C->S 0x5e sent |
| LEAVE | `FUN_00479fc0` -> `FUN_00479f60` | our own `+0x22` = 0xffff, `+0x30` = 1 |

S->C 0x8b (`0x47a350`) sets `+0x30` and only redraws.

Oracle: `tools/emu/party_regroup.py` runs `FUN_00479ab0` and everything under
it (the local unit and the pool hooked) on generated rosters: up to 8
records with party words 0, 1, 2, 5, 0x7fff, 0x8000 and 0xffff, keys that
tie, names with bytes above 0x7f, the local record in the list, absent or no
local unit. `tests/test_party_order.cpp` gives `PartyPanel::regroup` the same
cases (fixture `party_regroup_cases.inc`, 2000; `gen 20000 3`: 20000 cases,
no difference):

```sh
cd tools/emu
uv run python party_regroup.py gen 20000 3 > cases.tsv
uv run python party_regroup.py game cases.tsv > g.txt
../../build/tests/test_party_order cases.tsv > d.txt && diff g.txt d.txt
uv run python party_regroup.py inc 2000 7 | diff - ../../tests/party_regroup_cases.inc
```

### Drawing

- `Menu\party`, four frames, as `NPCInv` is drawn.
- The player's own name is centred at 0x69, baseline 0x1f, in the
  current font. In a party, `Menu\partybuttons` sits at (0xe3, bottom
  0x23) with "LEAVE" (0x1038) centred on it in green.
- Each row is in font8 (`FUN_0049c270`). The colour is green (2) for our
  party, orange (8) for another party, red (1) when hostile, otherwise
  white:
  - the name at (0x24, y − 2), cut by `FUN_0049a2c0` (EDX the name,
    third argument the row in a party, `FUN_00479bc0` != -1 at 0x49c31f):
    0x60 px in a party, 0x88 in none. Under the limit it is kept; else
    letters go from its end while it measures the limit or more (the
    loop zeroes the 100-unit buffer from its end, 0x49a330), then "..."
    is appended unmeasured (0x49a379), so the result can pass the limit
    by the dots;
  - the class (0x103a.., druid 0x2771, assassin 0x2772) at (0x24, y + 12);
  - "Lvl: n" (0xd28 0xf9d 0xf9b, `FUN_0049c170`) at (0x10a, y + 12), n as
    `%2u`: a space before 1..9;
  - a party member's area at (0x7e, y + 12), cut by `FUN_0049a830` past
    0x8c px: the suffix is "...." (0x6da05c) with its fourth unit
    swapped for the area's last letter (0x49a8ce), so "..." and that
    letter; letters go from its end while it measures more than 0x8b
    less the suffix's width, then the suffix is appended: "Catacombs
    Lev...4".

  d2d: `client::cut_party_name` / `cut_party_area` (apps/d2d/panels/party_cut.hpp)
  match stock 1.14d on 2000 cases with a hooked font
  (`tools/emu/party_cut.py`, tests/test_party_cut.cpp).
- `FUN_0049a690`: the party button, `partybuttons` frame 0 at (0xbe, y),
  with INVITE / ACCEPT / LEAVE (0x1036..0x1038) centred on it. Then the
  `partyboxes`:
  - hostile at (0xe, y + 7): 4 off, 6 on;
  - loot at 0xf5: 0xc / 0xe;
  - hear at 0x10a: 0 / 2;
  - squelch at 0x11f: 8 / 10.

  The hostile box is washed red when it can't be used (0x49a78b): our
  own level under 9, the player out of town, or theirs under 9 while we
  aren't hostile to them.
- `FUN_0049a9b0`: `Menu\partybar` frames 0 / 1 at x 0xc / 0x10b between
  two parties.
- `buysellbtn` 10 / 11 at (0x116, bottom 0x1a5) closes the screen.
- Tooltips on a dark box (`FUN_0049af60`, `FUN_0049aaf0`), lines at
  baselines 0x32 and 0x41 (0x37 alone), each centred (`FUN_0049aaa0`).
  `FUN_0049abd0` gives LEAVE's (0x1018, at 0xd5) and the party
  button's (0xda) by its state: 0 0x1004, 2 0x1006, 4 0x1008, none for
  1 or 3. `FUN_0049b330` gives the boxes': hostile 0xa0 (0x6e for
  "Must be toggled in town"), loot 0xff, hear 0x114, squelch 0x128;
  texts 0x100a..0x101b.

### Clicks (FUN_0049bb60, FUN_0049bdd0)

- The party button runs `FUN_00479eb0`. State 0 → 4 sends C→S 0x5e 6
  (invite); 4 → 0 sends 7 (cancel); 2 → 1 sends 8 (accept); 3 → 1
  sends 9 (leave).
- A box (`FUN_0049b990`) flips its flag on our side (`FUN_00479d30`) and
  sends C→S 0x5d {type, on, player} (`FUN_00478740`). The type is the
  host's action, not the flag's bit: 1 loot (`FUN_00479da0`, hardcore
  only), 2 hear (`FUN_00479de0`), 3 squelch (`FUN_00479e20`), 4 hostile
  (`FUN_00479fe0`). The hostile box needs our own level 9 and a town, and
  their level 9 unless we're already hostile.
- LEAVE on top sends C→S 0x5e 9.

### d2d's ceilings

- Inside a group the rows come by name (`FUN_004795f0`); with bit 1 of the
  game flags set game.exe sorts by record `+0x18`, most first.
  `PartyPanel::regroup(by_sort_key)` does: NetGame keeps 0x65's word on the
  record it names (a player with no record drops it, as `FUN_004792e0`
  finding no record does) and 0x01's flags (`0x45c8b0` passes the u32 at
  +2 in ECX to `FUN_0047a9a0`), and sorts by the word when bit 1 is set
  (`d2gs::s2c::roster_key` / `roster_by_sort_key`). The rows come in the
  roster list's order: NetGame keeps the list (`NetGame::roster`, a
  `PartyRoster`: 0x5b puts a new record first, 0x5c takes one out) and
  regroups it at each event of the table above (`regroup_roster`,
  `PartyRoster::regroup`), so ties trade places as in game.exe. Its records
  are its own, apart from the world's units, as game.exe's are: S->C 0x0a
  (`FUN_0045cc10`, row `0x711548`) only unlinks and frees the unit
  (`FUN_00465e80`, `FUN_00465870`), so a player out of sight keeps its row
  until 0x5c. Not kept: a record's `+0x38` id list (0x75's skip and
  `FUN_004792e0`'s second match), its life (`+0x14`), 0x75's `+0x30`.
- Area names come from 0x7f's level id.
- A party member's life bar (`FUN_0049a460`) isn't drawn.
- Squelch (`FUN_00479e20`) also puts the player's name on the ignore list
  (chat-ignorelist.md; slot 0, `FUN_00610eb0`, kept in the `ignorelist`
  file unless "Persistent Ignore" is off), in TCP/IP games too:
  `FUN_0049f490` drops chat by that name, so a squelched player who leaves
  and joins again stays silenced. Their new record
  has no flags (`FUN_0047a6f0` doesn't ask the list), so the button starts
  off. d2d as a game.exe host's client does the same
  (`rules::IgnoreList`, `NetGame::ignored`, the file beside `d2d.cfg`; it has
  no "Persistent Ignore" setting). In a d2d LAN game each screen keeps the
  same file (`ClientSession::lan_ignored`, `session/lan_ignore.hpp`,
  `test_lan_ignore`): the host drops lines by the flag, which goes with the
  player, and the screen drops a listed name's chat after a rejoin. With
  `--no-save` that list is in memory only.
- The tooltip box's size is d2d's.

### Roster functions d2d has no caller for

What game.exe uses the rest for, and what d2d has there instead.

| Function | game.exe's use | d2d |
|---|---|---|
| `FUN_0047a100`, `FUN_0047a1b0` | S->C 0x90 stores a party member's place; `FUN_0045ab60` marks a member out of sight on the automap while in our act | NetGame drops 0x90, and `View::RosterRow` has no place, so only players in sight are marked |
| `FUN_0047a170` | `FUN_0049f490` drops a line from a squelched player (0x26) | a LAN host sends them none (`World::hand_out_announced`), as game.exe's own host (`FUN_0054a470`); the screen tests the ignore list alone |
| `FUN_0047a210`, `FUN_0047a6b0` | another player's name and life (0 for ourselves, else life * 128 / 100) for the label `FUN_00452af0` / `FUN_00452c70` draws under the cursor | the name on a plain box: no life bar, no hostile colour |
| `FUN_0047a270`, `FUN_0047a290` | S->C 0x82 stores a player's two portal ids; `FUN_00454f30` puts the owner's name on a town portal's label in a multiplayer game | `View::Portal` has no owner; NetGame reads 0x82 for our own portal only |
| `FUN_0047a370` | S->C 0x8c: one player's relation to another, then the redraw and `FUN_00479230`'s recolour of that player's pets | NetGame stores the word |
| `FUN_0047a3d0` | S->C 0x8e: a corpse's id on its owner's record | NetGame keeps our own corpses only |
| `FUN_0047a4f0` | may this corpse be looted: ours, or its owner's loot box is on toward us (`FUN_00465c60` the hover, `FUN_00481400` the click) | only our own corpses are shown, so nobody else's can be looted |

## The hostile button on the host — FUN_005a5e50

C->S 0x5d (`FUN_0054c2a0`): byte 1 the action (above 10 returns 2), byte 2 `on`,
bytes 3..6 the other player's id; `FUN_005a6000` looks the other unit up
(`FUN_00552f60`) and calls entry 4 of its table (0x6e2218) as
`FUN_005a5e50(game ECX, declarer EDX, other stack, on stack, &out stack)`.
`*out != 0` makes `FUN_005a6000` return 3 (a bad packet). Read in game.exe
(oracle `tools/emu/hostile_toggle.py`, port `rules::hostile_toggle`, test
`tests/test_hostile_toggle.cpp`):

1. **Violation (`*out = 1`)**: the declarer has no room (`FUN_00620bb0`), or the
   room is not in a town (`FUN_0061ab00` = room +0x10 -> +0x58 -> +0x1d0 level id,
   `FUN_006426a0`: levels 1, 0x28, 0x4b, 0x67, 0x6d), or either unit's level
   (stat 0xc, `FUN_006253b0`) is under 9. Only the declarer's room is tested.
2. `FUN_0055b140` adds a relation node each way (none when either unit has
   state 7; `FUN_0055b110` is the duplicate lookup).
3. `FUN_0055b300(declarer, other, 8)` is compared whole with `on`: equal (0 with
   0, or an `on` of 8) resends both flags (`FUN_0055b4c0` twice, S->C 0x8c) and ends.
4. Not hostile and the other's level (`FUN_00625480`) under 9: ends, nothing.
5. `on == 0`: `FUN_005a6080` clears flag 8 on the declarer's node (one way), S->C
   0x5a type 4 to the other's client (`FUN_005531c0`, `FUN_005a5690`).
6. `on != 0`: the pair stamp (`FUN_0055b6c0`, node +8) above GetTickCount (unsigned):
   voice event 0x13 for the declarer (`FUN_00553380`), S->C 0x5a (0x10, `FUN_00566d90`),
   flags resent.
7. Else `FUN_0055b720` sets the node's stamp to now + 60000 and player data +0x160 to
   now (the waypoint's 10 s window, waypoint.md). `FUN_005a5dc0` takes the
   declarer in EAX and other in EDI. If the other has no party, it sets bit 8
   declarer→other then other→declarer and sends S→C 0x5a type 3. Otherwise,
   when the declarer is level 9+, it walks the other's party; `FUN_005a5d50`
   skips the declarer and members below level 9, and for each remaining member
   sets declarer→member then member→declarer, followed by type 3.
   `FUN_00535430` closes the declarer's old town-portal pair: the player-data
   +0x48 unit must resolve to class 0x3b; both ends receive room event 2 and are
   freed (collision.md "Town Portal"). Finally, if declarer and other have the
   same non-ffff party id, `FUN_005a5d20` walks that party with
   `FUN_005a5c70` (type 9 to every member other than declarer), then
   `FUN_005407a0` removes the declarer and disbands a party left below two.

`tools/emu/hostile_party.py` runs all three party functions for real and
checks the directions, party walks, level gate and removal. d2d's
`World::toggle_hostility` ports the relation, stamp, portal, party and
cooldown data effects; `rules::hostile_toggle` supplies branches 1 and 3..7.
On cooldown (`kCoolingDown`), `World::toggle_hostility` cues the declarer's
`impossible` class voice (`Fight::impossible`, event `0x13` at `0x5a5f2c`)
and queues `ev::Message::hostile_cooldown` (S→C `0x5a 0x10` at `0x5a5f37`,
colour 0, string `0x2a38` in `ClientSession::handle`); `tools/emu/hostile_toggle.py`
runs `FUN_00566d90` for real and checks both calls on every cooldown case,
and `tests/game/test_hostility_world.cpp` checks d2d's voice cue, notice and
wire round-trip. Not ported: the state-7 add gate, and the raw S→C 0x8c / 0x8d
packets. The notices are sent as party lines (type 3 to each one made hostile,
`FUN_005a5dc0` at `0x5a5e0a`, `FUN_005a5d50` at `0x5a5d9f`; type 4 to the
other when cleared) and `ev::Message::hostile_cooldown` (0x5a 0x10). A d2d LAN
game sends the click as `cmd::PartyScreen` (below).

## The party buttons on the host

C→S 0x5d (`FUN_0054c2a0`, size 7: action, `on`, player) and 0x5e
(`FUN_0054c300`, size 6: action, player; `on` passed as 0) both refuse when
bit 16 of game `+0x1d28`'s `+8` is set (`FUN_0053fd10`; not traced further)
or the action is above 10, then call `FUN_005a6000`: the other player
(`FUN_00552f60`), then entry `action` of the table at `0x6e2218` as
`(game ECX, actor EDX, other, on, &out)`. Its entries, read from memory:
0 none, 1 `FUN_005a57b0` loot, 2 `FUN_005a5840` hear, 3 `FUN_005a58a0`
squelch, 4 `FUN_005a5e50` hostile (above), 5 none, 6 `FUN_005a5be0`
invite, 7 `FUN_005a5b30` cancel, 8 `FUN_005a5a30` accept, 9
`FUN_005a5d20` leave. Slot 10 holds a string's bytes, not a pointer. Each
handler first adds a relation node each way (`FUN_0055b140`) and ends by
resending both +0xc states (`FUN_0055b440`, S→C 0x8b). Read from the
disassembly; a "state" is node +0xc as one side sees the other.

- **Invite** (`FUN_005a5be0`): when the actor's state toward the other is
  0, it becomes 4 and the other's toward the actor 2; the other is told
  (type 5). Otherwise nothing.
- **Cancel** (`FUN_005a5b30`): when the actor's state is 4, the actor's
  becomes 1 if the other is in a party, else 0, and the other's the same by
  the actor's party; the other is told (type 6).
- **Accept** (`FUN_005a5a30`, the actor taking the other's invitation):
  only from state 2. The inviter's party is read first; with none, a new
  party (`FUN_00540100`), the inviter added (`FUN_00540320`), then the
  actor, then `FUN_0055b650` for the inviter; else the actor is added to
  it. Then `FUN_0055b650` for the actor, the actor told (type 8, naming the
  inviter), and `FUN_005538d0` runs `FUN_005a5970` for every player with
  {inviter, accepter, party} (a struct in the caller's frame).
- `FUN_0055b650` (one who just joined): each of their nodes in state 2
  whose other still exists becomes 1 if that other is in a party, else 0.
- `FUN_005a5970` (each player P): nodes each way with both, then
  `FUN_005a5900` (ESI P, EDI the joined one) for the inviter and the
  accepter; a member of the party other than the accepter is told (type 7,
  naming the accepter). `FUN_005a5900` skips P itself. P in no party: if
  the joined one's state toward P is 4, P's toward them becomes 2;
  otherwise theirs toward P 0 and P's toward them 1. P in a party: both 1.
- **Leave** (`FUN_005a5d20`): the actor's party walked (`FUN_00540510` with
  `FUN_005a5c70`: type 9 to each member but the actor), then
  `FUN_005407a0`.
- `FUN_005407a0` (above) runs `FUN_005a5cb0` for every player through
  `FUN_005a5ff0`, after the member is unlinked: for each other P, P's state
  toward the one removed becomes 0, and theirs toward P 1 if P is in a
  party, else 0. A party left under two: `FUN_00540220` unlinks it, then
  `FUN_00540180` does the same for its last member.
- `FUN_005400b0` (a new party's id): the counter, at least 3, raised past
  any id a party has (16 bits, back to 3 on a wrap), then the counter is
  left one past it.
- **Hear, squelch** (`FUN_005a5840`, `FUN_005a58a0`): when the actor's
  masked flag toward the other (`FUN_0055b300`) isn't `on`, `FUN_0055b260`
  sets it (`on` nonzero) or clears it. Both 0x75s are resent
  (`FUN_0053da90`).
- **Loot** (`FUN_005a57b0`): only when the actor's client `+0xa` has bit 4
  (`FUN_00538670`; the save's status word, net-join.md: hardcore); then
  `FUN_005a5750` as above with mask 1, and the other is told: type 1 on, 10
  off, or 2 / 11 when the actor's class (unit `+4`) is 0, 1 or 6.
- The party line (`FUN_005a5690`: S→C 0x5a event 7, `+3` the player named,
  `+7` the type) carries a colour byte by type (its jump table `0x5a5720`):
  1, 2 → 4; 3 → 8; 4 → 0; 5, 7, 8 → 2; 6, 9, 10, 11 → 9; else 3.
- A player leaving the game (`FUN_00555600`, type 0): their portal closed,
  `FUN_005407a0`, and `FUN_005349d0`, whose `FUN_0055b790` runs
  `FUN_0055b1e0` (through `FUN_0055b780`) for every player, removing each
  one's node toward them, then frees their own list.
- Baal's death (`LAB_0058dd90`): each player with quest 0x28's bit 13
  brings their party in Act 5 (`FUN_00540510` with `FUN_0058dc60`).

d2d: `World::party_action` (world/party.cpp) for entries 1..4 and 6..9,
`World::party_remove`, `World::leave`; the client's click is
`cmd::PartyScreen` (protocol.hpp, sent as 0x5d or 0x5e), the states and
flags go back in `View::roster`, the lines as `ev::Message::party`.
`tools/emu/party_buttons.py` runs the handlers, `FUN_005a5970`,
`FUN_005a5900`, `FUN_005a5cb0`, `FUN_0055b650` and the relation list for
real over four players and checks the states, party ids, flags and lines
that `tests/game/test_lan_party.cpp` checks (the removal and the disband
are the oracle's own walk of `FUN_005407a0` as read above). Rewards follow
the party: the experience share (`FUN_0057e990` through `FUN_005405a0`),
NoDrop's count, the gold split (`FUN_00540900`) and the quests' party
passes (`FUN_00540510`). A d2d join puts a joiner in the first player's
party (deviations.md 7). Not ported: the 0x75 / 0x8d / 0x7f packets
themselves (the View carries what they say), the state-7 gates, and the
walk's order (game.exe's player hash, here join order), which orders only
the lines.

### The one-way hostile stamp itself: `FUN_005a60e0` (batch 31)

`tools/emu/party_add_and_set_hostile.py` verifies this function against
game.exe with both internals hooked as recorders. It takes the self unit in
ECX, the other unit in EDX and one stack pointer X; `ret 4`, no return value.
It adds the pair with `FUN_0055b140` (the registers preserved, X on the
stack), then stamps the hostile bit: `FUN_0055b260` with the same registers
and the stack words X, 8 (mask), 1 (on). The roster paragraph above already
describes it as the one-way setter; this is its body.

The stock guard aborts when the other unit is null or its first dword is
nonzero (assert id 0x24, message at `0x6cc837`, exit with -1). The oracle
runs those two paths under hooks on the error/exit calls, observing each
abort as an event instead of letting it end the run. Callers (XrefsTo):
`d2d_party_hostile_check` twice per unit pair at `0x5a5de0` and `0x5a5dea`,
with the operands swapped between the two calls, and `FUN_005a5d50` twice
likewise.

Re-check: `python3 tools/ghidra/fn.py 005a60e0`; disassemble `005a60e0`..
`005a612a`; oracle with
`cd tools/emu && .venv/bin/python party_add_and_set_hostile.py --exe <game.exe> --mutation-check`.
