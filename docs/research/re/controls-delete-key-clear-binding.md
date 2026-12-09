# The delete row clears one binding and re-arms on its first press after an edit

`FUN_004a5bf0` (region 0x4a5bf0..0x4a5c6d, `int3` padding after it) takes one stack argument, a message record, and
returns with `ret 4`. Two rows of the thirteen-row table at `.data` VA 0x6d60c0 point at it: kind 3 (key down) with code
0x2e = VK_DELETE, and kind 3 with code 0x8 = VK_BACK. Rows there are twelve bytes: the kind, the code, then the handler.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x4a5bf0` | `controls_delete_key_clear_binding` | One stack argument (`ret 4`), a message record. `FUN_0044da30()` non-zero: `[record+0x18] = 0` and return, on an exit that sits before the first `PUSH ESI`. Otherwise when `DAT_0x724728` is 0 it writes 1 there and runs nothing else. For any other value of that word it tests bit 30 of `[record+0xc]`: set, both calls are skipped; clear, it calls `FUN_00469d70(ECX = rows[selection]'s first dword, EDX = DAT_0x7246d4)` and then the sound start `FUN_004b9a00(ECX = 2, EDX = 0, three zero words)`. Whichever route it took ends with `[+0x18] = 1`, `[+0x1c] = 0` and `FUN_00420290(record)`. XrefsTo: no direct call site; two absolute pointers in that table | the clear is ported as `d2d_keyconfig_clear`; this row's glue has no counterpart located (`apps/d2d/panels/controls.cpp`) |

## The disassembly

```asm
004a5bf0  push ebp / mov ebp,esp
004a5bf3  call   FUN_0044da30                  ; DAT_0x7a0620, the flag net-join.md:1041 calls the leave flag
004a5bf8  test   eax,eax
004a5bfa  je     unmarked
004a5bfc  mov    eax,[ebp+0x8]                 ; the record; it comes back in EAX on this exit
004a5bff  mov    [eax+0x18],0x0                ; left unmarked, and nothing else runs (ESI is untouched here)
004a5c06  pop ebp / ret 0x4
unmarked:                                      ; 0x4a5c0a
004a5c0a  cmp    dword ptr ds:0x724728,0x0     ; controls.md:131 calls this word the re-arm state of Enter, Delete, Esc
004a5c11  push   esi                           ; below that compare, so both routes keep it balanced at the end
004a5c12  mov    esi,[ebp+0x8]                 ; the record, for the marked exit
004a5c15  je     armed                         ; a press with the word at zero takes this and does nothing else
004a5c17  test   [esi+0xc],0x40000000          ; bit 30 of lParam: controls.md:196 reads it as auto-repeat
004a5c1e  jne    marked                        ; a repeat skips both calls
004a5c20  mov    eax,ds:0x7c02b0               ; the selection
004a5c25  mov    edx,ds:0x7246d4               ; the list's other word (see controls_list_down_key_move.md)
004a5c2b  lea    ecx,[eax+eax*4]               ; row * 5
004a5c2e  mov    eax,ds:0x724264               ; the rows table; controls_init picks 0x724468 or 0x724268
004a5c33  mov    ecx,[eax+ecx*2]               ; so ten bytes a row, and ECX is that row's first dword
004a5c36  call   FUN_00469d70                  ; d2d_keyconfig_clear: __fastcall, ECX param_1, EDX param_2
004a5c3b  push   0x0
004a5c3d  push   0x0
004a5c3f  xor    edx,edx
004a5c41  push   0x0                           ; three stack words; that callee is ret 0xc
004a5c43  lea    ecx,[edx+0x2]                 ; ECX = 2, EDX = 0: the sound start with id 2
004a5c46  call   FUN_004b9a00
004a5c4b  jmp    marked
armed:                                         ; 0x4a5c4d
004a5c4d  mov    dword ptr ds:0x724728,0x1     ; the re-arm press: the word now says "consumed"
marked:                                        ; 0x4a5c57
004a5c57  push   esi                           ; the record, for the notify
004a5c58  mov    [esi+0x18],0x1                ; handled
004a5c5f  mov    [esi+0x1c],0x0                ; no result
004a5c66  call   FUN_00420290                  ; hands the record back
004a5c6b  pop esi / pop ebp / ret 0x4
```

## What belongs to it

- `FUN_00469d70` is the key-config clear, which d2d has already ported as `d2d_keyconfig_clear` at
  `apps/d2d/keyconfig.hpp:131` and cites in controls.md:68 ("Delete clears (function, slot)"). It walks the 114 records at
  `0x7a6f90`, ten bytes a record, and where its first parameter matches the record's first field and its second matches
  the other, writes 0xffff into the key word at +4.
- controls.md:131 puts this row with Enter and Esc in the group that acts only on a fresh press, and says that after an
  edit ends the next press only re-arms them through `0x724728`. The listing shows the same shape: a press while that word
  is zero writes 1 and runs nothing else.
- The second parameter it passes is `DAT_0x7246d4`, the word `FUN_004a5b30` (left arrow) sets to 1 and `FUN_004a5b90`
  (right arrow) sets to 0. controls.md:131 reads that pairing as Left picking slot 1 and Right picking slot 0, which is
  the slot parameter of the clear; this trace records the value it passes without claiming what else decides the screen.
- Sound id 2 goes with this row's pair of calls. Which sound that index names is not established by this trace.

## Oracle notes

`tools/emu/controls_delete_key_clear_binding.py` runs the real function with `FUN_0044da30`, `FUN_00469d70`,
`FUN_004b9a00` and `FUN_00420290` hooked, and installs a stand-in rows table at the pointer `DAT_0x724264` holds so the
row read stays inside one allocation. Its observations are the hook events with the clear's two parameters and the
sound's, the record block (with the case's own lParam word written in), the word at `DAT_0x724728` read back, and EAX,
EBP with ESP where `ret 4` leaves it. The sweep crosses the leave flag with both values of that word plus a third one,
and with lParam carrying or lacking bit 30. Nineteen mutants cover the gate call not made and its inversion, each field
write, the re-arm comparison being skipped or inverted, the write landing as 0 or as the sentinel, the repeat test dropped
or inverted, two wrong row scales, the slot parameter taken from the selection instead, the sound skipped or given id 0,
the notify dropped, and EBP not restored.

```sh
cd tools/emu
.venv/bin/python controls_delete_key_clear_binding.py --exe /path/to/game.exe --mutation-check
```