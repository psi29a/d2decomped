# A press on the minipanel button lights its pressed cel

`FUN_004952b0` sits at 0x4952b0, 107 bytes long, one stack argument (`ret 4`), a message record. With the gate word at
0 it tests the cursor against the minipanel button's rectangle and, on a hit, sets `DAT_007bef04` to 1 so the drawn cel
shows its pressed frame; then it marks the record handled. Oracle:
`tools/emu/minipanel_button_press.py` (a 32-case sweep at two screen sizes, eleven mutants caught).

```text
0x4952b3 CMP DWORD ds:0x7bef08,0 / JNE epilogue   ; the gate runs before any cursor read
0x4952bd MOV EBX,[ds:0x711470] / ADD EBX,-0xa0    ; bottom = height - 0xa0
0x4952c4 MOV ESI,[ds:0x71146c] / ADD ESI,-0x4b    ; left  = width - 0x4b
0x4952d4 CALL FUN_00468730 -> EDI                 ; cursor x (DAT_0x7a6ab0)
0x4952db CALL FUN_00468740 -> EAX                 ; cursor y (DAT_0x7a6aac)
0x4952e0 CMP EDI,ESI / JL miss                    ; x < left
0x4952e4 ADD ESI,0x23                             ; right = left + 0x23
0x4952e7 CMP EDI,ESI / JG miss                    ; x > right
0x4952eb LEA ECX,[EBX-0x24]                       ; top = bottom - 0x24
0x4952ee CMP EAX,ECX / JL miss                    ; y < top
0x4952f2 CMP EAX,EBX / JG miss                    ; y > bottom
0x4952ff MOV ds:0x7bef04,1                        ; the pressed cel of minipanel_button_draw
0x495305 [record+0x18] = 1; +0x1c = 0
0x49530f CALL FUN_00420290(record)                ; pushed first at 0x4952fe
```

At 800x600 the window is x 725..760 and y 404..440; the four comparisons are signed and inclusive, like
`cursor_in_offset_rect` (`FUN_00494ff0`). Outside it nothing moves, `DAT_007bef04` keeps its value, and with the gate
word set not even the two getters run.

## What belongs to it

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004952b0` | `minipanel_button_press` | One stack argument (`ret 0x4`), a message record. Runs only with `DAT_007bef08` at 0: reads the cursor through `FUN_00468730` / `FUN_00468740`, and when it lies in `width - 0x4b <= x <= width - 0x28` and `height - 0xc4 <= y <= height - 0xa0` stores `DAT_007bef04` = 1, then `+0x18` = 1, `+0x1c` = 0 and `FUN_00420290(record)`. XrefsTo: no direct call site (measured 2026-12-09) | no counterpart found in the tree |

## The neighbours that give it a role

- `minipanel_button_draw` (`FUN_00495180`, names.tsv) draws a cel at (width − 0x4b, height − 0xa0) and takes its second
  cel's frame from `DAT_007bef04 != 0`. The two screen offsets are the same pair this function tests.
- The same region holds the other half of the button: `FUN_00495320` (T210) runs the identical rectangle, then calls
  `FUN_00455f20` twice, stores `DAT_00722310`, calls `FUN_004150e0(0x6cc8b8, 0x6d6b98, 1, 1)` and stores
  `DAT_007bef04` = 0 before marking the record handled. Together they are the press and the release of one button.
- The gate word `DAT_007bef08` is written by code inside `FUN_00495180` (0x4951e8 stores the incoming value, 0x49529e
  stores 1); both readers of it are this function and `FUN_00495320`, each skipping their body while it is non-zero.

## How it is reached

The disassembly of the whole binary holds no `call` to 0x4952b0, and a byte scan finds no absolute pointer to it (2026-12-09). Its two
siblings in the same table of message records are reached the same way: this button's handlers are data referenced
where menu.md documents other panel handlers as such.

## d2d

No counterpart found in the tree. `git grep -n "minipanel" -- apps components` finds nothing, and the d2d front end has
no minipanel widget yet, so porting this needs that widget's state first.

## Oracle notes

- The record sits at offset 16 in a watched 48-byte block filled with `0xC0FFEE`; `DAT_007bef04` starts on the same
  sentinel, so a press that stores nothing is visible and a mutant storing 0 differs from the measured 1.
- Cases: the gate at 0 and 1 crossed with cursor points one pixel either side of each edge, at two screen sizes (800x600
  and 640x480) so the offsets are re-derived rather than hard-coded into the expectation.
- `FUN_00420290` is stubbed with a one-dword hook; without that stub the real queue push runs against a record the oracle
  owns and faults before the return magic is reached.