# SOURCE: the Glide floor bind — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `0050fad0`, described by
video-drivers.md:495 as the bind whose id comes from the tile's `+0x42` word and
whose subtile twin is `FUN_0050fbd0`. Read from the disassembly (248 bytes, a
plain `RET`) and run by `tools/emu/glide_floor_bind.py` (`--mutation-check`),
which hooks the five local helpers and the diagnostic trio, fakes the two Glide
function pointers, plants the globals per case and compares the call log with a
model of the branches. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x50fad0
0x50fbc8`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050fad0` | `glide_floor_bind` | Thiscall, `ECX` the floor or roof tile, no stack word, plain `RET`; `EAX` is 1 once the bind ran and 0 when the tile has no block records. `FUN_005fdea0` reads the tile's block records with the flag 1 and the tile as its second and third arguments (`RET 0xc`); a 0 answer ends the function with `EAX` 0. The tile's word at `+0x42` is its floor slot id: a negative one pushes reason `0xd8`, reports through `FUN_00408a60` with the empty string at `0x6cc837` and exits `-1` through `FUN_00681e09`; the exit hook's answer then falls through to the `JNZ` at `0x50fb0f`, so the reuse arm still runs on the way out. A zero id decodes the pixels into the `0x8000`-byte buffer at `DAT_00880c00` with `FUN_0050f980` (`RET 8`, the tile and the buffer as its two stack words), takes a slot from the floor cache header at `0x87eb68` with `FUN_0050f820`, writes the answer into the tile's `+0x42` word and tests it: `0` raises `0xe5`, an id whose `id - 1` reaches the count at `DAT_0087eb6c` raises `0xe6`. A slot in range stores the tile as the owner at node `+4` of the node array at `DAT_0087eb84` and calls `grTexDownloadMipMap` through `[0x87eab8]` with `DAT_00880bf8`, the node's address, `3` and the mip table at `0x72f6bc`. A nonzero id skips the decode and only marks the slot used with `FUN_0050f670`. Both arms then read the node of the tile's `+0x42` word, call `grTexSource` through `[0x87eb98]` with the same texture and table, and tail-call `FUN_00509460` with `DAT_00880bf8` as the tex-combine state. One caller (XrefsTo, measured 2026-12-27): `0x50d6a6` in `FUN_0050d6a0`, the floor or roof tile upload | not compared with d2d yet |

## The globals and where they come from

`DAT_00880bf8` is the texture word both Glide calls take; `DAT_00880bfc` is the
subtile decode buffer and `DAT_00880c00` the floor's, which is what a wrong word
would read (`FUN_0050f870` allocates the two and stores them in the texture
records at `0x72f6b8` / `0x72f6cc`). `0x87eb68` is the floor cache header, its
`+4` at `0x87eb6c` the slot count and its `+0x1c` at `0x87eb84` the node array
pointer; a node is `0x14` bytes and the bind writes the tile into the word four
bytes past the node's own address. `0x72f6bc` holds `{8, 8, 1}`, the floor's mip
table, and `0x6cc837` the empty format string the report takes.

`0x87eab8` and `0x87eb98` are `grTexDownloadMipMap` and `grTexSource`
(video-drivers.md:318 and :329) and both read zero in the stock image, so the
oracle writes fake stub addresses into the slots themselves: a `CALL dword ptr
[slot]` reads the slot's own dword, and a `JMP` over the slot would leave the
call reading the `JMP`'s bytes as its target.

## What the oracle pins

Twenty-seven planted model defects, each caught: the records answer ignored and
its two arguments changed, the sign test dropped and inverted, the three fatal
codes swapped, the decode call dropped and handed the subtile buffer, the slot
getter's header changed, both slot tests inverted or re-coded, the id word's
store dropped and moved to `+0x44`, the owner store's offset changed and dropped,
the download's table and level count changed and the call dropped, the mark-used
call dropped and its header changed, the source call dropped with the wrong
texture, the tail's state changed and dropped, the node stride changed and the
returned answer forced to 0.

Fixed cases cover a tile with no block records, a negative id and the most
negative one, a zero id whose slot comes back `0` and one past the count, a zero
id that binds and one that binds the last slot, a nonzero id, the first id, the
last id and an id past the count, an empty cache and an id word that wraps past
`0x8000`. Forty-four more are random at the default `--count 60`. Each case also
pins the planted words as the run leaves them, the tile's whole `0x60` bytes
against the word the branch wrote, the node region against a ramp when no store
is due and against the tile where one is, `ESP` and `EIP` at `emu.RET_MAGIC`,
`ESI` and `EDI` at the values the epilogue pops back and `EBX` and `EBP` at zero.

No callee body runs. The block-record read (`FUN_005fdea0`), the decode
(`FUN_0050f980`), the slot getter (`FUN_0050f820`), the mark-used helper
(`FUN_0050f670`) and the tex-combine setter (`FUN_00509460`) are hooked, as are
the diagnostic trio `FUN_00408090`, `FUN_00408a60` and `FUN_00681e09`, which
answer planted values so a fatal case falls through and can be compared. The
node array is a ramp across the mapped heap, so a wrong index or stride changes
the word the Glide calls are logged with.