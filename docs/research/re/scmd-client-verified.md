# GAME/SCmd.cpp's client handlers, run in the emulator

The handlers the dispatch FUN_0045f7b0 calls through the table at 0x7114d0
(12 bytes an id: handler, size, a second handler), from 0x45c000 to 0x45ffff.
Each section names the oracle that ran game.exe 1.14d and says whether d2d
was compared with it.

## 0x63 waypoints (FUN_0045e670)

FUN_0045e670 copies the 21 bytes and calls FUN_0049cf90. With the panel open
(FUN_00455f20), that keeps +1 (the object, DAT_007bf07d), hands +5 (16 bytes:
u16 version, 14 of bits) to FUN_00661030 over the menu's waypoint record
(DAT_007bf081) and builds the rows from the record (FUN_0049c7f0).
FUN_00661030 takes version 0x102 as sent, clears the record for 0 or 0x101,
is fatal on any other, and sets bit 0 (the Rogue Encampment) either way.

So game.exe's menu shows the host's known waypoints. d2d kept only the object
and built the menu from its own copy of the character, so a waypoint the host
had and that copy didn't never showed. d2d now copies the packet's bits into
the character's record for the game's difficulty (`s2c::waypoint_list`,
`ClientSession::walk`). Its record holds 40 waypoints, the first 5 bytes.

d2d's menu opens before it asks the host (the 0x63 answers the C->S 0x13 sent
once a row is picked), so the host's bits show from the next opening. game.exe
opens its menu on the 0x63 itself. That order is not changed here.

Run: `tools/emu/scmd_waypoints.py` (`--mutation-check`); d2d's decoder is
checked on its cases by `tests/test_scmd_waypoints.cpp`. The copy into the
character in `ClientSession::walk` has no test (it needs a joined game).

## 0xaa states, 0x95 / 0x96 vitals, 0xb3 save chunks: compared, d2d agrees

`tools/emu/scmd_client.py` runs the handlers and freezes what they made for
`tests/test_scmd_client.cpp`.

- **0xaa (FUN_0045efa0)**: from +7, +6 - 7 bytes of bits. Each state (8 bits,
  0xff ends) is set (FUN_004d9b20), its stats (9 bits, 0x1ff ends, when the
  bit after the state is set) are added (FUN_004d9d70: state, stat, value,
  param) and it is closed (FUN_004d9e60). A stat's param is read signed and
  cut to 16 bits; its value is signed where ItemStatCost says Signed, which
  in 1.14d holds for the four animation stats d2d reads signed (67, 68, 93,
  96) and not for 350 / 351 (skill, level). The oracle's ItemStatCost is a
  made-up table of those stats and three others. `s2c::state_snapshot` (the
  loop moved out of `NetGame::handle`) gives the same states and values.
- **0x95 (FUN_0045da90) / 0x96 (FUN_0045dbe0)**: same life, mana, stamina and
  place as `s2c::own_vitals` (also moved out of `NetGame::handle`).
- **0xb3 (FUN_0045c620)**: a chunk with +2 set drops what was held; at
  exactly the total (+3) it writes (FUN_0045c520) and frees. `JoinSession`
  completes on the same chunk with the same bytes.

Not the same, not changed (whether a 1.14d host sends what would show it was
not traced):

- 0xaa: d2d empties a unit's states before the snapshot; game.exe only adds.
- 0xaa for a unit the client hasn't got does nothing in game.exe (read, not
  run); d2d makes the unit.
- 0xaa with an unknown stat: game.exe keeps the state's earlier stats; d2d
  drops that state's.
- 0xb3: d2d completes at the total or past it and keeps the bytes, so a
  following chunk without +2 would add to them; game.exe starts afresh.
  FUN_0045c520 writes only a save with the magic and length it wants (read,
  not run); d2d's write after `take_save_back` doesn't check them itself.

## 0x01 game flags (FUN_0045c8b0): compared, d2d agrees

+1 (difficulty), +6 (expansion) and +7 (ladder) go to FUN_0044dc70 / dc80 /
dc90, the u32 at +2 to FUN_0047a9a0, then FUN_00456970. d2d keeps the
difficulty and the flags (`s2c::game_flags`); it does not read +6 or +7
(`tools/emu/scmd_client.py`, `tests/test_scmd_client.cpp`).

## The rest, run in game.exe only

`tools/emu/scmd_client_forwarders.py` checks what each hands on. There is
nothing in d2d a test can call for these; "read" means d2d's case in
`NetGame::handle` was read against it, no more.

| Packet | Handler | What game.exe does | d2d |
|---|---|---|---|
| 0x15 | FUN_0045d160 | the unit of type +1, id +2: placed at +6, +8 with the flag +10 (FUN_004654c0); none there: nothing | read: same fields; an unknown unit is made |
| 0x19..0x1f | FUN_0045d780 | the player's stat: 0x19 gold and 0x1a / 0x1b experience add to the base value (FUN_00625480), 0x1c sets experience, 0x1d..0x1f set stat +1; FUN_00627260 then FUN_0045d4b0 | read: same stats and values |
| (after a stat) | FUN_0045d4b0 | stat 6 nonzero on a unit in mode 0x11 (dead): FUN_00480e70 (mode 5) and FUN_004647d0; stat 12: FUN_0045d3b0, and for our own unit FUN_0045d3e0, FUN_004c1c10; stats 0 and 2: FUN_004c1c10 | not compared (d2d has no such step) |
| 0x26 | FUN_0045dfc0 | a record of +0..+9, the name from +10 and the message after its NUL, to FUN_0049f490 | read: same fields |
| 0x27 | FUN_0045e0a0 | a copy of the 40 bytes to FUN_004a1600 | read: same packet |
| 0x42 | FUN_0045e270 | a copy of the 6 bytes to FUN_004c2050 | see below |
| 0x53 | FUN_0045e300 | only when the client's act (DAT_007a0634) is the player's (unit +0x1c): FUN_0061c240 with +1, +5, +9 | read: same fields, no act check |
| 0x58 | FUN_0045e490 | a copy of the 7 bytes to FUN_004c0550 | read: same packet |
| 0x5a | FUN_0045e070 | a copy of the 40 bytes to FUN_0049eb10 | read: same packet |
| 0x5d | FUN_0045e540 | ECX 1, a copy of the 6 bytes to FUN_004a2cb0 | read: same packet |
| 0x8a | FUN_0045ea40 | a copy of the 6 bytes to FUN_004b3380 | read: same packet |

**0x42 differs, not changed.** FUN_004c2050 (read, not run) drops the cursor's
item only when the unit of type +1, id +2 is the client's own. d2d drops its
cursor items on any 0x42. Whether a host sends one for another unit was not
traced. The
change, in `NetGame::handle`'s `case 0x42` (left because an open pull request
edits beside it): only when
`size >= 6 && packet[1] == 0 && read_u32(packet, 2) == self_id`.

## Not covered here

0x95's unpacker against game.exe alone, FUN_0045ede0 and FUN_0045ef60, and the
dispatch FUN_0045f7b0 are in other open work. FUN_0045d900 (0x18) is in
`s2c_decoders.py`.
