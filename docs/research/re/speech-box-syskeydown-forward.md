# The speech box's system-key row passes its records on to the character row, minus one code

`FUN_004a18c0` (0x4a18c0..0x4a18d5, 22 bytes) is row 6 of the seven-row table the NPC speech box installs on the
window. It takes one stack argument, a D2Win message record, and returns with `ret 4`.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x4a18c0` | `speech_box_syskeydown_forward` | One stack argument (`ret 4`), a message record. Loads the record into EAX, and for wParam equal to 0x73 returns without a word of work; otherwise it pushes the record and calls `FUN_004a1870` (the character handler of row 5). It stores nothing in the record on either path. XrefsTo: no direct call site; one absolute pointer at `.data` VA 0x722650, the row-6 slot | no counterpart located; d2d routes its own key events (`apps/d2d/session/input.cpp`) |

## The disassembly

```asm
004a18c0  push ebp / mov ebp,esp
004a18c3  mov    eax,[ebp+0x8]                 ; the record
004a18c6  cmp    [eax+0x8],0x73                ; its wParam against that one code
004a18ca  je     done                          ; this code: return, with the record still in EAX
004a18cc  push   eax
004a18cd  call   FUN_004a1870                  ; the character handler of row 5
done:
004a18d2  pop ebp / ret 0x4
```

Nothing else is read or written, so the only thing this function decides is whether `FUN_004a1870` gets the record.

## What belongs to it

- Row 6 is `{kind 0, code 0x104, handler = FUN_004a18c0}` in the table at `.data` VA 0x722600 (speech-box-press-or-skip.md
  lists the seven rows; the table's base lies in `.data`, since its VMA falls between 0x705000 and 0x74d000). d2win-messages.md
  gives 0x102 as the character message, which is why row 5 compares wParam against key codes; by the same numbering
  0x104 is the system-key-down message, so this row sees a character together with an Alt or similar modifier. What 0x73
  stands for there is not established by this trace beyond the comparison itself.
- `FUN_004a1870` is documented in [speech-box-char-key-match-or-skip.md](speech-box-char-key-match-or-skip.md), whose only
  call site of its own is inside this function at 0x4a18cd; that is the whole in-image reference chain for row 5.
- The table's install and removal sites, the `DAT_0x7bf27c` guard and the `[0x7c8cbc]` window are those of npc-talk.md:125
  and ui-module-frontier.md:61; this function adds no site of its own.

## Oracle notes

`tools/emu/speech_box_syskeydown_forward.py` runs the real function with `FUN_004a1870` hooked, so a case reports whether
the record went on (with the pointer and the call site) plus the record block, a 32-byte stack window under the argument
slot (the pushed EBP and, when it forwards, the pushed record and the call's return word), EAX and EBP. Both paths run the
same `mov eax,[ebp+0x8]`, so a filtered record comes back with the record in EAX; that keeps EAX an observation rather than
a constant. The sweep pairs the filtered code with values either side of it, one whose low byte matches while its dword does
not, and a case where the neighbouring field at +0xc holds the code instead; the seven mutants cover the dropped filter test,
its inversion, a read from +0xc, a low-byte comparison, the callee skipped, the wrong pushed register and the un-saved EBP.

```sh
cd tools/emu
.venv/bin/python speech_box_syskeydown_forward.py --exe /path/to/game.exe --mutation-check
```