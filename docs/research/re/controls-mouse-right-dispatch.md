# The right-button rows clear that flag word before handing the cursor point to the dispatcher

`FUN_004a5f10` (region 0x4a5f10..0x4a5f70, `int3` padding after it) takes one stack argument, a message record, and
returns with `ret 4`. Two rows of the thirteen-row table at `.data` VA 0x6d60c0 point at it: kind 0 with code 0x202
(right button down) and kind 0 with code 0x205 (right button up).

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x4a5f10` | `controls_mouse_right_dispatch` | One stack argument (`ret 4`), a message record. `FUN_0044da30()` non-zero: `[record+0x18] = 0` and return. Otherwise it zero-extends the two cursor words into EBX and EDI, calls `FUN_004a5e60(EAX = the +0xe word)`, then stores `DAT_0x7c0280 = 0` and calls the controls dispatcher with the two words (`[esp+4]` the +0xc one), and ends with `[+0x18] = 1`, `[+0x1c] = 0` and `FUN_00420290(record)`. XrefsTo: no direct call site; two absolute pointers in that table | `FUN_004a5e60` is the caller ui-module-frontier.md:119 lists for `keyconfig_open_windows`; d2d routes its own mouse events (`apps/d2d/session/input.cpp`) |

## The disassembly

```asm
004a5f10  push ebp / mov ebp,esp
004a5f13  call   FUN_0044da30                  ; DAT_0x7a0620, the flag net-join.md:1041 calls the leave flag
004a5f18  test   eax,eax
004a5f1a  je     unmarked
004a5f1c  mov    eax,[ebp+0x8]                 ; the record; it comes back in EAX on this exit
004a5f1f  mov    [eax+0x18],0x0                ; left unmarked, and nothing else runs
004a5f26  pop ebp / ret 0x4
unmarked:                                      ; 0x4a5f2a
004a5f2a  push   ebx
004a5f2b  push   esi
004a5f2c  mov    esi,[ebp+0x8]                 ; the record
004a5f2f  movzx  ebx,word ptr [esi+0xc]        ; its lower word
004a5f33  push   edi
004a5f34  movzx  edi,word ptr [esi+0xe]        ; its upper word
004a5f38  mov    eax,edi                       ; the +0xe word, as that callee's argument
004a5f3a  call   FUN_004a5e60                  ; reaches keyconfig_open_windows on one of its paths (see below)
004a5f3f  push   edi                           ; so the dispatcher sees the +0xc word at [esp+4], as FUN_004a5980 does
004a5f40  push   ebx
004a5f41  mov    dword ptr ds:0x7c0280,0x0     ; zero here; FUN_004a5980 stores 1 before its own dispatch
004a5f4b  call   FUN_004a4ad0                  ; the controls dispatcher (controls-mouse-handled.md)
004a5f50  push   esi                           ; the record, for the notify
004a5f51  mov    [esi+0x18],0x1                ; handled
004a5f58  mov    [esi+0x1c],0x0                ; no result
004a5f5f  call   FUN_00420290                  ; hands the record back
004a5f64  pop edi / pop esi / pop ebx / pop ebp / ret 0x4
```

## What belongs to it

- `FUN_004a5e60` is unclaimed here; what its listing shows is enough to place it. At 0x4a5e60 it returns without touching
  state while `DAT_0x7c0288` is zero, and otherwise runs `controls_release_match` (`FUN_004a4a10`) before calling
  `keyconfig_open_windows` (`FUN_004a5d00`) with three zero words, then the sound start with id 2 when the row under the
  selection carries something other than the gap marker 0x39. ui-module-frontier.md:119 records it as that function's only
  caller, which is what ties this row to opening an edit rather than to moving the selection.
- `DAT_0x7c0280` gets a zero from this row and a one from `FUN_004a5980`, the two left-button rows (controls-mouse-handled.md:28),
  and the dispatcher reads it at 0x4a4b7f, 0x4a4ba3 and five more sites. What the difference between them decides is not
  established here; both words sit in the region `controls_init` initialises.

## Oracle notes

`tools/emu/controls_mouse_right_dispatch.py` runs the real function with `FUN_0044da30`, `FUN_004a5e60`, `FUN_004a4ad0`
and `FUN_00420290` hooked, and presets `DAT_0x7c0280` to a sentinel so "written zero" is distinguishable from "left
alone". Its observations are the hook events with each callee's arguments (the edit-path call reports EAX), the record
block, that flag word read back, and EAX, ESI, EBP with ESP where `ret 4` leaves it. The sweep crosses the leave flag with
cursor words chosen from a set that has their top bit set on either side of the zero extension. Sixteen mutants cover the
gate call not made and its inversion, the unmarked write, the edit-path call dropped or given the other word, the
dispatcher reordered before it or dropped or given its arguments swapped, sign extension in place of MOVZX, the flag left
alone or written as one, each field write, the notify dropped, and EBP not restored.

```sh
cd tools/emu
.venv/bin/python controls_mouse_right_dispatch.py --exe /path/to/game.exe --mutation-check
```