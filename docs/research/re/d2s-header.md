# The .d2s header (`FUN_00568f20`, `FUN_0056a090`)

`.\PLAYER\PlrSave2.cpp`. `FUN_00568f20` builds the 0x14f-byte header on
the stack and copies it to the save; `FUN_0056a090` checks it and makes
the player. The field list is in `components/d2s/d2s.hpp`; the offsets
are the code's and 21 real 1.14d saves agree with them.

## Written (`FUN_00568f20`)

- Magic `0xaa55aa55`, version `0x60`, the name (`SStrCopy`), the status
  as a u32: the client's, `| 0x20` in an expansion game, `| 0x40` when
  the game isn't single player.
- Class (+0x28), level (+0x2b), creation time (+0x2c, the client's: 0 in
  every save seen), `_time32` (+0x30), `0xffffffff` (+0x34), the map seed
  (+0xab), 0x10 (+0x29) and the skills per class (+0x2a, 30).
- +0x10 bit 0: the weapon switch's second set.
- 16 hotkeys from +0x38 and the four hands from +0x78: a u16 skill
  (`| 0x8000` for the left button on a hotkey) and a u16 item index
  (`FUN_00568dc0`: which item gives the skill, its place in the inventory
  list from 1; 0 none; bugs.md 166). A skill id of 0x8000 or more is fatal
  (line 0x1eb). d2d: `d2s::take_places`, `Hero::charged`.
- The played difficulty's byte (+0xa8 + difficulty): the act `| 0x80`. The
  other two stay 0, so another difficulty starts in act 1 again, and coming
  back does too. d2d kept each difficulty's act; now `d2s::played_on`
  (`tests/test_new_game_map.cpp`).
- Appearance (+0x88, +0x98): sixteen `0xff`, then `SaveCharAppearance`.
- The merc (`FUN_00568e60`): seed (+0xb3), name index less the
  Hireling.txt row's NameFirst (+0xb7), type (+0xb9), experience (+0xbb),
  flags (+0xaf: 0x10000 dead). Nothing without a hired merc.
- +0xcf: the guild rank. The rest of the header stays zero.

## Read (`FUN_0056a090`)

In order: the checksum (+0x0c, the sum computed with the field zeroed),
the file size (+0x08), the version (accepted 0x5c to 0x60;
`FUN_00534330` sends an older save to a reader of its own, and below 0x5f
`FUN_0056a620` reads the stats as a bit mask and dwords: d2d has neither
yet, so it loads 0x5f and 0x60 only), the name
against the client's (`_stricmp`; byte 15 forced to 0), the status's low
16 bits (`FUN_00569d80`), the class (above 7 refused). Status bit 0
returns 2 before anything else is read. Then the act: the played
difficulty's low 7 bits, **5 or more becomes act 1**; a single-player
game takes the map seed from +0xab when that difficulty's byte has 0x80
and no seed is set. Then the hotkeys and hands.

So a save's map is kept only on the difficulty it was last played on:
Nightmare picked on a save last played on Normal gets a new map. And only
in single player: the create packet's type byte (+0x11, game +0x6a) is 3
there, 2 for a TCP/IP host and 1 for an open Battle.net one
(`FUN_00477ca0`), so a hosted game always has a new map. The save written
in it (`FUN_00568f20`, no type asked) holds that map, and the next single
player game on that difficulty plays it. d2d:
`game_map_seed` (`components/d2s/new_game.hpp`), asked with the save's own
bytes, not the header with the picked difficulty already set. Oracle:
`tools/emu/new_game_map.py --exe <game.exe> --mutation-check`
(`tests/test_new_game_map.cpp`).

## What this changed in d2d

- `Header::active_act` clamped `& 7` to 4; it is now `& 0x7f`, and 5 or
  more is act 1, as game.exe reads it.
- `write_save` writes `0xffffffff` at +0x34 as game.exe does. d2d's own
  saves from before had 0 there; they mend on the next save.

## Gold on load (`FUN_0056b180`)

`FUN_0056b180` puts the saved purse and stash gold back through
`FUN_0056af80` (`0x56afb4..0x56b00f`) and `FUN_0053ff00`, which sets a stat
to 0 when it would pass its cap: `clvl x 10000` for the purse
(`FUN_00622e70`), 2,500,000 for the stash (`FUN_00623460`); a value equal to
the cap is kept. `World::take_character` does the same, so a save edited past
either cap enters a game with that gold at 0. Oracle: `tools/emu/fl_gold.py`
(539 cases, `test_load_gold --load-gold`; its row is in `tools/emu/README.md`).

## NPC flags on load (`FUN_0056a470`)

One of the loader chain's record readers, called at `0x56b249` after
`FUN_0056a370` and `FUN_0056a3e0`. The save word at the cursor must be
`0x7701` — the old loader's npc-flag tag (`oldsave_npc_flags`,
player-frontier.md) — and the record must fit inside the size argument or
the call returns `0x11`. Otherwise the unit's class record (`player_data`)
supplies the three per-difficulty npc-flag pointers it allocates at
`+0x60..+0x68`, and the loop copies the save's eight-byte sets into them
with `FUN_00572540` / `FUN_00572550`, skipping 0x34 bytes of cursor. Sole
caller `FUN_0056b180`; a nonzero return is its error path. Oracle:
`cd tools/emu && .venv/bin/python d2s_load_npc_flags.py --exe <game.exe> --mutation-check`.

## Status check on read (`FUN_00569d80`)

The header reader calls it with the status word from +0x24, the client
record it holds in `ECX` and one stack word, and returns the answer
straight back. `player_status_check` weighs four things in order and
answers 0 when the status fits:

- status bit 0x20 against the record's word at +0x70: bit set with the
  word clear answers 8, bit clear with the word set answers 9.
- with the clock flag at `0x883d54` set, the vtable at `0x883d50` runs
  its +0x54 entry to fill a FILETIME on the frame; status bit 0x40 then
  compares the stack word's FILETIME at +0x190 against it with
  `CompareFileTime` and the record's +0x74 word: a positive answer
  answers 25 when that word is clear and carries on when it is set;
  the other roads (including a skipped compare) answer 26 when it is
  set and carry on when it is clear.
- status bit 4 picks the flags check: clear, `FUN_0053fd40` runs on the
  record and its word carrying bit 0x800 answers 12; set, status bit 8
  answers 10 with the call skipped, and otherwise the flags word has to
  carry that bit or the answer is 11.
- status bits 8..12 give a level, weighed against the record's byte at
  +0x6d: below 2, a level under 4 answers 13 (under 5 while bit 0x20 is
  set); from 2 up, under 8 answers 14 (under 10 while that bit is set).
  The record byte 0 fits whatever the level.

`FUN_0056b180` turns the answer into S->C 0xb4's reason through the dwords at
0x6e1208 (0x56b3a7), and the client shows its text (tcpip-menu.md):

| Answer | Set at | Reason | Text |
|---|---|---|---|
| 8 | 0x569d9c | 0x18 | 0x2776, an expansion character in a classic game |
| 9 | 0x569db0 | 0x17 | 0x2775, a classic character in an expansion game |
| 10 | 0x569e23 | 0x15 | 0x14ef, a dead hardcore character |
| 11 | 0x569e3f | 0x14 | 0x14f1, hardcore in a softcore game |
| 12 | 0x569e5b | 0x13 | 0x14f2, softcore in a hardcore game |
| 13 | 0x569ea6 | 0x11 | 0x14f4 (0x5522 for an expansion character), Nightmare not open |
| 14 | 0x569e85 | 0x12 | 0x14f3 (0x5521), Hell not open |

d2d's LAN host refuses by the same rule: `join_refusal`
(components/net/d2gs/refusal.hpp), held to game.exe's answers by
tests/test_refusal.cpp (`player_status_check.py --inc`). The realm clock's 25
and 26 are left out.

Oracle: `cd tools/emu && .venv/bin/python player_status_check.py --exe
<game.exe> --mutation-check` (the clock vtable and `CompareFileTime`
are the oracle's, `FUN_0053fd40` is hooked).
