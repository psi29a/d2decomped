# An expansion-only message refreshes the weapon switch and is marked handled

`FUN_00492770` sits at 0x492770, 69 bytes long, one stack argument (`ret 4`), a message record. On an expansion game it
refreshes the set in use through the weapon-switch path and then marks the record handled; with the expansion word at
0 nothing runs and the record keeps whatever it held. Oracle: `tools/emu/expansion_weapon_switch_message.py` (16 cases,
7 mutants caught).

```text
0x492773 CALL is_expansion                     ; mov eax,[ds:0x7a04f4] / ret
0x492778 TEST EAX,EAX / JE 0x4927b1            ; 0 -> straight to the epilogue
0x49277d MOV ESI,[EBP+8]                       ; the record
0x492780 TEST [ESI+0xc],0x40000000 / JNE      ; bit 30 of lParam set -> skip the refresh
0x492789 MOV ECX,5 / CALL ui_flag_get          ; index 5, the chat edit box (net-packets.md:757)
0x492793 TEST EAX,EAX / JNE                    ; open -> skip the refresh
0x492797 CALL FUN_0048a730                     ; weapon-switch refresh (argumentless)
0x49279d MOV [ESI+0x18],1                      ; handled
0x4927a4 MOV [ESI+0x1c],0                      ; the result field
0x4927ab CALL FUN_00420290                     ; hands the record on (record pushed first)
```

The two tests stand between the expansion gate and the refresh, and each leaves the marking intact: either one skips
only `FUN_0048a730`. Both paths reach the same tail at 0x49279c.

## What belongs to it

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00492770` | `expansion_weapon_switch_message` | One stack argument (`ret 0x4`), a message record. Runs only with `DAT_007a04f4` (the expansion word `is_expansion` returns, skill_tips.py sets it to 1) non-zero: skips the weapon-switch refresh when bit 30 of lParam is set or `ui_flag_get(5)` returns non-zero, otherwise calls `FUN_0048a730`, then stores `+0x18` = 1 and `+0x1c` = 0 and pushes the record to `FUN_00420290`. With the expansion word at 0 neither field changes and no call is made. No `call` site (measured 2026-12-09 over the whole disassembly); three absolute pointers in `.data` at 0x70f8d4, 0x70f9c8 and 0x70fa2c | no counterpart found in the tree |

## The callees it reaches

- `is_expansion`, `FUN_0044dcc0`: returns the dword at `DAT_007a04f4` (names.tsv).
- `ui_flag_get`, `FUN_00453a90`: ECX is an index, returns the dword at `DAT_007a27c0[index]` with no bounds check
  (client-frontier.md). Index 5 is the chat edit box.
- `FUN_0048a730` has no names.tsv row yet; weapon-switch.md cites it, and the Ghidra decompile shows it asking
  `FUN_00408f20()` then `is_expansion()`, running `FUN_004b9a00(0,0,0)` and `cursor_refresh` (`FUN_00478350`), and
  passing `client_player()[0x60]` to the hand-index reader twice (indices 4 and 5), each reaching `FUN_004c21f0` when
  that returns non-zero. This oracle stubs it, recording the call.
- `FUN_00420290`: receives the record pointer; the family of handlers that end with it are documented in
  d2win-messages.md ("The message record"), which also names +0x18 handled and +0x1c the result.

## How it is reached

No `call` to 0x492770 exists anywhere in `.text` (objdump over the whole binary, 2026-12-09). The image holds three
absolute pointers to it in `.data`, at 0x70f8d4, 0x70f9c8 and 0x70fa2c, each preceded by a code word of `0x57` among
lists that carry handlers menu.md describes for panels (0x489ce0 stash hover clear at 0x70fa08, 0x48a3e0 cube close
request at 0x70fa68, 0x4927c0 the Cube's mouse-down handler at 0x70fa44). The walker that reads those lists was not
identified in this pass; what is measured is that the function is data-referenced rather than called.

## d2d

No counterpart found in the tree: `git grep -n "weapon_switch" -- apps components` shows the weapon-switch helpers of
weapon-switch.md and nothing keyed on a message record. Porting it needs the panel handler lists above first, since a
message reaching this code means the front end already dispatched one to a UI that owns it.

## Oracle notes

- The record sits at offset 16 inside a watched 48-byte block filled with `0xBAD_F00D`, so a handler writing through a
  derived pointer shows up at a different offset.
- Each case sets the expansion word, lParam and the chat flag, then calls with one stack argument; the trace records
  the weapon-switch stub and the notify with the record's offset inside the block.
- Cases: expansion 0/1 crossed with lParam carrying bit 30 (plus `0x20`) or not, crossed with a shut and an open chat
  edit box. The mutants cover the expansion gate, each of the two tests, the refresh call, both field writes and the
  notify.