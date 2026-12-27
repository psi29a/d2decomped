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
