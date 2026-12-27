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
