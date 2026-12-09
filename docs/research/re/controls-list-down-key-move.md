# The down-arrow row walks the controls list past its gaps and plays a sound when the selection moves

`FUN_004a5ab0` (region 0x4a5ab0..0x4a5b29, `int3` padding after it) takes one stack argument, a message record, and
returns with `ret 4`. It is row 5 of the thirteen-row table at `.data` VA 0x6d60c0: kind 3 (key down), code 0x28 =
VK_DOWN.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x4a5ab0` | `controls_list_down_key_move` | One stack argument (`ret 4`), a message record. `FUN_0044da30()` non-zero: `[record+0x18] = 0` and return. Otherwise it keeps the selection `DAT_0x7c02b0` in EDI, steps through `FUN_004a45c0(1)` while the row it lands on has 0x39 as its first dword (ten bytes a row), then calls the sound start `FUN_004b9a00(ECX = 1, EDX = 0, three zero words)` when the selection moved, and finishes with `[+0x18] = 1`, `[+0x1c] = 0` and `FUN_00420290(record)`. XrefsTo: no direct call site; one absolute pointer at `.data` VA 0x6d60f8 | no counterpart located; d2d moves its own list (`apps/d2d/panels/controls.cpp`) |

## The disassembly

```asm
004a5ab0  push ebp / mov ebp,esp
004a5ab3  call   FUN_0044da30                  ; DAT_0x7a0620, the flag net-join.md:1041 calls the leave flag
004a5ab8  test   eax,eax
004a5aba  je     main
004a5abc  mov    eax,[ebp+0x8]                 ; the record; it comes back in EAX on this exit
004a5abf  mov    [eax+0x18],0x0                ; left unmarked, and nothing else runs
004a5ac6  pop ebp / ret 0x4
main:
004a5aca  push   esi
004a5acb  mov    esi,[ds:0x724264]             ; the active rows table (controls_init picks 0x724468 or 0x724268)
004a5ad1  push   edi
004a5ad2  mov    edi,[ds:0x7c02b0]             ; the selection, kept so a change can be told later
004a5ad8  jmp    head                          ; a do-while whose test sits at its end (the six bytes at
                                               ; 0x4a5ada are padding: "lea ebx,[ebx]" is not the path into head)
head:                                          ; 0x4a5ae0
004a5ae0  mov    ecx,0x1                       ; step by one row
004a5ae5  call   FUN_004a45c0                  ; the selection's own move (see below)
004a5aea  mov    eax,[ds:0x7c02b0]             ; read back; that callee wrote the selection
004a5aef  lea    ecx,[eax+eax*4]               ; row * 5
004a5af2  cmp    [esi+ecx*2],0x39              ; so ten bytes a row, and 0x39 is that table's gap marker
004a5af6  je     head                          ; a gap row: step again
004a5af8  cmp    edi,eax                       ; did the selection move?
004a5afa  pop edi / pop esi
004a5afc  je     marked
moved:
004a5afe  push   0x0
004a5b00  push   0x0
004a5b02  xor    edx,edx
004a5b04  push   0x0                           ; three stack words; that callee is ret 0xc
004a5b06  lea    ecx,[edx+0x1]                 ; ECX = 1, EDX = 0: the sound start with id 1
004a5b09  call   FUN_004b9a00
marked:
004a5b0e  mov    eax,[ebp+0x8]
004a5b11  push   eax                           ; the record, for the notify
004a5b12  mov    [eax+0x18],0x1                ; handled
004a5b19  mov    [eax+0x1c],0x0                ; no result
004a5b20  call   FUN_00420290                  ; hands the record back
004a5b25  pop ebp / ret 0x4
```

## What belongs to it

- The gap marker 0x39 is that table's own: d2d's `Action` enum (apps/d2d/input/keyconfig.hpp) ends at `kCount = 0x38`
  and names 0x39 as "a list's gap", which matches a row of this screen's list being stepped over rather than selected.
- `FUN_004a45c0` is not claimed here; its body does the selection arithmetic (it reads `DAT_0x7c0274`, writes
  `DAT_0x7c02b0`, clamps, and moves the scroll through `FUN_004a44c0`). The sibling row for VK_UP, `FUN_004a5a40`, calls
  it with ECX = -1 (`or ecx,0xffffffff` at 0x4a5a68), which is what fixes the direction of this one's count of +1.
- `DAT_0x724264` is the pointer to the active rows table. Two stores inside `FUN_004a43e0` write it: 0x4a4437 sets it
  to 0x724468 (expansion) and 0x4a449b sets it to 0x724268 (classic), the two tables controls_init reads
  (ui-module-frontier.md:62).
- `FUN_004b9a00` is the sound start (`ret 0xc`, id in ECX; names.tsv rows for its callers, and ui-module-frontier.md).
  This call passes id 1; which sound that index names is not established by this trace.

## Oracle notes

`tools/emu/controls_list_down_key_move.py` runs the real function with `FUN_0044da30`, `FUN_004b9a00` and
`FUN_00420290` hooked, and stands in for `FUN_004a45c0` by moving the selection one row per call, clamped at a limit
the case supplies. Its observations are therefore the loop itself: each step's count and the selection it saw, whether
the sound ran and with which arguments, the record block, and EAX, ESI, EDI and EBP. The sweep uses tables whose rows
are gaps in places (with the row at the clamp left as a real one, so the walk ends) and a starting selection off the
first row; the sixteen mutants cover the dropped gate call, its inversion, each field write, the step count, the gap
marker's value, the row scale, the change test, the sound skipped or given id 0, the clamp not applied, and the three
register restores.

```sh
cd tools/emu
.venv/bin/python controls_list_down_key_move.py --exe /path/to/game.exe --mutation-check
```