# The escape row performs the cancel action, and re-arms on its first press after an edit

`FUN_004a5c70` (region 0x4a5c70..0x4a5cf2, `int3` padding after it) takes one stack argument, a message record, and
returns with `ret 4`. Two rows of the thirteen-row table at `.data` VA 0x6d60c0 point at it: kind 3 (key down) with code
0x1b = VK_ESC, and kind 3 with code 0x20. Rows there are twelve bytes: the kind, the code, then the handler.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x4a5c70` | `controls_esc_key_cancel_edit` | One stack argument (`ret 4`), a message record. `FUN_0044da30()` non-zero: `[record+0x18] = 0` and return, on an exit before the first `PUSH ESI`. Otherwise when `DAT_0x724728` is 0 it writes 1 there and runs nothing else. For any other value it tests bit 30 of `[record+0xc]`: set, everything below is skipped; clear, it calls `FUN_00469d50()`, then `FUN_00455f20(ECX = 0xb, EDX = 1, one zero word)`, then `FUN_0047e090(0, 1)`, then the sound start `FUN_004b9a00(ECX = 1, EDX = 0, three zero words)`. Whichever route it took ends with `[+0x18] = 1`, `[+0x1c] = 0` and `FUN_00420290(record)`. XrefsTo: no direct call site; two absolute pointers in that table | the three calls are the ones controls.md:144 ties to Cancel; this row's glue has no counterpart located (`apps/d2d/session/input.cpp`) |

## The disassembly

```asm
004a5c70  push ebp / mov ebp,esp
004a5c73  call   FUN_0044da30                  ; DAT_0x7a0620, the flag net-join.md:1041 calls the leave flag
004a5c78  test   eax,eax
004a5c7a  je     unmarked
004a5c7c  mov    eax,[ebp+0x8]                 ; the record; it comes back in EAX on this exit
004a5c7f  mov    [eax+0x18],0x0                ; left unmarked, and nothing else runs
004a5c86  pop ebp / ret 0x4
unmarked:                                      ; 0x4a5c8a
004a5c8a  cmp    dword ptr ds:0x724728,0x0     ; controls.md:131 calls this word the re-arm state of Enter, Delete and Esc
004a5c91  push   esi                           ; below that compare, so both routes keep it balanced at the end
004a5c92  mov    esi,[ebp+0x8]                 ; the record, for the marked exit
004a5c95  je     armed                         ; a press with the word at zero takes this and does nothing else
004a5c97  test   [esi+0xc],0x40000000          ; bit 30 of lParam: controls.md:196 reads it as auto-repeat
004a5c9e  jne    marked                        ; a repeat skips the three calls below
004a5ca0  call   FUN_00469d50                  ; restores the copy at 0x7a6b18 (controls.md:20), then tail-calls FUN_004694a0
004a5ca5  mov    edx,0x1
004a5caa  push   0x0
004a5cac  lea    ecx,[edx+0xa]                 ; ECX = 0xb: the controls screen's own UI id
004a5caf  call   FUN_00455f20                  ; closes that UI (controls.md:144, and chat-commands.md:35 for the same shape)
004a5cb4  mov    edx,0x1
004a5cb9  xor    ecx,ecx                       ; ECX = 0, EDX = 1
004a5cbb  call   FUN_0047e090                  ; back to the menu (controls.md:144, and menu.md:19)
004a5cc0  push   0x0
004a5cc2  push   0x0
004a5cc4  xor    edx,edx
004a5cc6  push   0x0                           ; three stack words; that callee is ret 0xc
004a5cc8  lea    ecx,[edx+0x1]                 ; ECX = 1, EDX = 0: the sound start with id 1
004a5ccb  call   FUN_004b9a00
004a5cd0  jmp    marked
armed:                                         ; 0x4a5cd2
004a5cd2  mov    dword ptr ds:0x724728,0x1     ; the re-arm press: the word now says "consumed"
marked:                                        ; 0x4a5cdc
004a5cdc  push   esi                           ; the record, for the notify
004a5cdd  mov    [esi+0x18],0x1                ; handled
004a5ce4  mov    [esi+0x1c],0x0                ; no result
004a5ceb  call   FUN_00420290                  ; hands the record back
004a5cf0  pop esi / pop ebp / ret 0x4
```

## What belongs to it

- The three calls in the action are the Cancel action of controls.md:144: "Cancel (`0x4a5040`): restores the copy, closes
  UI 0xb and goes back to the menu (`FUN_0047e090(0, 1)`)". The listing at `0x4a5040` has the same three in the same order
  (`call FUN_00469d50`, then `mov edx,1 / push 0 / lea ecx,[edx+0xa] / call FUN_00455f20`, then `mov edx,1 / xor ecx,ecx`
  and a jump into `FUN_0047e090`). The sound is the only instruction this row adds.
- `FUN_00469d50` copies 0x11d dwords from `0x7a6b18` to `0x7a6f90`, which controls.md:20 names as the copy Cancel goes back
  to, and then tail-calls `FUN_004694a0`. Hooked at its entry this oracle sees the call but not that tail call.
- `FUN_0047e090` closes the UIs listed in `0x713058` and remembers those it closed (menu.md:19); controls.md:144 reads the
  `(0, 1)` pair here as going back to the menu. Which sound id 1 names is not established by this trace.

## Oracle notes

`tools/emu/controls_esc_key_cancel_edit.py` runs the real function with `FUN_0044da30`, `FUN_00469d50`, `FUN_00455f20`,
`FUN_0047e090`, `FUN_004b9a00` and `FUN_00420290` hooked, so the restore's tail call stays out of the picture. Its
observations are the hook events with each callee's arguments, the record block including the case's lParam word, the word
at `DAT_0x724728` read back, and EAX, EBP with ESP where `ret 4` leaves it. The sweep crosses the leave flag with both
values of that word plus a third one, and with lParam carrying or lacking bit 30. Twenty-three mutants cover the gate call
not made and its inversion, each field write, the re-arm comparison being skipped or inverted, the write landing as 0 or as
the sentinel, the repeat test dropped or inverted, each of the three calls skipped, the UI id and its EDX given zero, the
menu's two parameters swapped, the menu call ordered before the closing one, the sound skipped or given id 0, and EBP not
restored.

```sh
cd tools/emu
.venv/bin/python controls_esc_key_cancel_edit.py --exe /path/to/game.exe --mutation-check
```