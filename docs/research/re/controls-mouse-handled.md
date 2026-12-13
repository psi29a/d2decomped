# A mouse message on the controls screen hands its cursor point to the controls dispatcher and marks handled

`FUN_004a5980` (0x4a5980..0x4a59cf, 80 bytes) takes one stack argument, a D2Win message record, and returns with
`ret 4`. It is registered for two of the mouse codes in its table: kind 0 with 0x201 (left button down) and 0x204
(right button up).

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x4a5980` | `controls_mouse_handled` | One stack argument (`ret 4`), a message record. `FUN_0044da30()` non-zero: `[record+0x18] = 0` and return, with no other call. Otherwise the two cursor words at +0xc and +0xe are pushed (each zero-extended by its `MOVZX`), `DAT_0x7c0280` is set to 1, `FUN_004a4ad0(x, y)` runs, then `[+0x18] = 1`, `[+0x1c] = 0` and `FUN_00420290(record)`. XrefsTo: no direct call site; two absolute pointers at `.data` VA 0x6d60c8 and 0x6d60e0, the rows for those two codes | no counterpart located; d2d routes its own mouse events (`apps/d2d/session/input.cpp`) |

## The disassembly

```asm
004a5980  push ebp / mov ebp,esp
004a5983  call   FUN_0044da30                  ; DAT_0x7a0620, the flag net-join.md:1041 calls the leave flag
004a5988  test   eax,eax
004a598a  je     main
004a598c  mov    eax,[ebp+0x8]                 ; the record; it comes back in EAX on this exit
004a598f  mov    [eax+0x18],0x0                ; left unmarked, and nothing else runs
004a5996  pop ebp / ret 0x4
main:
004a599a  push   esi
004a599b  mov    esi,[ebp+0x8]                 ; the record
004a599e  movzx  ecx,word ptr [esi+0xe]        ; the lower word of the pair
004a59a2  movzx  edx,word ptr [esi+0xc]        ; the upper one
004a59a6  push   ecx                           ; two stack words; the callee is ret 8 and cleans them
004a59a7  push   edx
004a59a8  mov    dword ptr ds:0x7c0280,0x1     ; set before the call it reads that word in
004a59b2  call   FUN_004a4ad0                  ; the controls dispatcher (ui-small-frontier.md:35)
004a59b7  push   esi                           ; the record, for the notify
004a59b8  mov    [esi+0x18],0x1                ; handled
004a59bf  mov    [esi+0x1c],0x0                ; no result
004a59c6  call   FUN_00420290                  ; hands the record back
004a59cb  pop esi / pop ebp / ret 0x4
```

The dispatcher's two arguments land at `[ebp+8]` and `[ebp+0xc]` of `FUN_004a4ad0`, which loads them into ESI and EBX
at 0x4a4af2 and 0x4a4aee; the pushes here are in the reverse order, so +0xc's word is the first argument. Nothing
else in this function reads or writes the record.

## What belongs to it

- The table it sits in starts at `.data` VA 0x6d60c0 and holds thirteen rows: kind 0 codes 0x201 and 0x204 (this
  handler), 0x202 and 0x205 (`FUN_004a5f10`, the pair it mirrors), then kind 3 for the arrow keys 0x26/0x28,
  0x25/0x27, Enter (0xd), Backspace (0x8) and Esc (0x1b), with `FUN_004a5ab0`, `FUN_004a5a40`, `FUN_004a5b30`,
  `FUN_004a5b90`, `FUN_004a5f70`, `FUN_004a5bf0` and `FUN_004a5c70` on them. Those addresses are the following items of
  this queue, so the table is one screen's message set rather than a grab bag.
- `window_controls_set` (`FUN_00454980`, names.tsv) installs it with `push 0xd` (thirteen rows) on window control 0xd,
  together with a one-row table at 0x6d6024 on control 1; the block at 0x455c86 removes both and then jumps to
  `FUN_004a5200`, which builds the screen's own objects before calling `controls_init` (`FUN_004a5190`,
  ui-module-frontier.md:62). The region those addresses sit in is what that doc places at the Configure Controls screen.
- `DAT_0x7c0280` is not a local of this function: `FUN_004a4ad0` reads it at 0x4a4b7f, 0x4a4ba3 and five more sites on
  its way in, and the sibling handler at 0x4a5f41 sets it back to 0. So this function opens that state for the call
  rather than reporting anything about it afterwards.

## Oracle notes

`tools/emu/controls_mouse_handled.py` runs the real function with `FUN_0044da30`, `FUN_004a4ad0` and `FUN_00420290`
hooked, so a case reports which calls ran (with both dispatcher arguments), the record block, `DAT_0x7c0280` read back
against a sentinel preset, and EAX, ESI and EBP. The sweep varies the leave flag and uses cursor words with their top
bit set, since the zero extension of those two `MOVZX` is what decides the dispatcher's arguments; the mutants cover
the dropped gate call, its inversion, each field write, the dispatcher skipped or fed in the wrong order, a
sign-extended pair of words and the two register restores.

```sh
cd tools/emu
.venv/bin/python controls_mouse_handled.py --exe /path/to/game.exe --mutation-check
```

The count is not kept here: on 2026-12-12, `.venv/bin/python controls_mouse_handled.py --exe
/path/to/game.exe --mutation-check | grep -c '^caught'` printed 14.