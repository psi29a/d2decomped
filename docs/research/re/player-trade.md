# A trade between two players (PLAYER/PlrTrade.cpp)

Read in game.exe 1.14d's disassembly and decompile, 2026-12-31. The exchange
itself (`FUN_00567c70`: gold, room, the pickup gates) is inventory.md "Player
trade acceptance"; the refusal is trade-undo-both.md; the packets are
net-packets.md. d2d: `components/game/world/player_trade.cpp`, on
`Player::trade` (`components/game/world_trade.hpp`).

## Each player's part

Player data (`FUN_006221a0`): `+0x50` the state, `+0x54` the tick of the last
"busy" line, `+0x58` the tick the last trade ended, `+0x5c` the backup (`+0`
its size, `+4` the items as saved, `+8` a chain of id pairs, `+0xc` the gold
offered, `+0x10` the purse as the window opened, `+0x14` when Accept comes
back). The unit's `+0x64` holds the other's id and `+0x68` the kind, 0.

| State | Meaning | d2d |
|---|---|---|
| 0 | none | `none` |
| 1, 2 | asked; was asked | `asking`, `asked` |
| 3 | the window is open | `open` |
| 4 | accepted | `accepted` |
| 5 to 0x10 | on the way to 3 or 0 by event 0xd (`FUN_005689d0`), a frame or a few at a time | the state they end in, at once |

The items offered are on inventory page 2 of their owner; page 1 has a copy of
the other's (`FUN_00568770`). d2d keeps the first (panel 3, page + 1) and
sends the second in the View (`View::trade`).

## The steps

| What | game.exe | S->C |
|---|---|---|
| Click on a player (C->S 0x13, unit type 0) | `FUN_00548b00` case 0: within 0x33 subtiles, else nothing; over 8 they walk up first (`FUN_00548a50`); then `FUN_00566e60` | |
| Ask | `FUN_00566e60`: a busy asker does nothing. The target busy: line 8. The target's last trade under 5 s ago: line 9; the asker's: line 9 with no name. Lines at most once in 1000 ms. Both must be in a town | 0x77 0 to the asker, 1 to the asked |
| Answer yes (0x4f 3) | Only the asked one (state 2, the other in 1), else the trade ends. Both backups are made (`FUN_00566b30`) | 0x77 6, 0x78 to both |
| Cancel or no (0x4f 2) | `FUN_005679e0`, both backups put back (`FUN_005678f0`), and neither trades for 5 s | 0x77 9 or 0xc |
| An item put on page 2 | `FUN_00568770`: a copy for the other. If either had accepted, both accepts are back (`FUN_00567020`) | 0x77 6 |
| An item lifted, anywhere | `FUN_00567620` through `FUN_00535610`: refused to one who has accepted; the Cube with items in it refused (line 0xa); a quest item the other carries refused. Both states go through 7 to 3, refused or not | 0x77 6 to both |
| An item out of page 2 | `FUN_00567400`: Accept is off for 10000 ms, both sides | 0x77 0xe, then 0xf |
| Gold (0x4f 8) | More than the purse ends the trade. Else cut to what the other's level holds (level x 10000 less their purse) | 0x79 to both |
| Accept (0x4f 4) | State 3 and no item in hand. The second one runs `FUN_00567c70`, itself first | 0x77 5 to the other |
| Take back (0x4f 7) | Both 4s to 3 | 0x77 6 |
| Refused | `FUN_00567b00`: both backups put back, both golds 0, the window stays | 0x79 0, 0x77 6; for room or the gold cap 0x77 9 (own voice) and 0xa (the other's) |
| A death, or leaving the game | `FUN_00568640` | 0x77 0xc to the other |

`FUN_005678a0` refuses, while trading: a drop (`FUN_0054ab40`), gold dropped
(`FUN_0054c800`), the merc's items (`FUN_0054d430`), an object's panel
(`FUN_0054c380`), an item used (`FUN_0055e170`), identified (`FUN_00561ed0`)
or drunk from the belt (`FUN_00562390`), a scroll or tome's skill
(`FUN_005be230`), a filler (`FUN_0054b650`) and a Cube that isn't in the bags
(`FUN_005628c0`). `FUN_00567840` keeps the worn belt on while it holds
anything. A save made mid-trade writes the backup (`FUN_00531bb0` ->
`FUN_005675e0`): what each had before. Two quest steps that take a party
member's items leave one who trades theirs, by the same test: the Horadric
Staff placed (`FUN_0059dbd0`) and the compelling orb broken (`FUN_005bb850`,
unless their quest was done already). The Hellforge's (`FUN_005b5b00`) doesn't
ask.

A charged item's skill isn't refused: `FUN_005678a0` has no caller on its way
(`FUN_00549ad0`, and the charge spent by `FUN_0056bec0` on the live item). A
trade that ends early reads the items back as they were saved, so the charge
comes back (bugs.md 175; d2d does the same).

The lines are S->C 0x5a's events (`FUN_00566d90`, colour 0; the client's
`FUN_0049eb10`): 8 the name and string 0xfcc, 9 string 0xfcf, 0xa string 0x1027.

## What only the client does

- **Ends the trade when its player is dead or out of town** (`FUN_004b8730`,
  each frame the window is up: `FUN_00463df0`, or `FUN_0061aaf0` on their
  room; it sends 0x4f 2). No server test of where they stand was found.
- **Takes the accept back before new gold** (`FUN_004b9110` sends 7, not 8,
  while either accept is up, and so does the gold box as it opens,
  0x454150 -> `FUN_004b90b0`). The server's button 8 leaves the accepts alone.
- **Accept pressed again** sends 7 (`FUN_004b90b0`).

## Where d2d differs (deviations.md 41)

The host takes both accepts back on every change of an offer, gold too. An
accept carries the count of changes its window showed (`View::Trade::revision`)
and an older one does nothing. A trade also ends when the two aren't on one
town's level or are 0x33 subtiles apart or more. Other commands to NPCs and
objects, and a move onto the stash's or the Cube's grid, are refused while
trading. Two players of one screen can't trade: it shows one player's window.
An offered item that a quest takes is a change of the offer too. Once a trade
is done the host saves both characters, and tries again every 5 s what fails.
The guest's file is written on the guest's machine, which tries again too but
doesn't tell the host: if it can't write at all before its game ends, or the
connection drops before the save arrives, its file is the one from before the
trade, and an item it gave away is in both files.

Not traced: the classic game's quest gate (`FUN_005b5810`), and what sets the
item flag 0x1000 that `FUN_00567620` refuses.

## Oracle

`tools/emu/trade_buttons.py` runs `FUN_00568060`, `FUN_00567020` and
`FUN_005679e0` press by press for two players; `tests/game/test_trade_buttons.cpp`
repeats its table on d2d's World.

```sh
cd tools/emu
uv run python trade_buttons.py --exe /path/to/game.exe --mutation-check
```
