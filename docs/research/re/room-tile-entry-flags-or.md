# SOURCE: the room tile-entry flag OR — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `0064c700`, the helper
that ORs a tile entry's own flag word over the whole tile of the room's
collision grid (collision.md, "The grid (FUN_0064c900)"). Read from the
disassembly (129 bytes, 0x64c700..0x64c780, `RET 8`); run by
`tools/emu/room_tile_entry_flags_or.py` (`--mutation-check`), which rigs the
grid record and a guarded span of cell words and reads the span plus the
registers back after the run. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x64c700 0x64c780`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0064c700` | `room_tile_entry_flags_or` | `RET 8`, two stack words: the grid record (+8) and the flag word (+0xc); EAX the subtile row, ECX the subtile column. A null record, or a record whose cells at `+0x20` read null, is a no-op answering the incoming EAX. Both coordinates clamp at 0 (SETLE/AND at 0x64c71d..0x64c739); a signed guard (CMP/JGE at 0x64c73e and 0x64c758) stops the rows or the columns when coordinate + 5 wraps past 0x7fffffff, and a coordinate in -4..-1 trims its run to coordinate + 5. The body ORs the flag word into word `(row + i) * stride + (col + j)` of the cell array over the kept runs, stride the word at record `+8`. EAX at the RET: the column end (col + 5) after the writes, the row end (EAX + 5) on the row guard, the clamped column on the column guard, the incoming EAX on the null paths. EBX, ESI, EDI and EBP come back as they went in. One call site (XrefsTo, measured 2026-12-17): `FUN_0064c790` at 0x64c839, the grid builder that forms the word from the tile entry's own flags (bit 0x02 → 0x10, 0x40 → 0x01, 0x80 → 0x04, skipped at word 0) and passes the tile's clipped row and column (collision.md) | not compared with d2d yet |

## The grid record

The record is the room's collision grid: `+8` holds the word row stride and
`+0x20` the u16 cell array, row-major. The siblings `room_tile_flags_or`
(0x64c580) and `room_tile_flags_andnot` (0x64c640) read the same two words,
and the cell-word ors at 0x64caf0 and 0x64cb90 index the array the same way
(names.tsv rows 0064caf0 and 0064cb90). collision.md documents the layout:
each room owns a u16 per subtile, 5x5 per tile, with the rect at the head.

## The caller

`FUN_0064c790` walks the tiles of a room, clips each to the room's rect
(`FUN_00619df0`) and, per tile, ORs the tile's 25 DT1 subtile flag bytes in
and then ORs the tile entry's own flag word over the whole tile through this
function: the word comes from the entry's flags at `+0x14` of a 0x30 record,
bit 0x02 giving 0x10, bit 0x40 giving 0x01 and bit 0x80 giving 0x04, and the
clipped row and column go in EAX and ECX. collision.md names the result: the
bits that block walking (0x01) and the player (0x08) end up in the room's
grid, which later rooms patch when they re-pick a shared tile
(`FUN_0064c860`).

## What the oracle pins

Twenty-three planted model defects, each caught: the row run four long, the
column run one short, the row start plus one, the column start plus one, the
stride plus one, the stride read at `+0xc`, the ORed word plus one, the OR
made an AND, an assign or a XOR, the row and column inputs swapped, the row
clamp made unsigned, the column clamp made unsigned, the row guard dropped,
the column guard dropped, the null-record check dropped, the null-cells check
dropped, EAX left at 0, and EBX, ESI, EDI or EBP taken as clobbered, plus the
RET word count. Fixed cases cover a 5x5 region at (0, 0), an inside region
with stride 5, a null record, null cells, words with bits already on, a row
clamp (-1 giving 4 rows), a column clamp (-1 giving 4 columns), the row
guard at 0x7fffffff, the column guard at 0x7fffffff, the guard's wrap
boundary at 0x7ffffffb, the zero word, a 1x1 region at (0, 0) from (-4, -4),
the row guard at -5 and the column guard at -5; 26 more are random.