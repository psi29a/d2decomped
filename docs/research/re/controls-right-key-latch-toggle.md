# The right-arrow row unwinds the controls screen's latch word on its first press

`FUN_004a5b90` (region 0x4a5b90..0x4a5be9, `int3` padding after it) takes one stack argument, a message record, and
returns with `ret 4`. It is row 8 of the thirteen-row table at `.data` VA 0x6d60c0: kind 3 (key down), code 0x27 =
VK_RIGHT.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x4a5b90` | `controls_right_key_latch_toggle` | One stack argument (`ret 4`), a message record. `FUN_0044da30()` non-zero: `[record+0x18] = 0` and return. Otherwise when the word at `DAT_0x7246d4` equals 1 that word is written as 0 and the sound start `FUN_004b9a00(ECX = 1, EDX = 0, three zero words)` runs; any other value does neither. Either route ends with `[+0x18] = 1`, `[+0x1c] = 0` and `FUN_00420290(record)`. XrefsTo: no direct call site; one absolute pointer in the table | no counterpart located; d2d routes its own key events (`apps/d2d/session/input.cpp`) |

## The disassembly

```asm
004a5b90  push ebp / mov ebp,esp
004a5b93  call   FUN_0044da30                  ; DAT_0x7a0620, the flag net-join.md:1041 calls the leave flag
004a5b98  test   eax,eax
004a5b9a  je     unmarked
004a5b9c  mov    eax,[ebp+0x8]                 ; the record; it comes back in EAX on this exit
004a5b9f  mov    [eax+0x18],0x0                ; left unmarked, and nothing else runs
004a5ba6  pop ebp / ret 0x4
unmarked:
004a5baa  cmp    dword ptr ds:0x7246d4,0x1     ; that word against 1
004a5bb1  jne    marked                        ; already the other value: no sound and no write
004a5bb3  push   0x0
004a5bb5  push   0x0
004a5bb7  xor    edx,edx
004a5bb9  push   0x0                           ; three stack words; that callee is ret 0xc
004a5bbb  lea    ecx,[edx+0x1]                 ; ECX = 1, EDX = 0: the sound start with id 1
004a5bbe  mov    dword ptr ds:0x7246d4,0x0     ; and it now holds 0, so the next press takes the other branch
004a5bc8  call   FUN_004b9a00
marked:
004a5bcd  mov    eax,[ebp+0x8]
004a5bd0  push   eax                           ; the record, for the notify
004a5bd1  mov    [eax+0x18],0x1                ; handled
004a5bd8  mov    [eax+0x1c],0x0                ; no result
004a5bdf  call   FUN_00420290                  ; hands the record back
004a5be4  pop ebp / ret 0x4
```

## What belongs to it

- This row is the mirror of `FUN_004a5b30` (controls-left-key-latch-toggle.md), the left arrow: the same word, the same
  sound id, and the tests swapped, so one compares against 0 and writes 1 while this one compares against 1 and writes 0.
  Together the two rows move `DAT_0x7246d4` between those two values, which is what makes it a latch rather than a counter.
- The word has other readers: 0x4a4a62 inside `controls_release_match` (`FUN_004a4a10`) compares EAX with it and returns
  whether they match, and 0x4a4fb1 compares EDI with it while `DAT_0x7c02b8` is zero. What those two comparisons decide on
  the screen is not established here.
- Inside `FUN_004a4ad0`, which T221's row names as the controls dispatcher, the block at 0x4a4c18..0x4a4c63 keeps a copy
  of the word in EBP-0x4 and of the selection in ESI across two helper calls. At 0x4a4c46 it writes EAX — the value that
  holds after the call at 0x4a4c3b — into the word; then, when the row under the new selection carries the gap marker
  0x39, it restores both from those copies at 0x4a4c5d and 0x4a4c63. So that write only sticks on a row that is not a gap.
- `FUN_004b9a00` is the sound start (`ret 0xc`, id in ECX). This call passes id 1, the same id as its mirror row; which
  sound that index names is not established by this trace.

## Oracle notes

`tools/emu/controls_right_key_latch_toggle.py` runs the real function with `FUN_0044da30`, `FUN_004b9a00` and
`FUN_00420290` hooked, and presets the latch word from the case. Its observations are the hook events with the sound's
arguments, the record block, that word read back after the call, and EAX, EBP with ESP where `ret 4` leaves it. The sweep
puts the latch at 1 and at 0 with the gate on each side plus a third value the branch must leave alone. Fifteen mutants
cover the dropped or inverted gate call, the record's two field writes, the comparison being skipped or inverted, the
write landing as the sentinel, the word staying put, the sound skipped or given id 0, the notify dropped, and EBP not
restored.

```sh
cd tools/emu
.venv/bin/python controls_right_key_latch_toggle.py --exe /path/to/game.exe --mutation-check
```