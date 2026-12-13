# The release over the Help screen's close button shuts it

`FUN_00496720` sits at 0x496720, 127 bytes long, one stack argument (`ret 4`), a message record. help.md's "Input"
describes a press on the Help screen's close button holding it and its release closing the screen; this is that release.
The press is `FUN_00494f30`, which stores 1 in `DAT_007beefc` when the cursor sits on the button. Oracle:
`tools/emu/help_screen_close_release.py` (a 36-case sweep over two layouts, twelve mutants caught).

```text
0x496723 CMP dword [ds:0x7beefc],0     ; the hold the press left behind
0x49672f MOVZX EBX,[ESI+0xe]           ; y as a word      (both read before the gate)
0x496734 MOVZX EDI,[ESI+0xc]           ; x as a word
0x496738 JE  0x496775                  ; not held -> reset path
0x49673a CALL FUN_004f5160             ; DAT_0x7c8cb8, the layout; one instruction each of these two
0x496742 JNE 0x49676d                  ; layout 2 keeps x - 0x2ad, otherwise x - 0x20d
0x49674a ADD EDI,-0x2ad / CMP EDI,0x20 / JA reset   ; unsigned: a word below the edge lands negative and misses
0x49674f ADD EBX,-0x18 / CMP EBX,0x20 / JA reset    ; the box is 0x21 pixels each way from there
0x496761 CALL FUN_00455f20             ; ECX = 0x21 (the Help screen), EDX = 2, one stack dword pushed
0x496766 CALL FUN_00494fc0             ; puts the mini-panel away again
0x49676b JMP handled                   ; DAT_007beefc keeps the press's 1 on this path
reset:
0x496775 MOV dword [ds:0x7beefc],0
0x49677f CALL FUN_0044da70             ; zeroes four words (cube-screen-close-request.md cites it)
handled:
0x496785 [record+0x18] = 1; 0x49678c +0x1c = 0
0x496793 CALL FUN_00420290(record)     ; reached from both paths
```

At layout 2 the close button is x 0x2ad..0x2cd over y 0x18..0x38; any other layout moves that box to x 0x20d..0x22d with
the same y window. help.md gives the press handler's box as "0x21 square from (0x2ad, 0x18)", which is this window read
the other way. Two of the four comparisons are unsigned, so a cursor coordinate below an edge lands negative in EDI/EBX
and misses rather than passing a signed test.

## What belongs to it

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00496720` | `help_screen_close_release` | One stack argument (`ret 0x4`), a message record. With `DAT_007beefc` non-zero and the layout word (`FUN_004f5160`, `DAT_0x7c8cb8`) equal to 2 it tests the record's x and y words against the close button at x 0x2ad..0x2cd, y 0x18..0x38; on a hit it calls `FUN_00455f20(0x21, 2)` then `FUN_00494fc0()` and leaves the hold word at 1. Off the button, or with the layout anything else and x outside 0x20d..0x22d, it clears the hold word and runs `FUN_0044da70()`. Both paths store `+0x18` = 1, `+0x1c` = 0 and call `FUN_00420290(record)`. XrefsTo: no direct call site (measured 2026-12-09) | `ClientSession::toggle_help` (session/controls.cpp:257) covers the screen's open and close; this corner test has no counterpart |

## The press it pairs with

`FUN_00494f30`, documented by help.md as the Help screen's input, runs the same layout test on the same two words of the
record. Its hit path stores 1 in `DAT_007beefc`, sets handled and hands the record on; its miss path calls `FUN_0044da70`
and does the same. So the hold word exists between a press and a release, and this function clears it only off the
button — after a successful close it stays at 1 until something else writes it. Nothing else in the binary reads it
between the two (the disassembly shows `DAT_007beefc` compared at 0x494e5d, written at 0x494f64 and 0x496775).

## The callees it reaches

- `FUN_004f5160`: `mov eax,[ds:0x7c8cb8]; ret`. The same value picks the two layouts in the press handler and in the
  drawing code around 0x494eb0 (help.md's darkening pass).
- `FUN_00455f20`: ECX an id, EDX an action, one stack dword; writes the flag table at `DAT_007a27c0` and toggles panels
  (client-frontier.md, menu.md "Sides"). Id 0x21 is the Help screen per help.md.
- `FUN_00494fc0`: argumentless; help.md says it puts the mini-panel away again when Help closes, and the press handler's
  neighbour `minipanel_button_draw` reads the same words (`DAT_007bef00`, which ui-module-frontier.md ties to that panel).
- `FUN_0044da70`: argumentless; zeroes four words (T204's doc cites it alongside the cube screen's teardown).

## How it is reached

The disassembly of the whole binary holds no `call` to 0x496720, and a byte scan finds no absolute pointer to it
(2026-12-09), as for the other message handlers in this corner of `.text`. Its press counterpart is documented from its
body, not from a call site either.

## d2d

`apps/d2d/panels/help.{hpp,cpp}` and `ClientSession::toggle_help` carry the screen itself; what is missing here is the
hold word between press and release plus the layout-dependent box, since d2d's Help close button is tested by its own
input code (session/update.cpp:200-202).

## Oracle notes

- The cursor comes from the record's two words (+0xc, +0xe) here rather than from a global, so each case places x and y
  directly; the watch block is filled with `0xBEEF_C0DE` to show which fields moved.
- Cases: the hold word at 0 and 1 crossed with layout 2 and 0, and with cursor points on and one pixel outside each box
  edge of both layouts, plus one above the top edge (36 in the sweep).
- All five callees are stubbed. `FUN_00420290` must be: its real body runs against the watched record.