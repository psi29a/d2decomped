# The return row opens the binding for the selected row, then arms again

`FUN_004a5f70` (region 0x4a5f70..0x4a5ff5, `int3` padding after it) takes one stack argument, a message record, and
returns with `ret 4`. One row of the thirteen-row table at `.data` VA 0x6d60c0 points at it: kind 3 (key down), code
0xd = VK_RETURN.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x4a5f70` | `controls_enter_key_open_binding` | One stack argument (`ret 4`), a message record. `FUN_0044da30()` non-zero: `[record+0x18] = 0` and return, on an exit before the first `PUSH ESI`. Otherwise when `DAT_0x724728` is 0 it writes 1 there and runs nothing else. For any other value it tests bit 30 of `[record+0xc]`, then reads the selected row out of the table at `DAT_0x724264`: when that row's first dword is the gap marker 0x39 both calls are skipped and the word stays put. Otherwise it calls `keyconfig_open_windows()`, the sound start `FUN_004b9a00(ECX = 2, EDX = 0, three zero words)`, and writes `DAT_0x724728 = 0`. Whichever route it took ends with `[+0x18] = 1`, `[+0x1c] = 0` and `FUN_00420290(record)`. XrefsTo: no direct call site; one absolute pointer in that table | the open is `keyconfig_open_windows`, whose only caller ui-module-frontier.md:119 records; d2d routes its own key events (`apps/d2d/session/input.cpp`) |

## The disassembly

```asm
004a5f70  push ebp / mov ebp,esp
004a5f73  call   FUN_0044da30                  ; DAT_0x7a0620, the flag net-join.md:1041 calls the leave flag
004a5f78  test   eax,eax
004a5f7a  je     unmarked
004a5f7c  mov    eax,[ebp+0x8]                 ; the record; it comes back in EAX on this exit
004a5f7f  mov    [eax+0x18],0x0                ; left unmarked, and nothing else runs
004a5f86  pop ebp / ret 0x4
unmarked:                                      ; 0x4a5f8a
004a5f8a  cmp    dword ptr ds:0x724728,0x0     ; controls.md:131 calls this word the re-arm state of Enter, Delete and Esc
004a5f91  push   esi                           ; below that compare, so both routes keep it balanced at the end
004a5f92  mov    esi,[ebp+0x8]                 ; the record, for the marked exit
004a5f95  je     armed                         ; a press with the word at zero takes this and does nothing else
004a5f97  test   [esi+0xc],0x40000000          ; bit 30 of lParam: controls.md:196 reads it as auto-repeat
004a5f9e  jne    marked                        ; a repeat skips both calls
004a5fa0  mov    eax,ds:0x7c02b0               ; the selection
004a5fa5  mov    edx,ds:0x724264               ; the rows table; controls_init picks 0x724468 or 0x724268
004a5fab  lea    ecx,[eax+eax*4]               ; row * 5
004a5fae  cmp    [edx+ecx*2],0x39              ; ten bytes a row, and 0x39 is that table's gap marker
004a5fb2  je     marked                        ; a gap row: neither call runs and the word stays put
004a5fb4  call   FUN_004a5d00                  ; keyconfig_open_windows (its body is not claimed here)
004a5fb9  push   0x0
004a5fbb  push   0x0
004a5fbd  xor    edx,edx
004a5fbf  push   0x0                           ; three stack words; that callee is ret 0xc
004a5fc1  lea    ecx,[edx+0x2]                 ; ECX = 2, EDX = 0: the sound start with id 2
004a5fc4  call   FUN_004b9a00
004a5fc9  mov    dword ptr ds:0x724728,0x0     ; arms again, which is where controls.md:131's sentence ends up
004a5fd3  jmp    marked
armed:                                         ; 0x4a5fd5
004a5fd5  mov    dword ptr ds:0x724728,0x1     ; the re-arm press
marked:                                        ; 0x4a5fdf
004a5fdf  push   esi                           ; the record, for the notify
004a5fe0  mov    [esi+0x18],0x1                ; handled
004a5fe7  mov    [esi+0x1c],0x0                ; no result
004a5fee  call   FUN_00420290                  ; hands the record back
004a5ff3  pop esi / pop ebp / ret 0x4
```

## What belongs to it

- This row shares `DAT_0x724728` with `controls_delete_key_clear_binding` (the delete and backspace rows) and
  `controls_esc_key_cancel_edit`, both of which leave that word alone once they act. Only this one writes it back to zero
  after acting, so across the three rows a press that acts toggles it: 0 to 1 on the first press, then 0 again once Enter
  has opened something. controls.md:131 says Enter acts only on a fresh press and that after an edit ends with Enter the
  next press only re-arms; that reading is what the two writes of this row produce.
- The gap check here reads the same table `controls_list_down_key_move` walks, ten bytes a row with 0x39 as the marker for
  a row the arrow walk steps over. So pressing Enter while the selection sits on a gap row does nothing beyond marking the
  record handled.
- `keyconfig_open_windows` (0x4a5d00) is unclaimed here; ui-module-frontier.md:119 records `FUN_004a5e60` as its only other
  caller, and that row reaches it on the mouse's edit path. Which sound id 2 names is not established by this trace.

## Oracle notes

`tools/emu/controls_enter_key_open_binding.py` runs the real function with `FUN_0044da30`, `keyconfig_open_windows`,
`FUN_004b9a00` and `FUN_00420290` hooked, and installs a stand-in rows table at the pointer `DAT_0x724264` holds so the row
read stays inside one allocation; the rows at even indices in it are gaps. Its observations are the hook events, the record
block including the case's lParam word, the word at `DAT_0x724728` read back, and EAX, EBP with ESP where `ret 4` leaves it.
The sweep crosses the leave flag with both values of that word plus a third one, with lParam carrying or lacking bit 30, and
with the selection on a gap row or a real one. Twenty-two mutants cover the gate call not made and its inversion, each field
write, the re-arm comparison being skipped or inverted, both of that word's writes landing wrong or missing, the repeat test
dropped or inverted, the gap check dropped or compared against 0x38, a wrong row scale, the open or the sound skipped, the
sound given id 0, and EBP not restored.

```sh
cd tools/emu
.venv/bin/python controls_enter_key_open_binding.py --exe /path/to/game.exe --mutation-check
```