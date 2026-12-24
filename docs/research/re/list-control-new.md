# Kind-7 list control — game.exe 1.14d

`FUN_005075e0` (0x5075e0..0x5077e8, `RET 0x10`) builds the control that
`.\Src\D2WinList.cpp` serves. `FUN_004f93c0`, the record processor of
char-create-table.md, reaches it from the kind-7 arm at 0x4f9504 with a
0x30-byte descriptor: ECX is descriptor `+4`, EDX descriptor `+8`, and the four
stack words are the width (`+0xc`), the height (`+0x10`), the row array
(`+0x24`) and the style (`+0x28`).

It asks `FUN_0040b380` for 0x6c bytes at line 0x2e, zeroes them with
`FUN_00681ef0`, writes the kind 7 at `+0`, ORs the two style globals
`DAT_006ce268` and `DAT_006ce270` into the word at `+8`, stores the six
incoming words at `+0xc`, `+0x10`, `+0x14` and `+0x18`, installs the four slot
addresses and reads the style's first word as a font id:

| Control | Content |
|---|---|
| `+0x00` | 7, the kind |
| `+0x08` | `DAT_006ce268 OR DAT_006ce270` |
| `+0x0c`, `+0x10`, `+0x14`, `+0x18` | ECX, EDX and the width and height stack words |
| `+0x1c` | `FUN_00507160`, the draw |
| `+0x24`, `+0x2c`, `+0x30` | `list_click`, `list_key`, `list_message` |
| `+0x40` | the style's first word, the font id |
| `+0x44` | the line height of that font, from the table at `0x6dd024` |
| `+0x48` | that height shifted right by two |
| `+0x50` | the row count, bumped per row |
| `+0x54` | -1 |
| `+0x58` | the height stack word divided by `+0x44 + 2 * (+0x48)`, less one |
| `+0x60` | the widest row so far |
| `+0x64`, `+0x68` | the row chain head, then the selected row |

`set_font` (`FUN_00502ef0`) runs with the font id. The table at `0x6dd024`
holds 8, 0x10, 0x1e and 0x2a for fonts 0..3 and zeros after that, so a font id
of 4 or more divides by zero at the `IDIV` of 0x507691.

The row loop runs when the first word of the row array is not zero. Each
0x10-byte entry gives a string id (the word at `+0`, zero ending the list), a
key byte (`+4`), a message value (`+8`) and a callback (`+0xc`). Per entry the
builder allocates 0x224 bytes at line 0x56, resolves the id through
`FUN_00524a30`, gates the length through `FUN_00526800` at 0x100, copies with
`FUN_005267e0`, splits with `FUN_00502520` and stores the record block that
`control-label-record-add.md` describes: `+0x200` the splitter's first answer
plus 8 (raising `+0x60` when larger), `+0x204` the callback, `+0x208..+0x214`
zero, `+0x218` the key byte, `+0x21c` the message value, `+0x220` the link.
The record joins the chain at `[control+0x64]` at its tail.

The epilogue restores font 1, copies the chain head to `+0x68` and hands the
control to `FUN_004f9210`, the control-list push, then answers the control. The
only CRT contact is the length gate's fatal tail at 0x5077cd (`PUSH 0x58`,
`FUN_00408090`, `FUN_00408a60` with the source string at `0x6cc837`,
`FUN_00681e09(-1)`). d2d has no counterpart.

| Address | Name | Evidence |
|---|---|---|
| `FUN_005075e0` | `list_control_new` | Disasm 0x5075e0..0x5077e8 and the kind-7 arm of `FUN_004f93c0` at 0x4f9504 (read 2026-12-15). ECX descriptor + 4, EDX descriptor + 8, four stack words (the width, the height, the row array, the style), `ret 0x10`. `FUN_0040b380` takes 0x6c bytes at line 0x2e and `FUN_00681ef0` zeroes them; `[control]` becomes 7, `[control+8]` the OR of `DAT_006ce268` and `DAT_006ce270`, and the four slots `+0x1c`/`+0x24`/`+0x2c`/`+0x30` take `FUN_00507160`, `list_click`, `list_key` and `list_message`. The style's first word is the font id at `+0x40`; `+0x44` reads the line height from the table at `0x6dd024`, `+0x48` its quarter, `+0x58` the height stack word (`IDIV` at 0x507691, dividend EAX untouched since 0x50762c) over that span minus one, and `+0x54` is -1. Per row: `FUN_0040b380` 0x224 bytes at line 0x56, `FUN_00524a30` on the entry's id word, `FUN_00526800` gated at 0x100 (line 0x58 fatal tail), `FUN_005267e0` the copy, `FUN_00502520` the pair, then the record block above, the count at `+0x50` bumped and the chain at `[control+0x64]` walked to its tail. `FUN_00502ef0` runs again with ECX 1, `[control+0x68]` takes the head and `FUN_004f9210` takes the control. Run: `tools/emu/list_control_new.py --mutation-check` (2026-12-15) |

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_005070d0`, `FUN_00507140` | the spinning pentagram loaded and freed, for a list no screen makes | keeps its decoded sprites, COFs and tiles in its own maps (apps/d2d/scene.hpp) |
