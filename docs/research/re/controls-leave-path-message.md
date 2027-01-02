# A short row that asks the controls screen for its leave path with one constant argument

`FUN_004a6310` (region 0x4a6310..0x4a634f, `int3` padding after it) takes one stack argument, a message record, and
returns with `ret 4`. It is 63 bytes of code: the leave flag gates entry, one call follows with a constant in ECX, then the
record is marked handled and handed back.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x4a6310` | `controls_leave_path_message` | One stack argument (`ret 4`), a message record. `FUN_0044da30()` non-zero: `[record+0x18] = 0` and return. Otherwise it calls the controls screen's leave path with ECX = 0x100, uses neither that callee's result nor any input of the record, and ends with `[+0x18] = 1`, `[+0x1c] = 0` and `FUN_00420290(record)`. XrefsTo: no direct call site; one absolute pointer at `.data` VA 0x724734 | no counterpart located; d2d routes its own events (`apps/d2d/frontend`) |

## The disassembly

```asm
004a6310  push ebp / mov ebp,esp
004a6313  call   FUN_0044da30                  ; DAT_0x7a0620, the flag net-join.md:1041 calls the leave flag
004a6318  test   eax,eax
004a631a  je     unmarked
004a631c  mov    eax,[ebp+0x8]                 ; the record; it comes back in EAX on this exit
004a631f  mov    [eax+0x18],0x0                ; left unmarked, and nothing else runs
004a6326  pop ebp / ret 0x4
unmarked:                                      ; 0x4a632a
004a632a  mov    ecx,0x100                     ; a constant: the only value this function puts in ECX
004a632f  call   FUN_004a6260                  ; the controls screen's leave path (see below)
004a6334  mov    eax,[ebp+0x8]                 ; the record; the callee's result is not read here
004a6337  push   eax                           ; for the notify
004a6338  mov    [eax+0x18],0x1                ; handled
004a633f  mov    [eax+0x1c],0x0                ; no result
004a6346  call   FUN_00420290                  ; hands it back
004a634b  pop ebp / ret 0x4
```

## What belongs to it

- `FUN_004a6260` is the leave path, and its body is what gives this row weight. At 0x4a6260 it calls `d2d_keyconfig_assign`
  (`0x469c20`, a function our repo has already verified against d2d) with ECX set to the first dword of the selected row of
  the table at `DAT_0x724264` and EDX from `DAT_0x7246d4`; on a non-zero result it unregisters four control tables through
  `FUN_00451e10` at 0x724738, 0x72478c, 0x724780 and 0x72472c, calls `window_controls_set` (`0x454980`) and clears
  `DAT_0x7c02b8`. On a zero result it takes an output word from its own frame into `DAT_0x7c02c4` and stores the result of
  a call through `ds:0x6cc260` at `DAT_0x7c02c8`. Those four addresses are the ones `keyconfig_open_windows`
  (`FUN_004a5d00`) registers, so this pair is the screen's open and close.
- The constant 0x100 is this row's only input into that path; nothing in the record feeds it. What distinguishes it from
  the neighbouring rows' constants is not established by this trace.

## Where this row is reached from

A pointer to `FUN_004a6310` sits at `.data` VA 0x724734, with the dword 0x207 immediately before it. The block runs on:
0x201 and 0x204 both pair with `FUN_004a6000`, 0x100 and 0x104 with `FUN_004a60b0`, 0x101 and 0x105 with `FUN_004a61a0`,
0x20b with `FUN_004a6350` (the next item of this queue) and 0x20a with `FUN_004a63b0`. No instruction embeds the block's
base as an immediate, so the code that walks it was not located in this trace; what those leading dwords look like is a
table of message codes paired with handlers.

`FUN_004a60b0` (WM_KEYDOWN / WM_SYSKEYDOWN, `ret 4`) and `FUN_004a61a0` (WM_KEYUP / WM_SYSKEYUP, `ret 4`) are the two
keyboard capture rows: both gate on `FUN_0044da30()` (leaving `msg+0x18 = 0`), assign through `FUN_00469c20` using row
`DAT_007c02b0` of `DAT_00724264` and slot `DAT_007246d4`, close via `FUN_004a5d70(1)` with sound 2 (`FUN_004b9a00`),
store any non-zero conflict word at `DAT_007c02c4` with `GetTickCount()` at `DAT_007c02c8`, and take the message via
`FUN_00420290`. `FUN_004a60b0` skips key repeats (`msg+0xc & 0x40000000`), cancels on Escape (`0x1b`, sound 1, clearing
`DAT_00724728 = 0`), and clears `DAT_00724728 = 0` when Enter (`0x0d`), Delete (`0x2e`), Backspace (`0x08`) or Space
(`0x20`) is accepted (otherwise setting `DAT_00724728 = 1`); `FUN_004a61a0` ignores key-up once while `DAT_00724728 == 0`
(setting it to 1). Oracle: `tools/emu/controls_key_assign.py --mutation-check` (13 cases, 8 target mutations).

## Oracle notes

`tools/emu/controls_leave_path_message.py` runs the real function with `FUN_0044da30`, `FUN_004a6260` and `FUN_00420290`
hooked, so the leave path's own state changes stay out of scope. Its observations are the hook events including the call's
ECX, the record block, and EAX, EBP with ESP where `ret 4` leaves it. Eleven mutants cover the gate call not made and its
inversion, each field write, the leave-path call dropped, its argument given 0x101 or 0, the notify dropped, and EBP not
restored; the run catches those eleven on seeds 1, 5, 6 and 12.

```sh
cd tools/emu
.venv/bin/python controls_leave_path_message.py --exe /path/to/game.exe --mutation-check
```