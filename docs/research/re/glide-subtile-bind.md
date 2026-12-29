# SOURCE: the Glide subtile bind — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `0050fbd0`, described by
video-drivers.md:495 as the bind whose id comes from the block's `+4` word and
whose floor twin is `FUN_0050fad0`. Read from the disassembly (212 bytes, a plain
`RET`) and run by `tools/emu/glide_subtile_bind.py` (`--mutation-check`), which
hooks the three local helpers and the diagnostic trio, fakes the two Glide
function pointers, plants the globals per case and compares the call log with a
model of the branches. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x50fbd0
0x50fcba`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050fbd0` | `glide_subtile_bind` | Fastcall, `ECX` the 32x32 subtile block, no stack word, plain `RET`. The block's word at `+4` is its cache id. A negative id pushes reason `0x105`, reports through `FUN_00408a60` with the empty string at `0x6cc837` and exits `-1` through `FUN_00681e09`; the exit hook's answer then falls through to the `JNZ` at `0x50fbfb`, so the reuse arm still runs on the way out. A zero id decodes the block's runs into the `0x400`-byte buffer at `DAT_00880bfc` with `FUN_0050f910`, takes a slot from the subtile cache header at `0x87eb48` with `FUN_0050f2b0`, writes the answer into the block's `+4` word and tests it: `0` raises `0x112`, an id whose `id - 1` reaches the count at `DAT_0087eb4c` raises `0x113`. A slot in range stores the block as the owner at node `+4` of the node array at `DAT_0087eb64` and calls `grTexDownloadMipMap` through `[0x87eab8]` with `DAT_00880bf8`, the node's address, `3` and the mip table at `0x72f6a8`. A nonzero id skips the decode and only marks the slot used with `FUN_0050f0f0`. Both arms then read the node of the block's `+4` word, call `grTexSource` through `[0x87eb98]` with the same texture and table, and tail-jump to `FUN_00509460` with `DAT_00880bf8` as the tex-combine state. Four callers (XrefsTo, measured 2026-12-26): `0x50c946` in `FUN_0050c890`, `0x50cba3` in `FUN_0050ca00`, `0x50ce95` in `FUN_0050cdd0` and `0x50d1d8` in `FUN_0050cf70`, the block and wall tile drawers | not compared with d2d yet |

## The globals and where they come from

`DAT_00880bf8` is the texture word both Glide calls take; `DAT_00880bfc` is the
subtile decode buffer and `DAT_00880c00` the floor's, which is what a wrong word
would read. `0x87eb48` is the subtile cache header, its `+4` at `0x87eb4c` the
slot count and its `+0x1c` at `0x87eb64` the node array pointer; a node is
`0x14` bytes and the bind writes the block into the word four bytes past the
node's own address. `0x72f6a8` holds `{5, 5, 0}` and `0x72f6bc` `{8, 8, 1}`, the
two mip tables video-drivers.md:495 pairs with the subtile and floor binds.
`0x6cc837` is the empty format string the report takes.

`0x87eab8` and `0x87eb98` are `grTexDownloadMipMap` and `grTexSource`
(video-drivers.md:318 and :329) and both read zero in the stock image, so the
oracle writes fake stub addresses into the slots themselves: a `CALL dword ptr
[slot]` reads the slot's own dword, and a `JMP` over the slot would leave the
call reading the `JMP`'s bytes as its target.

## What the oracle pins

Seventeen planted model defects, each caught: the sign test dropped and
inverted, the decode call dropped, the slot getter's header changed, both fatal
codes swapped, the past-the-count test inverted, the owner store's offset changed
and dropped, the download's table and level count changed and the call dropped,
the mark-used call dropped and its header changed, the source call dropped with
the wrong texture, and the tail's state changed.

Fixed cases cover a negative id and the most negative one, a zero id whose slot
comes back `0` and one past the count, a zero id that binds and one that binds
the last slot, a nonzero id, the first id, the last id and an id past the count,
an empty cache and an id word that wraps past `0x8000`. Forty-six more are random
at the default `--count 60`. Each case also pins the planted words as the run
leaves them, the block's id word against the branch that wrote it, the node's
owner word, `ESP` and `EIP` at `emu.RET_MAGIC`, `EBX` and `EBP` at zero and `EDX`
against the sign-extended id times five the node read leaves behind.

No callee body runs. The decode (`FUN_0050f910`), the slot getter
(`FUN_0050f2b0`) and the mark-used helper (`FUN_0050f0f0`) are hooked, as are the
diagnostic trio `FUN_00408090`, `FUN_00408a60` and `FUN_00681e09`, which answer
planted values so a fatal case falls through and can be compared. The node array
is a ramp across the mapped heap, so a wrong index or stride changes the word the
Glide calls are logged with.