# The right-button release over the NPC speech box only marks the record handled

`FUN_0049da10` (0x49da10..0x49da2b, 30 bytes) is row 0 of the table the NPC speech box installs on the window. It
takes one stack argument, a D2Win message record, and returns with `ret 4`.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x49da10` | `speech_right_release_handled` | One stack argument (`ret 4`), a message record. Writes `+0x18` = 1, `+0x1c` = 0 and calls `FUN_00420290(record)`. It reads no other field: the message number, wParam and the x/y words are never compared. XrefsTo: no direct call site; one absolute pointer at `.rdata` VA 0x722608 | no counterpart located; d2d's speech box closes from its own input path (`apps/d2d/session/input.cpp`) |

## The disassembly

```asm
0049da10  push ebp / mov ebp,esp
0049da13  mov    eax,[ebp+0x8]                 ; the record
0049da16  push   eax
0049da17  mov    [eax+0x18],0x1                ; handled
0049da1e  mov    [eax+0x1c],0x0                ; no result
0049da25  call   FUN_00420290                  ; hands the record back
0049da2a  pop ebp / ret 0x4
```

## What belongs to it

- The row is `{kind 0, code 0x205, handler = FUN_0049da10}`. d2win-messages.md's rows 3-6 read those four numbers as
  the left and right buttons' down and up, so 0x205 is the right button coming up.
- The table it sits in holds seven active rows:

| Record | kind | code | handler |
|---|---|---|---|
| **0** | **0** | **0x205 right up** | **`FUN_0049da10`** |
| 1 | 0 | 0x204 right down | `FUN_004a17d0` |
| 2 | 0 | 0x201 left down | `FUN_004a17d0` |
| 3 | 3 | 0x1b (Esc) | `FUN_004a1770` |
| 4 | 3 | 0x20 (Space) | `FUN_004a1770` |
| 5 | 0 | 0x102 | `FUN_004a1870` |
| 6 | 0 | 0x104 | `FUN_004a18c0` |

- Two blocks reference that base. The install one at 0x49daad loads it with `push 0x7` and `mov ecx,eax`, which is the
  pattern ui-module-frontier.md:61 describes for a registration on `[0x7c8cbc]`, guarded by `DAT_0x7bf27c` being 0;
  the neighbouring block at 0x49da7a runs the removal half through `FUN_00451e10` with `DAT_0x7bf27c` equal to 1.
- npc-talk.md:125 already documents that same pair on the speech side, with `FUN_0049f960` (speech close) removing it
  and `FUN_004a0770` carrying the other site; `tools/gaps.py` files this address in `UI/text.cpp`, the file npc-talk.md
  gives for that box. So the seven rows belong to the speech box, and npc-talk.md:190's "a click or Esc skips the
  speech" is what those rows are for. The press side of the row pair here is `FUN_004a17d0`, which does the work; this
  one only absorbs the release so the chain stops.

## Oracle notes

`tools/emu/speech_right_release_handled.py` runs the real function with `FUN_00420290` hooked, and the notify hook
reports both the pointer it was handed and the handled field's value at that moment, which is what makes the ordering
mutants visible. The sweep varies the message number (including numbers this table does not register), wParam and two
cursor words; the outcome has to be the same across them, since nothing is read.

```sh
cd tools/emu
.venv/bin/python speech_right_release_handled.py --exe /path/to/game.exe --mutation-check
```