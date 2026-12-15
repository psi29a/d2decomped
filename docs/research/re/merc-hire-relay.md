# SOURCE: the merc hire relay — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `00577fe0`, the relay
collision.md reads in batch 30 next to its buy sibling `FUN_00577f30`. Read
from the disassembly (112 bytes, `RET 8`) and its one caller; run by
`tools/emu/merc_hire_relay.py` (`--mutation-check`), which hooks each callee
and records the registers and stack words it is handed. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x577fe0 0x578050`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00577fe0` | `merc_hire_relay` | `__fastcall(game, player)` with the NPC guid at `[EBP + 8]` and the merc name word at `[EBP + 0xc]`, `RET 8`. Asks `FUN_00554d00` for the interacted NPC and `FUN_00552f60(game, 1, guid)` for the unit; when that returns nonzero and equals the NPC, forwards `FUN_005770e0(game, player, npc, name)`. Otherwise reads the player's gold with `unit_stat_value(player, 0xe, 0, -1, 0)`, takes a client from `FUN_005531c0(player, 0x6e15f0, 0x9ad, 9, gold)` and sends opcode 0x2a through `FUN_0053d740`. One caller (XrefsTo, measured 2026-12-15): `scmd_hire_merc` at 0x54bbef, the C->S 0x36 handler whose names.tsv row reads the guid at +1 and the merc id at +5 | not compared with d2d yet |

## The two halves

The check is two tests in order: `TEST EAX, EAX` rejects a null lookup result
before the comparison, so a null NPC with a null lookup result refuses rather
than hires. The match branch pushes the lookup result and the name word and
sets ECX to the game and EDX to the player; the refusal branch leaves ECX
unset for the stat call and passes the player as its first stack word.

The refusal words are the ones net-packets maps to client packet 0x32: code 9,
gold from stat 0xe, unit id -1 and trade type 0, with file 0x6e15f0 and line
0x9ad (2477) naming the source. The send takes the client in ECX and the
opcode in DL, the upper byte of EDX being whatever the client call left.

## What the oracle pins

Run
`cd tools/emu && .venv/bin/python merc_hire_relay.py --exe /path/to/game.exe --mutation-check`:
its `ok:` line prints the tested case count, and the mutation run prints one
`caught` line per planted model defect, ending `mutants ok`. Those defects are:
a dropped NPC query or lookup, the lookup type 2 instead of 1 and the guid
replaced by the NPC, the null test dropped, the match dropped or inverted, the
game, player, NPC and name words of the hire call each wrong, the stat call
dropped and its id 0xd, the client call dropped with its file, line, code and
gold each wrong, and the send dropped with its opcode 0x2b and its target being
the player instead of the client. The fixed cases cover a match, a mismatch, a
null lookup with a null and with a real NPC, a null NPC, and refusals with gold
zero and nonzero. ESP after the call is checked at entry + 12, which pins the
`RET 8` and the stack words each hooked callee pops.
