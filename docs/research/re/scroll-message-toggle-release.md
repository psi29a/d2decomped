# The scroll panel's message handler consumes the record, toggles UI 0x10 and frees its three D2D objects

`FUN_0049fe60` (0x49fe60..0x49fe8f, 50 bytes) takes one stack argument, a D2Win message record, and returns with
`ret 4`. It never reads that record apart from the two fields it writes.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x49fe60` | `scroll_message_toggle_release` | One stack argument (`ret 4`), a message record. Stores `+0x18` = 1, `+0x1c` = 0 and calls `FUN_00420290(record)`, then `FUN_00455f20(0x10, 2, 0)` (UI 0x10 is the scroll per quests-act1.md:349), then `FUN_0049fe10()`, which releases `DAT_0x7bf270`, `DAT_0x7bf26c` and `DAT_0x7bf274` through `FUN_00478a00` and zeroes each. XrefsTo: no direct call site, no control-flow reference and one pointer scan found none (measured 2026-12-09) | the steps overlap a ported path: game_all.c files `FUN_0049fea0` as d2d-port from `apps/d2d/scroll.hpp:26` and `session/update.cpp:185` |

## The disassembly

```asm
0049fe63  mov    eax,[ebp+0x8]                 ; the record
0049fe66  push   eax
0049fe67  mov    [eax+0x18],0x1                ; handled, written before the notify
0049fe6e  mov    [eax+0x1c],0x0
0049fe75  call   FUN_00420290
0049fe7a  mov    edx,0x2 / push 0x0
0049fe81  lea    ecx,[edx+0xe]                 ; ECX = 0x10
0049fe84  call   FUN_00455f20                  ; UI id 0x10, action 2, one stack dword cleaned
0049fe89  call   FUN_0049fe10
0049fe8e  pop ebp / ret 0x4
```

## What belongs to it

- UI id 0x10 is the scroll: quests-act1.md:349 opens and closes it with this panel, and `FUN_0049ff90` calls
  `FUN_00455f20` with ECX = 0x10 at 0x49ffa3 while `FUN_0049fea0`, the press above the control panel that closes it, does
  the same at 0x49fed4. So action 2 is what both of those already pass; this handler repeats that call and then frees
  what the screen holds.
- Action 2's effect on the flag table came out of `FUN_00455f20`'s own branches, read at 0x455fa3..0x456031: `EDX` is
  compared against 0 and then 1 (0x456014 stores 1 into `DAT_0x7a27c0[id]`, 0x456007 stores 0), and only a third value
  falls through to 0x455fb6. There, with ECX = `FUN_00463dd0()` at 0, the code runs 0x455ff2, which compares
  `DAT_0x7a27c0[id]` with 0 and stores its inverse — a toggle. The other two arms of that switch involve `FUN_00464820`
  or UI id 5 specifically, so nothing here claims more for the live-player case.
- `DAT_0x7bf270`, `DAT_0x7bf26c` and `DAT_0x7bf274` are D2D objects this screen builds: game_all.c creates them from
  `DATA\GLOBAL\UI\MENU\scroin`, `scroin2` and `scroin3`, the three files quests-act1.md:349 lists for the scroll's
  drawing. `FUN_0049fe10` (already status `oracle` in `build/gaps/functions.tsv`) calls `FUN_00478a00` on each and zeroes
  it, and npc-talk.md:135 puts it on that box's close path too.

## How it is reached

Nothing calls this address and no absolute pointer to it exists in the image; a scan of jumps into it found none either
(measured 2026-12-09). Its neighbour `FUN_0049fea0` is a press handler for the same screen with these same two calls in
the other order, which is the closest identification available: the record fields go first here and the mouse-button
reset that `FUN_0049fea0` ends with is absent here.

## Oracle notes

`tools/emu/scroll_message_toggle_release.py` runs `FUN_0049fe10` for real with only `FUN_00478a00` hooked, so the
release order and the zeroing of the three globals are observed rather than assumed; the notify hook also reports the
handled field's value at that moment, which is what makes the ordering mutants visible. The sweep covers each non-empty
subset of the three object pointers.

```sh
cd tools/emu
.venv/bin/python scroll_message_toggle_release.py --exe /path/to/game.exe --mutation-check
```