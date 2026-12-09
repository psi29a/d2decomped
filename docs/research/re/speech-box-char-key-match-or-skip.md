# A typed character on the speech box only reaches the skip handler when it is not a bound key

`FUN_004a1870` (0x4a1870..0x4a18b6, 71 bytes) is row 5 of the seven-row table the NPC speech box installs on the
window. It takes one stack argument, a D2Win message record, and returns with `ret 4`.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x4a1870` | `speech_box_char_key_match_or_skip` | One stack argument (`ret 4`), a message record. Asks `FUN_00469d90(7, 1)` whether the pair (action 7, slot 1) has a key that is not `0xffff`; when it answers no, or `keyconfig_key_of(7, 1)` gives no key or one above `0xdf`, the record goes on to `FUN_004a1770`. When the bound key equals the record's wParam the function stores nothing and returns. XrefsTo: one call at 0x4a18cd, inside `FUN_004a18c0` (row 6), and one absolute pointer at `.rdata`/`.data` VA 0x722644, the row-5 slot | no counterpart located; d2d's speech box takes its keys in its own input path (`apps/d2d/session/input.cpp`) |

## The disassembly

```asm
004a1870  push ebp / mov ebp,esp
004a1873  mov    edx,0x1                       ; slot 1 of the pair
004a1878  push   esi
004a1879  lea    ecx,[edx+0x6]                 ; action 7
004a187c  call   FUN_00469d90                  ; does the pair have a key that is not 0xffff?
004a1881  test   eax,eax
004a1883  mov    esi,[ebp+0x8]                 ; the record; ESI holds it on both branches from here
004a1886  je     tail                          ; no key: skip
004a1888  mov    edx,0x1
004a188d  lea    ecx,[edx+0x6]
004a1890  call   FUN_00469aa0                  ; keyconfig_key_of: the pair's key
004a1895  movzx  eax,ax
004a1898  cmp    ax,0xffff
004a189c  je     tail                          ; none bound
004a189e  cmp    ax,0xdf
004a18a2  ja     tail                          ; the mouse and wheel keys fall back
004a18a4  movzx  eax,ax
004a18a7  cmp    [esi+0x8],eax                 ; wParam against that key
004a18aa  je     done                          ; this character is the bound one: return with no write
tail:
004a18ac  push   esi
004a18ad  call   FUN_004a1770                  ; the skip handler, as a real call
done:
004a18b2  pop    esi / pop ebp / ret 0x4
```

Three exits share `tail`, and `FUN_004a1770` is what rows 3 and 4 (Esc, Space) hand their records to, so the character
message ends up in the same place as those two keys unless wParam happens to name the bound key. The record's own
fields are left as they were on both paths: nothing here writes `+0x18` or `+0x1c`, and the skip handler is the one
that marks it.

## What belongs to it

- Row 5 is `{kind 0, code 0x102, handler = FUN_004a1870}` in the table at VA 0x722600, and row 6 is
  `{kind 0, code 0x104, handler = FUN_004a18c0}`. d2win-messages.md:68 reads kind 0 with 0x102 as the character
  message, which is why this function compares wParam against a key code; the two rows are the ones the table keeps
  past the mouse buttons and the two key rows.
- `FUN_004a18c0` reads only `[record+0x8]`: for wParam 0x73 it returns, otherwise it pushes the record and calls this
  function (its call sits at 0x4a18cd). Row 6 is therefore a filter in front of row 5.
- `FUN_00469d90` and `FUN_00469aa0` are the pair controls.md "The table" documents: the first says whether the
  (function, slot) pair carries a key other than `0xffff`, the second is `keyconfig_key_of` and gives that key. The
  `0xdf` bound is the one key_row_code_store uses too, so the mouse keys from 0x100 up fall back rather than being
  compared with a character code.
- The action number here is 7. d2d's `Action` enum (apps/d2d/input/keyconfig.hpp:24) puts 7 at `kAutomap`, and the
  defaults in that file give it Tab in slot 1, which is the reading this doc keeps; what the speech box does with that
  answer beyond the comparison above is not established by this trace.

## Oracle notes

`tools/emu/speech_box_char_key_match_or_skip.py` runs the real function with both key-table getters and
`FUN_004a1770` hooked, so each case sees which getter ran (with its action, slot and call site), whether the skip
handler took the record and what it left behind: the record block, a 32-byte stack window under the argument slot
(the two `push esi` words and the return word of the tail call), and EAX, ESI, EBP with ESP back at where the call
started. The sweep pairs a gate answer with a bound key of `0x41`, `0xdf`, `0xe0` and `0xffff`, and a wParam that is
that key, one off it, or carrying junk in its high word; the ten mutants cover the dropped getter calls, the inverted
gate test, the two key tests, a low-word-only comparison, the tail push and the two register restores.

```sh
cd tools/emu
.venv/bin/python speech_box_char_key_match_or_skip.py --exe /path/to/game.exe --mutation-check
```