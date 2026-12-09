# A message on the waypoint panel asks to travel and shuts the panel

`FUN_0049cec0` is one of the five rows installed on UI id 0x14, which menu.md:52-58 puts on the waypoint panel. It
takes one stack argument, a D2Win message record, and returns with `ret 4`. Two message numbers leave that record
untouched; every other message reaching it sends the travel request for the waypoint the panel was opened on and then
hides UI 0x14.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x49cec0` | `waypoint_panel_key_close` | One stack argument (`ret 4`), a message record. Message 0x102 with wParam 9, or 0x104 with wParam 0x73, returns without touching any field and without notifying. Otherwise, while `DAT_0x7bf085` is 0, it takes the client player twice through `FUN_00463dd0`, asks for its room with `FUN_00620bb0`, and when that is non-zero sends `FUN_004786a0(CL = 0x49, EDX = DAT_0x7bf07d, push 0)` and sets `DAT_0x7bf085` = 1; then `FUN_00455f20(0x14, 1, 1)`, `+0x18` = 1, `+0x1c` = 0 and `FUN_00420290(record)`. XrefsTo: no direct call site; one absolute pointer at `.rdata` VA 0x6d6200 | `apps/d2d/session/update.cpp:1132` sends the panel's row through `cmd::Waypoint`, and `session/net.cpp:479` handles it as C→S 0x49 with the row's level |

## The disassembly

```asm
0049cec0  push ebp; mov ebp,esp; push esi
0049cec4  mov    esi,[ebp+0x8]                 ; the record
0049cec7  mov    eax,[esi+0x4]                 ; the message number
0049ceca  cmp    eax,0x102 / jne 0x49ced7
0049ced1  cmp    [esi+0x8],0x9  / je 0x49cf3e  ; + its wParam: leave untouched
0049ced7  cmp    eax,0x104 / jne 0x49cee4
0049cede  cmp    [esi+0x8],0x73 / je 0x49cf3e
0049cee4  cmp    BYTE ds:0x7bf085,0x0 / jne 0x49cf1b
0049ceed  call   FUN_00463dd0                  ; client_player; null ends the block at 0x49cf1b
0049cef2  test eax,eax     / je 0x49cf1b
0049cef6  call   FUN_00463dd0                  ; a second result of the same function
0049cefb  push eax; call FUN_00620bb0          ; its room; null ends the block
0049cf05  mov    edx,[ds:0x7bf07d]             ; the object id the send carries
0049cf0b  push 0x0
0049cf0d  mov    cl,0x49
0049cf0f  call   FUN_004786a0
0049cf14  mov    BYTE ds:0x7bf085,0x1
0049cf1b  mov    edx,0x1; push 0x1
0049cf22  lea    ecx,[edx+0x13]                ; ECX = 0x14
0049cf25  call   FUN_00455f20
0049cf2a  push esi; mov [esi+0x18],0x1; mov [esi+0x1c],0x0
0049cf39  call   FUN_00420290
0049cf3e  pop esi; pop ebp; ret 0x4            ; the two pairs above land here with nothing done
```

## What belongs to it

- `DAT_0x7bf085` is read at entry and set only on the send path. menu.md:52-58 describes `FUN_0049cf50` as sending
  this same nine-byte packet "once, guarded by `0x7bf085`", so one travel request can leave this panel in either
  direction; nothing here clears the flag (`FUN_0049c700`, waypoint_ui_end, is where that panel goes away for good).
- The block at 0x49ceed..0x49cf14 is `FUN_0049cf50`'s body instruction for instruction: the same two
  `client_player` calls, the same `unit_room`, the same `mov edx,[ds:0x7bf07d]` / `push 0` / `cl = 0x49` / send, and
  the same `DAT_0x7bf085` = 1. `FUN_0049cf50` is on the panel's close path: the branch at 0x455d16 installs this very
  five-record table (`push 5; call FUN_004f59a0; mov edx,0x6d61c8`) and then calls it at 0x455d29.
- `FUN_00455f20(0x14, 1, 1)` hides UI 0x14: `EDX` = 1 takes the branch at 0x456007 that stores 0 in
  `DAT_0x7a27c0[0x14]`, and since the flag read at 0x455f5b was non-zero, the code at 0x456031..0x456059 then runs
  `FUN_00455ae0(0x14)`, the removal counterpart of the registration in ui-module-frontier.md. The pushed dword is what
  that callee cleans, and nothing here tests it. The panel opener `FUN_0049cf90` passes action 0 at 0x49cf97 instead, so
  0 shows a panel and 1 hides it.
- act1-end.md:824 reads the send as C→S 0x49 `{u8 command, u32 object id, u16 level id, u16 pad}`, and its handler
  table for 0x49 sits at act1-end.md:828. The dword this path pushes is therefore 0 in that field; menu.md:52-58
  notes the same zero-level send as not traced elsewhere in the tree.
- d2d sends the row's own level instead (`update.cpp:1132`, `cmd::Waypoint{waypoint.npc, ...row.level}`) and the host
  side of that arrives at C→S 0x49 in `session/net.cpp:479`. The two differ in what goes out with 0x49, so this
  function's level field has no counterpart claim to make.

## How it is reached

No `call` targets 0x49cec0 anywhere in the image (full-image scan, measured 2026-12-09). The one absolute pointer sits
at `.rdata` VA 0x6d6200, inside a table of twelve-byte `{kind, code, handler}` records read by `FUN_00451db0` /
`FUN_00451e10` (ui-module-frontier.md:61 and d2win-messages.md's table both use that layout). Walking from the table
base 0x6d61c8 gives:

| Record | kind | code | handler |
|---|---|---|---|
| 0 | 0 | 0x201 left down | `FUN_0049d160` |
| 1 | 0 | 0x202 left up | `FUN_0049d010` |
| 2 | 0 | 0x204 right down | `FUN_0049d160` |
| 3 | 0 | 0x205 right up | `FUN_0049d010` |
| **4** | **0** | **0x102** | **`FUN_0049cec0`** |

That is five records, matching the `push 5` at 0x4558d5, and that block is the target of case 0x14 of the switch at
0x455720. Rows 0 to 3 are the panel's mouse rows: act1-end.md:820-823 documents `FUN_0049d010` as the mouse-up handler
that picks a row and sends the same C→S 0x49 before closing. d2win-messages.md notes that its numbers are Windows'
`WM_` and `VK_` values by their documented numbers; what this oracle asserts is the two pairs themselves (0x102 with 9,
0x104 with 0x73) and leaves any wider reading of those numbers to the docs.

## Oracle notes

`tools/emu/waypoint_panel_key_close.py` runs the real function with five stubs (`FUN_00463dd0` at depth 0,
`FUN_00620bb0`, `FUN_004786a0`, `FUN_00455f20` and `FUN_00420290` each at depth 1) and records the order of the calls
along with the travel flag, the handled field and the result field. Each of the five stubs is hooked on its own; a
mutant changes one expectation at a time and has to fail on a case where the real binary did something else.

```sh
cd tools/emu
.venv/bin/python waypoint_panel_key_close.py --exe /path/to/game.exe --mutation-check
```