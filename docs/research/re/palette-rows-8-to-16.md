# FUN_006b1dc0 — `palette_rows_8_to_16`

One of the two row converters at the end of the palette setter: video-drivers.md
documents `FUN_006b1c70` (the set-palette slot) as building a 256-word table at
`0x96fa80` from the device colours, and that same file already sketches this
function — "8-bit rows to 16-bit through `0x96fa80` (ECX source, EDX destination,
then width, rows, destination pitch in pixels); from the sprite upload (`0x6b6107`)
and the subtile bind (`0x6bbae5`)". The word table is built at runtime: a probe on
the raw binary reads zeros across `0x96fa80`, so an oracle must script it itself.
XrefsTo on 2026-12-17 finds two callers: `d3d_sprite_texture` (named, names.tsv row
for `FUN_006b5d40`) calls at 0x6b6107 and an unnamed `FUN_006bba00` at 0x6bbae5;
each pushes four stack words, only three of which this function reads.

## The disassembly (0x6b1dc0..0x6b1e1f)

| Address   | Instruction                          | Reading                                                |
|-----------|--------------------------------------|--------------------------------------------------------|
| 0x6b1dc3  | `PUSH ECX`, saves                    | ECX the source bytes; EDX copied to `[EBP-4]` and used as the destination cursor's base |
| 0x6b1dc4  | `MOV EAX,[EBP+0xc]; TEST; JLE 0x6b1e1c` | the second stack word is the row count; at 0 or below the function runs to the epilogue with nothing written |
| 0x6b1dd1  | `ECX=[EBP+0x10]; ADD ECX,ECX`        | the third stack word (pitch in pixels), doubled once and stored back: the destination row stride in bytes, not two pixels per palette entry (pitch 4 advances the next row by 8 bytes) |
| 0x6b1dd8  | `ESI=[EBP+8]`                        | the first stack word: the row width in bytes; the fourth word at `[EBP+0x14]` is read by no path |
| 0x6b1de3  | `EAX=EDX, ECX=EDI; TEST ESI; JLE 0x6b1e09` | with a width of 0 or below the copy is skipped and both cursors still advance by the signed width and the doubled pitch |
| 0x6b1df0  | `MOVZX EBX,[ECX]; MOV BX,[EBX*2+0x96fa80]; MOV [EAX],BX` | one source byte becomes one table word at the destination; cursors run, the count is ESI (the width) |
| 0x6b1e09  | `EDX=[EBP-4]+[EBP+0x10]; EDI+=ESI; SUB [EBP+0xc],1; JNZ` | per row the destination moves two pitch bytes on and the source by the signed width, until the row count reaches 0 |
| 0x6b1e20  | `RET 0x10`                           | pops the four stack words; the frame balances         |

## The oracle

`tools/emu/palette_rows_8_to_16.py` scripts a deterministic 256-word palette into
the game's own table region before each call, pre-fills the destination with a
sentinel and calls the function with ECX at a pattern-filled source and EDX at the
destination. Four fixed cases cover a normal two-row walk, a zero width, negative
rows and a negative width; random padding brings the total to 60, and `--count`
below that size still runs the fixed four. The comparison is an ordered model of
the row walk —
per row, one table lookup per source byte at the advanced cursor, destination words
at the doubled pitch stride — against the whole destination region, plus the source
allocation left untouched and the ESP after the balanced `RET 0x10`. Six planted
defects — an undoubled pitch, one row fewer, a shifted table index, swapped colour
halves, an unsigned width test and a missing per-row source advance — each diverge
on a fixed case and are caught at the default count and at `--count 1`. Checks
game.exe only; d2d has no counterpart yet.