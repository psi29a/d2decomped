# SOURCE ddDebugFont.cpp: the debug font build

Trace date: 2026-12-13. `FUN_00512430`, the Src/ddDebugFont.cpp font builder,
read from the local Ghidra disassembly
(`tools/ghidra/scripts/Disasm`, 0x512430..0x5125a9, 378 bytes) and checked
against game.exe 1.14d, SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`. The
persistent oracle is `tools/emu/dd_debug_font_build.py`:

```sh
cd tools/emu && .venv/bin/python dd_debug_font_build.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00512430` | `dd_debug_font_build` | No arguments, plain `RET`: builds the DirectDraw debug font with GDI. `CreateDCA("DISPLAY", 0, 0, 0)` gives the DC and `CreateFontA(10, 0, 0, 0, 400, 0, 0, 0, 0, 0, 0, 0, 1, "Courier")` the face; `CreateBitmap(8, 16, 1, 8, 0)` makes the glyph block and `SelectObject` runs twice, first on the face then on the bitmap, with both results dropped. `SetTextColor` takes `DAT_0x72f7f0`, `SetBkColor` takes `DAT_0x8815a8`, `SetBkMode` takes 2 and `SetRect` fills a local with `{0, 0, 8, 16}`. The debug allocator `FUN_0040b380` (ECX 0x3000, EDX `.\Src\ddDebugFont.cpp`, stack 0x3a and 0) answers the glyph block, which goes to `DAT_0x8815ac`. Then for each character 0x20..0x7f: `DrawTextA(dc, &code, 1, &rect, 0)`, then 16 rows of 8 columns of `GetPixel(dc, column, row)`, storing 0xff where the pixel equals `DAT_0x72f7f0` and 0 otherwise at a cursor that walks the block front to back, so a glyph is 128 bytes and the block holds 96 of them; the glyph's byte offset goes to `DAT_0x8812a8` at index `code - 0x20` and grows by 0x80. `GetCharWidthA(dc, 0x20, 0x7f, DAT_0x881428)` fills the advance table, then `DeleteObject` on the bitmap and on the face and `DeleteDC`. `dd_debug_text_char` (`FUN_005125e0`) reads what this leaves behind | no counterpart: d2d draws its debug text with its own font |

## The globals it fills

`DAT_0x8812a8` holds 96 dwords, the byte offset of each glyph, and
`DAT_0x881428` holds the 96 advances `GetCharWidthA` writes; the two tables sit
back to back, 384 bytes each, and `DAT_0x8815a8` (the paper colour) begins
where the second one ends. `DAT_0x8815ac` receives the 0x3000-byte glyph block,
exactly 96 glyphs of 8 by 16 bytes. The oracle prefills both tables with a
recognisable pattern and checks the paper colour afterwards, so a write that
runs past either table shows up.

## The two SelectObject calls

`MOV EDI,EAX` keeps the font handle, `CreateBitmap` answers the bitmap and then
`PUSH EDI; PUSH ESI; CALL SelectObject` selects the face while
`PUSH EBX; PUSH ESI; CALL SelectObject` selects the bitmap. Both results are
dropped. `SelectObject` replaces the previous object of the same type, so the
second call does not deselect the font; it is the bitmap that stays selected,
and Microsoft documents selecting a bitmap into memory DCs only, while this DC
comes from `CreateDCA("DISPLAY", 0, 0, 0)`. The oracle records the handles and
requires the pair in that order; it does not model the DC's state.

## Callers

`XrefsTo 0x512430` on 2026-12-13 reports one call, at `0x511cec`, inside the
code at `0x511ce0` that stores ECX and EDX into `DAT_0x7c9148` and `DAT_0x7c914c`
before the call; Ghidra lists that site as belonging to no function. The
matching teardown is `dd_debug_font_free` (`FUN_005125b0`), which frees
`DAT_0x8815ac` with the same tag and line 0x5d.
