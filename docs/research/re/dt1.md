# DT1 block coordinates

`game.exe` 1.14d preserves signed DT1 block coordinates and adds them directly
to screen coordinates when drawing. d2d's `y_shift = max(0, -min(block.y))`
is therefore an **internal pixel-buffer packing rule**, not an offset computed
by game.exe.

## Tile-project cache

### Name lookup

`FUN_00600710` is the lookup for the process-wide DT1 cache headed by
`DAT_008adbb4`. Its ESI argument is a NUL-terminated file name. Each cache node
stores its name at offset `+0x00`, the loaded DT1 at `+0x104`, the tile-search
index at `+0x108`, and the next node at `+0x10c`.

The function walks that link and compares the query directly with the name at
the start of each node. The comparison is an inlined `strcmp`: it compares two
bytes per iteration but stops at the first unequal byte or the shared NUL. It
therefore requires an exact, case-sensitive, whole-string match; there is no
hash or path normalisation. A match returns the node and exhausting the list
returns 0. `FUN_00600790` uses the result to return the cached fields at
`+0x104` and `+0x108`; `FUN_00600760` is the other wrapper and returns only
`+0x108` (or 0 on a miss).

This lookup is reached in retail play: `FUN_0061fae0` loads each LvlTypes DT1
through `FUN_00604a40` and `FUN_00600790`, and `FUN_0066f240` repeats that path
when a room acquires its DT1 set. d2d's `load_room_dt1s` and `load_level_dt1s`
instead own parsed DT1 records with the level and map those records directly;
they do not expose the stock cache node, its traversal order, or its identity.
Repeated names can consequently cause extra reads and parsed copies in d2d,
but no tile-selection or gameplay result depends on those cache details. There
is no behaviour to port for this lookup.

Re-check the body and its call paths with
`python3 tools/ghidra/fn.py 00600710 00600760 00600790 00604a40 0061fae0 0066f240`,
and run `cd tools/emu && uv run python dt1_cache_helpers.py --exe /path/to/Game.exe --mutation-check`
(`FUN_00600710` and `FUN_00600760`, 9 + 4 synthetic cases).

### Tile enumeration

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006008d0` | `dt1_for_each_tile` | 129 bytes, cdecl on two stack words (a callback and a word) cleaned by `ret 8`. A null callback answers 0 at once; otherwise it walks the cache headed by `DAT_008adbb4` (nodes follow `+0x10c`, each node's DT1 at `+0x104`), reads the DT1 tile count at `+0x10c` on a signed compare and its tiles at `+0x110` with a `0x60` step, and calls the callback with `ECX` at the tile and `EDX` at the word for each tile, counting the calls; a null head leaves the count at 0. The count is the answer. `EBX`, `ESI` and `EDI` are saved and restored, `ECX` ends at the last node and `EDX` at the word once a tile ran. `XrefsTo` on 2026-12-11 lists no reference. Run: `cd tools/emu && .venv/bin/python dt1_for_each_tile.py --exe /path/to/game.exe --mutation-check` | not compared |

### Tile owner lookup

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00600960` | `dt1_owner_of_tile` | 89 bytes, one stack argument (a tile address), removed with `ret 4`. It walks the cache headed by `DAT_008adbb4`, takes each node's DT1 at `+0x104`, reads its tile count at `+0x10c` and its tiles at `+0x110`, and compares the stack word against each tile address with a 0x60 step. A match answers that DT1; the count is tested signed, so a count of 0 or less skips the array and leaves `ECX` at 0; running out of nodes answers 0. `EBX`, `ESI`, `EDI` and `EBP` are popped. Beyond the answer, and only once the walker has visited a cache node, `ECX` (the index reached) and `EDX` (the last count word read) survive; an empty cache answers before either is written, so both keep their incoming values. The body is 78 bytes (`game-functions.tsv` line 9161); the oracle checks 89, the body plus the 11 bytes of stack-alignment padding at `0x600975` the `JMP` at `0x600973` skips. `DumpBytes 0x600960 0x6009c0 78` on 2026-12-10 dumps the 96 bytes of that range in `0x78`-byte records: a dump span and a record width, not the body size. `XrefsTo 0x600960` on 2026-12-10 lists no reference. `tools/emu/dt1_owner_of_tile.py` runs the real bytes over caches of 0 to 5 nodes | not compared |

### Header-prefix size

`FUN_005fdf80` takes a DT1 file name in ECX. It opens that name with
`FUN_00516e46(name, &handle, 0)`. A failed open reports the file error and the
helper returns 0. On success it reads exactly `0x114` bytes into a local buffer
with `FUN_00516f85(handle, buffer, 0x114)` and closes the handle with
`FUN_00516e84`. The read wrapper makes a failed or short read fatal, and the
close wrapper makes a null handle fatal.

The helper reads the tile count at header offset `+0x10c` and returns, with
unchecked 32-bit arithmetic:

```text
0x114 + tile_count * 0x60
```

This is the size of the DT1 header plus its tile records, not the complete
file. On a cache miss `FUN_00600790` allocates that many bytes, opens the same
name again, reads exactly that prefix, and closes it. `FUN_0060a390` then
checks version 7, rebases the tile-record array, copies the name, gives every
tile its owning DT1 pointer, and rejects tile records whose lazy block fields
are already set. `FUN_0060a440` builds the accompanying tile-search index; the
two objects become the cache node's `+0x104` and `+0x108` fields.
`FUN_00600790` zeroes a new `0x110`-byte node, sets its `+0x10c` link to the
old `DAT_008adbb4`, copies the name to `+0x00`, and replaces the global with
the new node. Cache misses are therefore prepended, not appended.

The three calls (`FUN_00516e46`, `FUN_00516f85`, `FUN_00516e84`) are therefore file open/read/close plumbing.
There is no format id, argument list, localised-string lookup, or formatted
text on this path: the 0 is the open wrapper's missing-file reporting flag,
and the `0x114` is its raw read size. Direct runs of the stock helper return
`0x1d4` for Blank.dt1 (two tiles) and `0x1f74` for Warp.dt1 (81 tiles), exactly
the formula above. Apart from reading the stack-cookie global `DAT_00749de0`,
`FUN_005fdf80` itself has no persistent data effect.

This cache-miss path is reached by the ordinary retail loaders named in the
previous section. d2d instead asks the MPQ stack for the complete file and
`d2d::dt1::Archive` validates and parses its header and tile records directly.
For valid retail DT1s that subsumes the prefix-size calculation; the stock
allocation size is not gameplay state and needs no separate port. Missing or
malformed-file handling differs (some d2d loaders warn and skip where stock
code reports or terminates), but that is damaged-data handling rather than a
missing stock gameplay rule, and it is not changed here.

Re-check with `python3 tools/ghidra/fn.py 005fdf80 00516e46 00516f85
00516e84 00600790 0060a390 0060a440`, inspect `FUN_005fdf80`'s return
arithmetic in the disassembly, and run
`cd tools/emu && uv run python dt1_cache_helpers.py --exe /path/to/Game.exe --mutation-check`
(`FUN_005fdf80` and `FUN_0060a4c0`, 7 + 4 synthetic cases).

## Loading and block fixup

- `FUN_00600790` caches a DT1 and calls `FUN_0060a390` to validate its header.
- `FUN_005fdea0` reads the tile's 20-byte block records on demand.
- `FUN_0060a4c0` rebases each block's encoded-data pointer at record `+0x10`;
  it does not alter the signed X or Y at `+0x00` and `+0x02`.

The wall draw routines then use those signed values directly:

- `FUN_005130a0`, at `0x00513114–0x00513122`, sign-extends `block.y` and adds
  the screen-Y argument, and sign-extends `block.x` and adds screen X.
- `FUN_005131b0` repeats the same operations at `0x00513228–0x00513236`.
- `FUN_00512f90` does the same for tile shadows.
- Wrappers `FUN_004f6920`, `FUN_004f6950`, and `FUN_004f6980` forward the
  cell's screen coordinates without a tile-block minimum or Y adjustment.

No minimum-Y pass occurs in the loader, block fixup, wrappers, or draw loops.

## The rest of `SRC/Tilecmp.cpp`

The untouched functions bracketed by `SRC/Tilecmp.cpp` in
`game-srcfiles.tsv` (entries `0x6094b0` .. `0x60a910`). They assert and
allocate with `.\SRC\Tilecmp.cpp` (`0x6e5f30`). Read from the decompile
and the disassembly; no oracle was run.

The DT1 as these functions use it: version 7 at `+0x00`, flags at
`+0x04` (bit 0 built in memory, bit 2 one flat block, bit 3 refused by
the free), a name copied to `+0x08` (`FUN_0060a290`), the tile count at
`+0x10c` and the tiles at `+0x110`, after a 0x114-byte header. A tile is
0x60 bytes: its block offset at `+0x48`, block count `+0x50`, blocks
`+0x54`. A block is 0x14 bytes: x `+0x00`, y `+0x02`, format `+0x08`,
data length (u16) `+0x0a`, data `+0x10`.

### Reached

| Address | What it does |
|---|---|
| `FUN_00609e90` | (file, a2): returns at once when a2 is set; a null file is fatal (line 0x25a). `FUN_005fe080`, then: with flag bit 2, one free (line 0x262). Bit 3 is fatal (0x267). Otherwise it frees each block's data (0x274) and clears its length and pointer, each tile's block array (0x27b), the tile array (0x281) and the file (0x285). Caller `FUN_006006b0` (`0x6006ce`), which passes each cached DT1's `+0x104` with a2 = 0 |

### Not reached

A DT1 builder: it makes tiles from 24-bit images (3 bytes a pixel), and
copies and flattens tile libraries. Nothing calls or points to the first
group (byte scan of `0x401000` .. `0x7d0000` for the address, and of
`.text` for an E8 / E9 to it). The second group is called only by the
first.

No caller:

| Address | What it does |
|---|---|
| `FUN_00609620` | (a, b): a 0x10-byte record (line 0x6d; null fatal 0x6e) holding a, b and two zeros |
| `FUN_00609670` | (library): null is fatal (0x80); frees each tile on its `+0xc` chain (next at `+0x5c`, `FUN_006095a0`), then the library (0x8c) |
| `FUN_006096d0` | (library, a2, a3, a4 .. a8, 25 bytes): null is fatal (0xa2). A new tile (`FUN_00609550`, 0xa6 when it fails) pushed on the library's chain (count `+8` + 1): u16 a2 at `+0x16`, a3 at `+0x14`, a4 .. a7 at `+0x24` .. `+0x30`, a8 at `+0x10`, the library's `+4` at `+0x34`, `+0x51` = 2, and the 25 bytes at `+0x38` |
| `FUN_00609810` | (tile, a2, pixels, x, y): unless `FUN_00609770` finds the 32 × 32 block empty, adds a block (`FUN_006094b0`) at (x, y) (each below 0x10000) with a 0xc00-byte buffer (line 0x119), format 0x1001, filled by `FUN_005179b3` (rows of 0x60 bytes, 0x20 rows); widens the tile's box to it |
| `FUN_00609b90` | (tile, pixels): null tile (0x1c3) or pixels (0x1c4) are fatal. Builds the floor's blocks (`FUN_00609aa0`) and sets the box to 0, 0, 0xa0, −0x80 |
| `FUN_00609d60` | (library, out): with no tiles, `*out` = 0 and returns 0x85200004. Else a 0x114-byte DT1 (line 0x22c) with version 7, flag bit 0 from the library's `+0`, the tile count, and a tile array (line 0x238) filled from the chain (`FUN_00609c30`); `*out` = it, 0 |
| `FUN_0060a0f0` | (file, out, size): null arguments (0x2d9 .. 0x2db) or no tiles (0x2dc) are fatal. A flat copy (size from `FUN_00609fd0`, 0x2e0 when 0; line 0x2e3): header, tiles, then each tile's blocks and data (`FUN_0060a050`) with file-relative offsets. Sets bit 1 on the source and bits 1 and 2 on the copy |
| `FUN_0060a290` | (file, out, name): not version 7 is fatal (0x348). With flag bit 0 or 1: copies the name to `+0x08`, makes the tile and block offsets pointers, clears bit 1, sets bit 2; `*out` = the file |
| `FUN_0060a570` | (file): null is fatal (0x3ea); needs bit 0 (0x3eb). `FUN_0060a520` for each block of each tile |
| `FUN_0060a750` | (file, out): null (0x44f) or without bit 0 (0x450) is fatal. A copy (lines 0x453, 0x45e, 0x472) of the header, tiles and blocks, with each block re-encoded (`FUN_0060a650`); `*out` = the copy |

Called only by the ones above:

| Address | What it does | Caller |
|---|---|---|
| `FUN_006094b0` | a zeroed 0x14-byte block (line 0x23; null fatal 0x24) | `FUN_00609810` |
| `FUN_00609550` | a zeroed 0x60-byte tile (line 0x45; null fatal 0x46) | `FUN_006096d0` |
| `FUN_006095a0` | EBX = tile: null is fatal (0x54); frees each block on its `+0x58` chain (next `+0x10`) and its data (0x35, 0x38), then the tile (0x60) | `FUN_00609670` |
| `FUN_00609770` | EAX = tile, ECX = pixels, stack pitch: 1 when a 32 × 32 block matches the tile's colour `+0x34` (with `+0x51` bit 1) and is 0 in the second plane (with bit 0) | `FUN_00609810` |
| `FUN_00609940` | EAX = pixels, stack colour: 0 when 0x200 pixels in a row are that colour, else 1 | `FUN_00609980` |
| `FUN_00609980` | a 0x600-byte block (line 0x154) filled with the colour, then 15 rows of the floor diamond copied from the image; kept as format 0x2001 when `FUN_00609940` finds it is not one colour, else freed (0x186) | `FUN_00609aa0` |
| `FUN_00609aa0` | ESI = tile, EDI = pixels: the 25 floor blocks by the table at `0x743500`, each kept (line 0x1a7) when it has pixels | `FUN_00609b90` |
| `FUN_00609c30` | EBX = the new tile, stack = the built one: copies its fields and box, and its blocks into an array (line 0x201) | `FUN_00609d60` |
| `FUN_00609fd0` | EDX = file: the flat size, 0x114 + tiles × 0x60 + blocks × 0x14 + each block's data; null is fatal (0x293) | `FUN_0060a0f0` |
| `FUN_0060a050` | EAX = out, EBX = tile: copies its blocks then their data, setting each block's offset; returns the bytes | `FUN_0060a0f0` |
| `FUN_0060a520` | ECX = pixels, EAX = bytes, EBX = callback: calls it with each 3-byte pixel | `FUN_0060a570` |
| `FUN_0060a650` | ESI = block: with no data, clears it. Format 0x1000 re-encodes through `FUN_0060d5b0` / `FUN_0060d430` (0x434, 0x435 above 0xffff bytes); 0x2000 through `FUN_0060db20`; else fatal (0x43b). Data of zeros is freed (0x429) and cleared | `FUN_0060a750` |

## Tile getters beside the DT1 set (`0x604aa0..0x604dd0`)

Five more getters of a 0x60-byte tile record, next to the cited ones
(`FUN_00604b60`, `FUN_00604b90`, `FUN_00604c50`, automap.md). Each
asserts on a null tile. None has a call, jump or pointer to it in
game.exe (byte scan), and neither do the other three rows here. Read
from the decompile.

| Address | What it does |
|---|---|
| `FUN_00604aa0` | (slots, item): when item is set, looks up `FUN_00600760(item + 8)` and clears the first of the 32 dword slots that holds it |
| `FUN_00604bf0` | the tile's `+0xc` (line 0x7c) |
| `FUN_00604c80` | the tile's `+0` (line 0x7f) |
| `FUN_00604d10` | the tile's `+0x10` (line 0x82) |
| `FUN_00604d40` | the tile's 16-bit `+4` (line 0x83) |
| `FUN_00604d80` | the tile's `+0x58` (line 0x84) |
| `FUN_00604db0`, `FUN_00604dd0` | (a, b) as doubles: compare them one way or the other and return either way, so they do nothing |

## d2d representation

`components/dt1/dt1.hpp` decodes all blocks into one nonnegative,
`width × abs(height)` pixel array per tile. It first computes

```text
min_y = min(0, every signed block.y)
y_shift = -min_y = max(0, -min(block.y))
```

It stores each block position as `(block.x, block.y + y_shift)` and uses the
same shift in `put_pixel`. This is a suitable representation for d2d's packed
buffer, provided the renderer accounts for the shift when choosing the
buffer's screen position. It should not be cited as a game.exe formula.

Traced 2026-10-30 through `FUN_005fdea0`, `FUN_0060a4c0`, `FUN_005130a0`,
`FUN_005131b0`, and `FUN_00512f90`.
