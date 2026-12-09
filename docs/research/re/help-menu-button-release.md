# The release over the minipanel button opens Help and remembers it

`FUN_00495320` sits at 0x495320, 155 bytes long, one stack argument (`ret 4`), a message record. It is the release half
of the button `minipanel_button_press` (`FUN_004952b0`) presses: same rectangle, and on a hit it opens the Help screen
through the panel toggle and writes the option that records Help having been seen. Oracle:
`tools/emu/help_menu_button_release.py` (a 32-case sweep at two screen sizes, fifteen mutants caught).

```text
0x495323 CMP dword [0x7bef08],0 / JNE epilogue    ; the gate runs before any cursor read
0x495331 MOV EBX,[ds:0x711470] + -0xa0            ; bottom = height - 0xa0
0x495338 MOV ESI,[ds:0x71146c] - 0x4b             ; left   = width - 0x4b
0x495348 CALL FUN_00468730 -> EDI                 ; cursor x (DAT_0x7a6ab0)
0x49534f CALL FUN_00468740                        ; cursor y (DAT_0x7a6aac)
0x495354 CMP EDI,ESI / JL miss                    ; x < left
0x495358 ADD ESI,0x23                             ; right = left + 0x23
0x49535b CMP EDI,ESI / JG miss                    ; x > right
0x49535f LEA ECX,[EBX-0x24]                       ; top = bottom - 0x24
0x495362/0x495366 CMP EAX,ECX / EBX / JL, JG      ; y outside the band -> miss
0x495377 CALL FUN_00455f20                        ; ECX = 0x22, EDX = 1, one stack dword pushed (esi)
0x495383 CALL FUN_00455f20                        ; ECX = 0x21, EDX = 2
0x495394 MOV dword [0x722310],1                   ; the word FUN_004942d0 reads while it is -1
0x49539a CALL FUN_004150e0                        ; "Diablo II", "Help Menu", type 1, value 1 (ret 0x10)
0x4953a3 MOV dword [0x7bef04],esi                 ; the pressed word back to 0 (esi is 0 here)
0x4953a9 [record+0x18] = 1; +0x1c = 0
0x4953af CALL FUN_00420290(record)                ; the record pushed at 0x4953a2
```

At 800x600 the window is x 725..760 and y 404..440. The four comparisons are signed and inclusive, as in
`cursor_in_offset_rect` (`FUN_00494ff0`). Outside it none of the five calls runs and both globals keep their value; with
the gate word set not even the two cursor getters run.

## What belongs to it

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00495320` | `help_menu_button_release` | One stack argument (`ret 0x4`), a message record. Runs only with `DAT_007bef08` at 0: on a hit inside `width - 0x4b <= x <= width - 0x28` and `height - 0xc4 <= y <= height - 0xa0` it calls `FUN_00455f20(0x22, 1)` then `FUN_00455f20(0x21, 2)`, stores `DAT_00722310` = 1, writes the option `"Diablo II"` / `"Help Menu"` type 1 value 1 through `FUN_004150e0`, clears `DAT_007bef04`, then sets `+0x18` = 1, `+0x1c` = 0 and calls `FUN_00420290(record)`. XrefsTo: no direct call site (measured 2026-12-09) | `apps/d2d/panels/help.{hpp,cpp}` carries the screen and `ClientSession::toggle_help` (session/controls.cpp:257) its open/close; this button's corner test has no counterpart |

## The two globals that make it a pair with the press

- `DAT_007bef04` is the pressed cel word. `minipanel_button_draw` (`FUN_00495180`) takes its second cel's frame from
  `DAT_007bef04 != 0`; `minipanel_button_press` stores 1 on a hit and this function stores 0, so the two are the press
  and the release of one button. The gate word `DAT_007bef08` is written by code inside `FUN_00495180`.
- `DAT_00722310` holds the option's value. `FUN_004942d0`, called from `minipanel_button_draw`, reads it and, while it is
  -1, asks `FUN_00414f10` for `"Diablo II"` / `"Help Menu"`. Storing 1 here writes the option too, so the read never runs
  again in that session. help.md describes this as the flag Help sets on first use.

## The callees it reaches

- `FUN_00455f20`: ECX an id, EDX an action, one stack dword; it writes the flag table at `DAT_007a27c0` and toggles panels
  (client-frontier.md, menu.md "Sides"). Id 0x21 is the Help screen per help.md; 0x22 has no names.tsv row yet, and this
  oracle records ids and actions rather than resolving them.
- `FUN_004150e0`: the option writer, four stack dwords cleaned by the callee (ret 0x10) — names.tsv documents it for the
  AutoMap options with `"Diablo II"` as its key.
- `FUN_00468730` / `FUN_00468740`: one instruction each, returning `DAT_0x7a6ab0` and `DAT_0x7a6aac`.

## How it is reached

The disassembly of the whole binary holds no `call` to 0x495320, and a byte scan finds no absolute pointer to it
(2026-12-09), as for its two siblings. The option write and both toggles are the measurement's strongest evidence that
this code means "the Help Menu button was released": both name Help in data it reads.

## d2d

`apps/d2d/panels/help.{hpp,cpp}` carries the Help screen and `ClientSession::toggle_help` (session/controls.cpp:257) its
open and close, so what this button adds on top is the corner hit test and the option write. Porting follows once the minipanel widget from ui-module-frontier.md lands, since both halves of
this button live there in game.exe.

## Oracle notes

- The option hook decodes its two pointers with `machine.cstr`, so the measured strings are `"Diablo II"` and
  `"Help Menu"`; the expectation carries those literals while the pointer constants stay documented beside them.
- All three callees are stubbed. `FUN_00420290` must be hooked: the real queue push runs against the watched record and
  faults before the return magic is reached.
- Cases: the gate at 0 and 1 crossed with cursor points one pixel outside or on each edge, at 800x600 and 640x480 so the
  edges are recomputed from the two screen globals.