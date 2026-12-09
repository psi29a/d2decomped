# The left-arrow row of the controls screen flips a word and plays a sound only when it does

`FUN_004a5b30` (region 0x4a5b30..0x4a5b89, `int3` padding after it) takes one stack argument, a message record, and
returns with `ret 4`. It is row 7 of the thirteen-row table at `.data` VA 0x6d60c0: kind 3 (key down), code 0x25 =
VK_LEFT.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x4a5b30` | `controls_left_key_latch_toggle` | One stack argument (`ret 4`), a message record. `FUN_0044da30()` non-zero: `[record+0x18] = 0` and return. Otherwise when `DAT_0x7246d4` is 0 it sets that word to 1, calls the sound start `FUN_004b9a00(ECX = 1, EDX = 0, three zero words)`; with the word already 1 neither happens. Both routes end with `[+0x18] = 1`, `[+0x1c] = 0` and `FUN_00420290(record)`. XrefsTo: no direct call site; one absolute pointer at `.data` VA 0x6d6114 | no counterpart located; d2d routes its own key events (`apps/d2d/session/input.cpp`) |

## The disassembly

```asm
004a5b30  push ebp / mov ebp,esp
004a5b33  call   FUN_0044da30                  ; DAT_0x7a0620, the flag net-join.md:1041 calls the leave flag
004a5b38  test   eax,eax
004a5b3a  je     main
004a5b3c  mov    eax,[ebp+0x8]                 ; the record; it comes back in EAX on this exit
004a5b3f  mov    [eax+0x18],0x0                ; left unmarked, and nothing else runs
004a5b46  pop ebp / ret 0x4
main:
004a5b4a  cmp    dword ptr ds:0x7246d4,0x0     ; that word against zero
004a5b51  jne    marked                        ; already the other value
004a5b53  push   0x0
004a5b55  push   0x0
004a5b57  xor    edx,edx
004a5b59  push   0x0                           ; three stack words; that callee is ret 0xc
004a5b5b  lea    ecx,[edx+0x1]                 ; ECX = 1, EDX = 0: the sound start with id 1
004a5b5e  mov    dword ptr ds:0x7246d4,0x1     ; now 1, so the next press takes the other branch
004a5b68  call   FUN_004b9a00
marked:
004a5b6d  mov    eax,[ebp+0x8]
004a5b70  push   eax                           ; the record, for the notify
004a5b71  mov    [eax+0x18],0x1                ; handled
004a5b78  mov    [eax+0x1c],0x0                ; no result
004a5b7f  call   FUN_00420290                  ; hands the record back
004a5b84  pop ebp / ret 0x4
```

## What belongs to it

- The sibling row for VK_RIGHT, `FUN_004a5b90`, is the mirror of this one: it tests the same word against 1, sets it to
  0 and plays the same sound id. So the two keys alternate that word between 0 and 1 rather than each driving their own
  state. Which state `DAT_0x7246d4` names for this screen is not established by this trace beyond that pair.
- `FUN_004a4ad0`, the controls dispatcher, compares a value against it at 0x4a4fb1 (`cmp edi,[ds:0x7246d4]`), and sets
  `DAT_0x7c0280` around its own dispatch; both words sit in the region controls_init initialises.
- `FUN_004b9a00` is the sound start (`ret 0xc`, id in ECX; names.tsv rows for its callers). This call passes id 1; which
  sound that index names is not established by this trace.

## Oracle notes

`tools/emu/controls_left_key_latch_toggle.py` runs the real function with `FUN_0044da30`, `FUN_004b9a00` and
`FUN_00420290` hooked, so a case reports whether the sound ran (with its arguments), `DAT_0x7246d4` read back against a
sentinel preset, the record block and EAX with EBP. The sweep holds the word at 0, at 1 and at a third value it must
leave alone, each under both gate answers; the fifteen mutants cover the dropped gate call and its inversion, the three
field writes, the comparison being skipped or inverted, the word written as the matched value or left as it was, the
sound skipped or given id 0, and EBP's restore.

```sh
cd tools/emu
.venv/bin/python controls_left_key_latch_toggle.py --exe /path/to/game.exe --mutation-check
```