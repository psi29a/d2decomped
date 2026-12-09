# A short row that picks which constant reaches the controls screen's leave path

`FUN_004a6350` (region 0x4a6350..0x4a639c, `int3` padding after it) takes one stack argument, a message record, and
returns with `ret 4`. Its shape matches the row at 0x4a6310 with one difference: the constant it hands to the leave path
comes from a word in the record.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x4a6350` | `controls_mouse_leave_message` | One stack argument (`ret 4`), a message record. `FUN_0044da30()` non-zero: `[record+0x18] = 0` and return. Otherwise it reads the word at `[+0xa]`, calls the controls screen's leave path with ECX = 0x101 for that word equal to 1 and 0x102 for 2, calls nothing for any other value of it, then ends with `[+0x18] = 1`, `[+0x1c] = 0` and `FUN_00420290(record)` | no direct call site; one absolute pointer at `.data` VA 0x724788 | no counterpart located; d2d routes its own events (`apps/d2d/frontend`) |

## The disassembly

```asm
004a6350  push ebp / mov ebp,esp
004a6353  call   FUN_0044da30                  ; DAT_0x7a0620, the flag net-join.md:1041 calls the leave flag
004a6358  test   eax,eax
004a635a  je     unmarked
004a635c  mov    eax,[ebp+0x8]                 ; the record; it comes back in EAX on this exit
004a635f  mov    [eax+0x18],0x0                ; left unmarked, and nothing else runs
004a6366  pop ebp / ret 0x4
unmarked:                                      ; 0x4a636a
004a636a  push   esi
004a636b  mov    esi,[ebp+0x8]                 ; the record
004a636e  movzx  eax,word ptr [esi+0xa]        ; a word of the record, read zero-extended
004a6372  sub    eax,0x1
004a6375  je     one                           ; that word is 1: the call runs with 0x101
004a6377  sub    eax,0x1                       ; two subtractions, so the second compare is against 2
004a637a  jne    marked                        ; anything else: the call is skipped
004a637c  mov    ecx,0x102                     ; that word was 2
004a6381  jmp    0x4a6388
one:                                           ; 0x4a6383
004a6383  mov    ecx,0x101                     ; that word was 1
004a6388  call   FUN_004a6260                  ; the controls screen's leave path (see below)
marked:                                        ; 0x4a638d
004a638d  push   esi                           ; for the notify
004a638e  mov    [esi+0x18],0x1                ; handled
004a6395  mov    [esi+0x1c],0x0                ; no result
004a639c  call   FUN_00420290                  ; hands it back
004a63a1  pop esi / pop ebp / ret 0x4
```

## What belongs to it

- `FUN_004a6260` is the leave path, and its body gives both rows their weight: at 0x4a6260 it calls `d2d_keyconfig_assign`
  (`0x469c20`) with ECX set to the first dword of the selected row of the table at `DAT_0x724264` and EDX from
  `DAT_0x7246d4`; on a non-zero result it unregisters four control tables through `FUN_00451e10`, calls
  `window_controls_set` (`0x454980`) and clears `DAT_0x7c02b8`. See `controls-leave-path-message.md` for that reading.
- Only the word at +0xa of the record feeds this row, and only its value 1 or 2 does so. For any other value the function
  marks the record handled without asking the leave path anything; two rows in a neighbouring block take a single constant
  argument for a fixed message code, so the mapping here is the one that varies with the input.

## Where this row is reached from

A pointer to `FUN_004a6350` sits at `.data` VA 0x724788, with the dword 0x20b immediately before it, in the same block whose
other entries pair 0x201 and 0x204 with `FUN_004a6000`, 0x100 and 0x104 with `FUN_004a60b0`, 0x101 and 0x105 with
`FUN_004a61a0`, 0x207 with `FUN_004a6310` and 0x20a with `FUN_004a63b0`. No instruction embeds that block's base as an
immediate, so the code that walks it was not located in this trace; what those leading dwords look like is a table of
message codes paired with handlers.

## Oracle notes

`tools/emu/controls_mouse_leave_message.py` runs the real function with `FUN_0044da30`, `FUN_004a6260` and `FUN_00420290`
hooked, so the leave path's own state changes stay out of scope. Its observations are the hook events including the call's
ECX, the record block, and EAX, EBP with ESP where `ret 4` leaves it. The fixed cases carry words 1, 2 and the values
beside them, plus 0x8001 so a byte-wide read of +0xa would be caught, and 0xFFFF. Fourteen mutants cover the gate call not
made and its inversion, each field write, the leave-path call dropped, an index read as a byte, a word shifted by one before
the compare, the argument forced to 0x100 (the value `FUN_004a6310` uses) and to the opposite constant; the run catches
those fourteen on seeds 1, 5, 6 and 12.

```sh
cd tools/emu
.venv/bin/python controls_mouse_leave_message.py --exe /path/to/game.exe --mutation-check
```