# objgroup_txt_load — FUN_00640f20

The static registration of the `objgroup` table: it builds the table's column
list on its own frame and hands it to `CompileTxt` (FUN_006122f0, see
[table-loaders.md](table-loaders.md)). Nothing else runs; the function takes no
stack parameter.

## The one call

`d2d_objgroup_txt_load` (0x640f20..0x6412ee) writes a 0x21c-byte frame — each
dword of it, zeros and constants included — holding 27 column-list entries of
0x14 bytes (`{name, type, size, record offset, link}`, the layout bin_columns.py
reads back), then calls

    CompileTxt(pool, "objgroup" @ 0x6eb07c, &list @ ebp-0x21c, &DAT_0096d47c, 0x34)

(stdcall: the callee pops 0x14). The returned table pointer lands in
`DAT_0096d478`, the slot `objgroup_row` (FUN_006412f0) walks with a 0x34 stride,
and `DAT_0096d47c` receives CompileTxt's row count. The only caller is
`FUN_00619300` at 0x61944d; it passes ECX = EDI, the loader's pool argument,
which this function forwards unchanged as arg 0.

## The column list

| Column | Type | Record offset |
|---|---|---|
| ID0..ID7 | 2 (dword) | +0x00, +0x04 .. +0x1c (step 4) |
| DENSITY0..DENSITY7 | 4 (byte) | +0x20 .. +0x27 |
| PROB0..PROB7 | 4 (byte) | +0x28 .. +0x2f |
| SHRINES | 4 (byte) | +0x30 |
| WELLS | 4 (byte) | +0x31 |
| end | 0 | terminator, the four numeric fields zero |

The frame is exactly 27 entries (0x640f20 disassembly; `tools/emu/txt_fields.py
--exe ... 640f20` prints the same list). Sizes and links stay 0 everywhere.

## Stack discipline

After `SUB ESP,0x21c` the prologue pushes ESI, so the saved register sits at
[ebp-0x220]; CompileTxt's cleanup leaves ESP there for the epilogue's `POP ESI`.

## Oracle

`tools/emu/objgroup_txt_load.py` runs the function with CompileTxt hooked: it
records the five arguments (the pool value, the table name string, the parsed
27-entry list read back through the columns pointer, the rows-out address and
the record size) and returns a sentinel. The checks compare the event against
the transcribed model plus two memory reads after the call — DAT_0096d478 holds
the sentinel, DAT_0096d47c still holds the planted value (CompileTxt writes the
row count in real life; this wrapper itself leaves that address to it).
`--mutation-check` reports the planted deviations it catches.
