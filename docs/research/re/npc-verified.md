# UNIT\SUNITNPC.CPP: town NPC functions checked against game.exe

Functions d2d had ported with no oracle (issue #1271), run in tools/emu on
game.exe 1.14d and, where d2d has a function to call, diffed with it. Each
section names its oracle and what the check does not cover. The behaviour
itself is in store.md, hireling.md, npc-menu.md, combat.md and
quests-act1.md. FUN_00579430 (the trade's restock) was already checked by
`tools/emu/npc_trade_repair.py`.

## Cain's identify (FUN_00578460)

In order: the guid's unit must be the one the player talks to (else 0x2a
code 9); its class one of 244..246, 265, 520 (else no reply); FUN_0062a530
must count something unidentified (else 9). With neither of quest 4's bits 0
and 1, FUN_00576d90 takes 100 gold an item, carried then stashed, or nothing
(code 0xc). Then every unidentified item stored on page 0 or 3, or worn, is
identified, and the code is 3.

Checked: `tools/emu/npc_identify.py` (FUN_0062a530 and FUN_00576d90 run for
real) and d2d's `cmd::Identify` (`tests/game/test_npc_identify.cpp`): 20000
cases with the talked NPC a Cain agree on the items identified, the gold and
the stash. Not covered: FUN_00562590 itself, the walk's order, the talk and
class gates on d2d's side (it has none: its client only offers identify on
Cain's menu).

**Differs, not fixed** (`components/game/world/commands.cpp` is held by an
open pull request): short of gold, game.exe answers S->C 0x2a code 0xc; d2d's
`cmd::Identify` returns with no event, so nothing is said. In that
`if (!d2d::rules::pay(...))`, push
`ev::TradeResult{ d2d::rules::Trade::no_gold, actor->talking[0] }` when
`talking[0] >= 0` (`ClientSession::trade_result` shows the refusal box).
The client's handling of 0xc for identify was not traced here.

## A dead merc's resurrection (FUN_00579c00)

The NPC must be the one talked to and class 150, 198, 252, 367 or 515, and
FUN_00574ec0(7, 1) must find a merc, else code 9. The price is
level^2 / 2 * 15, 50000 at most (FUN_006637b0); short of it, 0xc. Else the
dead flag (+0xc4 bit 0x10000) is cleared, the merc set standing at full life
and put by the player (FUN_00579aa0), code 5.

Checked: `tools/emu/npc_resurrect.py` and `rules::kMercNpcs` with
`rules::resurrect_merc` (`tests/test_npc_resurrect.cpp`): 20000 cases agree.
FUN_00579c00 never reads the dead flag, so it also raises (and charges for) a
live merc; d2d refuses one. No stock client offers that, so it is left. Not
covered: FUN_00579aa0's placement and state clearing, a merc in another act
(FUN_00574ec0 is hooked), the classic game's refusal (FUN_0054bc00).

## A quest's free mercenary (FUN_00579180)

Two callers: Kashya's A1Q2 (0x590af6) and Asheara's Blade of the Old Religion
(FUN_005b9240, 0x5b94ce). With no record or list, nothing. In the expansion a
merc, alive or dead, means none is given (only FUN_00577010 runs); a classic
game refuses only a live one. Else the first entry offered and not hired is
marked hired, sent off the list (0x50 subtype 2), spawned at radius 4, 6 or
12 and bound (FUN_00573270); with no room the function returns, the entry
spent. Then FUN_00577010.

Checked: `tools/emu/npc_free_merc.py` (both classes) and `World::kashya_merc`
(`tests/game/test_npc_free_merc.cpp`): 20000 cases agree on the entry taken.
Not covered: FUN_00573270's merc, a spawn with no room (d2d always places),
d2d rerolling a list this emptied only at its next use (game.exe draws the
new names and picks at once).

**Differs, not fixed** (`components/game/world/quests/act3.cpp` is held):
Asheara's reward has no "already has a merc" test. d2d's `blade_heard.merc`
branch in `World::act3_said` replaces the player's mercenary (checked by
running `act3_said(252, 589)` with a live merc: its seed, type and experience
became the offer's). It needs `World::kashya_merc`'s guard:

```cpp
const auto& header = actor->character.header;
if (blade_heard.merc && !(header.merc_seed && (actor->character.expansion || !header.merc_dead))) {
```

## The hire list (FUN_00576770, FUN_00577010)

FUN_00576770 acts for classes 150, 198, 252 and 515: packet 0x4f, the roll
(FUN_00576070) while the record's +0x21 is clear, then a 0x4e {u16 name id,
u32 seed} for each entry offered and not hired. FUN_00577010 frees the list,
clears +0x21 and rolls again once no such entry is left.

Checked: `tools/emu/npc_hire_list.py` and `World::hire_offers` /
`World::hire_list` (`tests/game/test_npc_hire_list.cpp`): 20000 lists agree
on the entries listed and on rerolling. d2d's class list (`World::tick`'s
talk) was read, not run. Not covered: the roll (`tools/emu/hire.py`).

## A healer on a pet (FUN_00578ca0, FUN_00578c20)

Life below the maximum (signed) is set to it and sets the caller's flag.
FUN_00578c20 walks every state (count at DataTables+0xc4): on, flagged by
FUN_0063a460 and with a stat list, the list is removed and counts. Then
poison (state 2) and freeze (state 1) the same. Unlike the well
(FUN_005856a0), each removal sets the flag.

Checked: `tools/emu/npc_heal_pet.py`, game.exe only. d2d's pet half is
`Fight::cure`, changed by the open PR #1329, so it was not compared here; the
player's half is `tools/emu/healer_refill.py`. Not covered: which states
States.txt flags, the list removal itself, which units FUN_00574de0 walks.

## A trade or gamble opening (FUN_00578b30, FUN_00578ae0)

With no NPC or record, nothing. Gamble: only with record +0xc set, the
player's proxy +4 = 1, then FUN_00578ae0, which rolls (FUN_00578790) unless a
node of the record's list +8 holds the player's guid. Trade: only with record
+0x23 set, proxy +4 = 0; the stock fills while +0x20 is clear; while +0x21 is
clear the four hire classes roll their list, and +0x21 is set for every
class.

Checked: `tools/emu/npc_trade_open.py`, game.exe only. d2d's side is
`World::deal` (`stocks`, `kept_gambles`; `tests/game/test_game.cpp` has the
kept list), read, not run against these cases. Not covered: what sets record
+0xc and +0x23, the fill and the rolls.

## Three small gates (FUN_00578640, FUN_00579130, FUN_005773d0)

- FUN_00578640 identifies only the item the player data's +0x6c remembers,
  when it exists and is still unidentified.
- FUN_00579130 resets the talker (+0x64 = -1, +0x68 = 6, +0x6c = 0), then
  unlinks it (FUN_00572e00) from the list at monster data +0x30, or passes
  none for a null unit, a non-monster or no monster data.
- FUN_005773d0 moves the pets to the player's spot (FUN_005754b0) only with a
  live merc (FUN_00574ec0(7, 0)): unit types 2, 4 and 5 give +0xc / +0x10 of
  the path, the rest the path getters, 0, 0 with no path.

Checked: `tools/emu/npc_gates.py`, game.exe only. d2d identifies a gambled
item as it is bought (`rules::store_gamble`) and has no counterpart call for
the other two. Not covered: FUN_005754b0, FUN_00572e00 and FUN_00562590.
