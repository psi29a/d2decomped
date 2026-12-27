# Party roster queries, clicks and portraits, checked (1.14d game.exe)

Upstream issue #1271's GAME\Roster.cpp functions that no oracle had run.
`tools/emu/roster_queries.py` runs each on random rosters against a model
(`--mutation-check`); `tests/test_roster_queries.cpp` holds d2d to the frozen
clicks and portraits. The record's fields and the roster's events are in
party.md "The roster" and "The party groups".

| Function | What it does | d2d |
|---|---|---|
| `FUN_00479b80` | ECX record: `+0x18`, null 0 | the record's `sort_key` |
| `FUN_00479bb0` | ECX id: the lookup `FUN_004792e0` (by `+0x10` or the `+0x38` list; -1 none) | `PartyRoster::find`; no `+0x38` list |
| `FUN_00479bc0` | ECX record: its party word `+0x22` when at least two records in the list carry it, else 0xffff (null too) | no callable; `party != 0xffff` (see below) |
| `FUN_00479c00` | ECX **unit**: the party word of the record of unit `+0xc`; 0xffff without one | the record's `party` |
| `FUN_00479c20`, `c60`, `ca0` | ECX record: our relation toward it, masked 1 / 2 / 4; null or our own 0 | `row.flags & mask` in panels/party.cpp (read, not run) |
| `FUN_00479ce0` | the same for 8, as 1 / 0 | the same |
| `FUN_00479d20` | ECX record: `+0x30`, null 1 | the record's `relation` |
| `FUN_00479eb0` | the party button, below | `NetGame::party_button` |
| `FUN_00479fc0` | LEAVE: `FUN_00479f60` on our record, then C->S 0x5e 9 with its id; fatal 0x4ed without a record | `NetGame::leave_party`: the same bytes |
| `FUN_0047a0d0` | S->C 0x7f: a known record takes `+0x14` := the life % and `+0x24` := the area, then the regroup and redraw | `PartyRoster::member_heard` |
| `FUN_0047a150` | ECX id: `+0x14`, 0 without a record | the record's `life` |

The party button by the record's `+0x30`: 0 -> 4 and sends 6; 4 -> 0, 7;
2 -> 1, 8; 3 -> 1, 9; 1 is fatal (line 0x4c7; no button is drawn there).
Above 4 the state stays and the action sent is 0 (`ECX` is what the null test
at `0x479eb2` cleared). The jump table is at `0x479f48`. d2d's states 0, 2, 3
and 4 send and guess the same (read in netgame.cpp, only the packet bytes are
tested); its state 1 would send 9, and no click reaches it.

`FUN_00479da0` and `FUN_00479de0` (the loot and hear boxes) are not here: the
party box click work covers them.

## Party portraits read the roster

`FUN_00493b50` walks the roster list from 0x7bb5c0 and draws every record but
ours whose `FUN_00479bc0` equals our unit's `FUN_00465400`: the class's icon
(`+0x1c`, 0..6), the name, and `FUN_00493a00`'s bar from `+0x14`
(`FUN_0047a150`): life % capped at 100, green, under 50 yellow, under 25 red,
and **no bar at 0**. Nothing asks whether the player's unit exists, so a
member out of sight keeps the portrait. d2d walked the world's units, which
S->C 0x0a removes, so that portrait vanished; it now draws
`PartyRoster::portraits`, in the roster's order.

A player's S->C 0x0d stop writes the same `+0x14` (`0x45ccc0`, when `+1` is 0:
`FUN_0047a690` with the byte at `+0xc`, stored as it is, so the bar shows that
byte capped at 100 until the next 0x7f; 0 takes the bar away).
`PartyRoster::life_heard`; its store is `tools/emu/roster_small.py`'s.

## The word held by one record

`FUN_00479bc0` calls a party of one no party: white name, the long name cut,
no LEAVE. d2d tests the word alone. The host disbands a party left below two
(`FUN_005407a0`), so a lone word should not last past its 0x8d packets (not
observed live); not changed.

## d2d's own LAN games: the automap (not ported)

`ClientSession::automap_frame` (apps/d2d/session/view.cpp) starts
`same_party = !net_game`, so in a d2d LAN game (`lan_game()`, no `net_game`)
every other player is marked as in our party: hostile and unpartied players
show green, wherever they are. The View already carries the party
(`View::party`, `View::roster[].party`, sent by replication.cpp), and
input.cpp reads them this way. A fix, in `automap_frame`:

- for another player, when `lan_game()`: find `other.id` in `view.roster`;
  `same_party = view.party >= 0 && row != end && row->party == view.party`
  (`same_party` starts as `!net_game && !lan_game()`, so couch co-op stays);
- with Party on, mark a `view.party_pets` entry only if, in a LAN game, its
  `owner`'s roster row has `view.party` (the list holds every other player's
  pets, partied or not).

Not written here: an open pull request changes lines next to both.

## Not covered

party.md "d2d's ceilings" still lists the record's life (`+0x14`) as not kept;
it is now. It sits beside lines an open pull request rewrites, so take
"its life (`+0x14`), " out of that sentence after it merges.

The wiring in netgame.cpp and session/draw.cpp (compiled, not tested). The drawing itself (icons, fonts), the `+0x38` id list in d2d, and
`FUN_0047a690`'s second caller (`0x45f120`).
