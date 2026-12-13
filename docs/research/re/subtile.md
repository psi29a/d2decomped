# Subtiles — game.exe 1.14d

`Src/SubTile.cpp`'s helpers, the isometric window they share and the
0x14-byte descriptor two of them fill. The assert strings in
`game-srcfiles.tsv` place `0x60d510`, `0x60d7e0` and `0x60d9c0` in
`Src/SubTile.cpp`; `0x60d6f0`, `0x60d840`, `0x60da80` and `0x60db20` are the
same file's compression pipeline, and `0x60d280` / `0x60d310` / `0x60d3a0` are
the run scans it uses (below).

A subtile is 0x200 bytes: sixteen rows of 0x20. The window the helpers look at
starts at `+0xe` with four bytes, widens by four per row down to row 7 (`+0`
and 0x20 bytes), then narrows back: row 14 is the last one read (`+0xe`, four
bytes) and row 15 is not read. The fifteen windows hold 0x100 bytes.

The descriptor is 0x14 bytes: a word at `+0x8`, the word size at `+0xa` and the
data pointer at `+0x10`.

## DIAMOND: FUN_0060d9c0

`[EBP+8]` the descriptor, `[EBP+0xc]` the source, `RET 8`. Allocates 0x100
bytes (file `0x6e61f8`, line `0x185`), zeroes them, copies each window into
the buffer end to end, then writes `1` at `+0x8`, `0x100` at `+0xa` and the
buffer at `+0x10`. The descriptor's other bytes are left as they were. The
`memset` is redundant — the fifteen windows fill the 0x100 bytes — so the
oracle checks the bytes and the descriptor, not the zeroing.

## HOLES: FUN_0060d7e0

The buffer arrives in `EAX`, nothing on the stack. Walks the fifteen windows
and answers 1 on the first zero byte, 0 when the window has none. A zero
outside the window — row 15 included — is not seen.

## GRID: FUN_0060d510

`ECX` the source grid, `EDX` a second one or zero, the descriptor comes back in
`EAX`. With `EDX` zero the grid comes from `FUN_0060d430`, whose size is kept
and truncated into the word at `+0xa`; the five dwords of the descriptor are
zeroed first.

The `EDX` branch is dead as written: it copies 0xc00 bytes and sets the size to
0xc00, and `CMP ESI,0xffff / JG 0x60d597` sends anything at or below 0xffff to
the fatal-error report (`FUN_00408a60`, line 0x70). Running that branch in this
emulator reaches the report, so the oracle covers only the path the game can
take. Any future port should not reproduce the copy branch as if it worked.

## RUN: FUN_0060d310

`ECX` the byte to match, `EDX` the scan start, `[EBP+8]` the end (exclusive),
`[EBP+0xc]` the cap on the count (`0x7f` at both its callers, `GRID`'s pack
loop and the bigger compression pipeline's — both always pass `ECX` 0, so in
practice this counts a run of zero bytes), `[EBP+0x10]` and `[EBP+0x14]` two
out-flags, `RET 0x10`. Fatal (`FUN_00408a60`, line `0x45`) when the end isn't
past the start.

Counts matching bytes from the start, up to the cap or the end, whichever
comes first, and returns that count. Past the loop:

- Reached the end while still matching: `*[EBP+0x10] = 1` (EOF), `*[EBP+0x14]
  = 0`, return.
- Stopped short (a different byte, or the cap): `*[EBP+0x10] = 0`, then a
  second, uncapped scan from where the first stopped counts how much further
  the *same* run goes (its own count isn't given back — only whether it
  reaches the end): `*[EBP+0x14] = 1` only if that second scan runs all the
  way to the end too. A real run under the cap, stopped by a different byte,
  always answers 0 here, since the second scan starts on that different byte
  and advances zero steps.

## Re-check

    tools/emu/.venv/bin/python tools/emu/subtile_diamond.py   --exe game.exe --mutation-check
    tools/emu/.venv/bin/python tools/emu/subtile_holes.py     --exe game.exe --mutation-check
    tools/emu/.venv/bin/python tools/emu/subtile_grid.py      --exe game.exe --mutation-check
    tools/emu/.venv/bin/python tools/emu/subtile_run_count.py --exe game.exe --mutation-check

Each exits non-zero on a disagreement and, with `--mutation-check`, on a defect
its cases miss. The first three share `tools/emu/_tile_rig.py`; the fourth
needs no allocator or grid, so it runs game.exe's function directly on a
plain buffer.

## FREE: FUN_0060ce00

`ECX` the 0x80-bucket table `FUN_0060cdb0` builds, nothing answered. For each
bucket: each node of its `+0xc` chain (next at `+4`), then the node itself,
then the sibling at `+0x10` — read before the frees — and the bucket cleared;
the table is freed last. The 0x80 buckets are visited whatever the table holds,
and the `+0xc` write lands in memory the allocator already took back, so a port
writes nothing there. The allocator calls carry `.\SRC\FindTiles.cpp`
(`0x6e61d4`), and `frontier-ring.md` has the allocator and the two insertions.

## The run scans `FUN_0060d280`, `FUN_0060d3a0`, `FUN_0060d310`

Three copies of one loop: count a run of one byte up to a cap, then skip the
rest of the same run, and report with two flags whether the counted run and the
skipped one reached the end of the range. Each asserts that the start is below
the end (lines 0x19, 0x6f and 0x45).

| Function | Counts | The byte comes from | Stack (`ret`) |
|---|---|---|---|
| `FUN_0060d280` | bytes equal to it | the first byte of the range | cap, `&first`, `&second` (`0xc`) |
| `FUN_0060d310` | bytes equal to it | `CL`, truncated to a byte | end, cap, `&first`, `&second` (`0x10`), start in EDX |
| `FUN_0060d3a0` | bytes **not** equal to it | the first stack word | byte, cap, `&first`, `&second` (`0x10`) |

`0x60d3a0`'s skip loop walks the run of the byte itself, which is how the row
encoder measures a row's literals: the caller's pointer is left at the first
byte after them, so the zeros that follow are counted by the next zero scan.

## The pixel decoders `FUN_0060d6f0` and `FUN_0060d5b0`

Both turn three bytes a pixel into one byte each: a pixel equal to the key's
three bytes becomes 0, any other is handed to a callback as three `dword`
arguments and the callback's low byte is stored. A zero answer is fatal (line
0xe4). The callback is a `ret 0xc` callee — neither call site adjusts the
stack — and the body pushes the pixel's first byte in `EAX` without masking it,
so the callback's first argument carries whatever EAX held above `AL` (the
output pointer, in `FUN_0060d6f0`). A port passes the byte and nothing else.

`FUN_0060d6f0` (the pixels, their byte count, the key, the callback) allocates
`count / 3` bytes and answers them; `FUN_0060d5b0` (ECX the destination
descriptor, EDX the source, the key and the callback on the stack) copies the
source's four dwords, divides the source's `+0xa` size word by three — zero is
fatal on line 0x8e, `0x10000` on 0x8f — and stores the bytes in a block of its
own, with bit 0 of the flags set. The `AND` that clears bit 0 before the `OR`
that sets it does not show.

`FUN_0060da80` runs the first into the encoder above; `FUN_0060a650` calls
`0x60d5b0` itself at `0x60a675`.

## ENCODE: FUN_0060d840

`EAX` the 0x200-byte subtile, `[EBP+8]` the descriptor, `RET 4`. Allocates
0x5af bytes of scratch (line 0x128), then walks fifteen rows, not sixteen — the
row the isometric window stops at — and writes each as

- the row's leading zeros capped at 0x7f (`FUN_0060d310`, `CL` 0), as one byte
  `0x80 | count`;
- the literals that follow, as their count and then the bytes (`FUN_0060d3a0`
  with byte 0);
- `0x00 0x00` at the row's end.

With 0x20-byte rows neither cap binds: a zero run cannot reach 0x7f, so the
single-byte branch and the second flag of the zero scan decide nothing here. The bytes are then copied into a block of their own (`0x10000` is fatal,
line 0x166), the descriptor gets bits 0 and 2 of its flags, the size in its
`+0xa` word and the copy at `+0x10`, and the scratch is freed.

## RE-ENCODE: FUN_0060da80

`EAX` the source descriptor, `ECX` the pixel callback, `EDI` the destination,
`[EBP+8]` the key, `RET 4`. Decodes the source with `FUN_0060d6f0` (three bytes
a pixel, the key's pixel to 0), then decides on the decoded 0x200 bytes:

- a block of zeros: the destination's `+0x8` word, `+0xa` word and `+0x10` pointer are
  cleared and nothing is packed;
- a zero in the window: `FUN_0060d840`'s run-length form;
- no zero in the window: `FUN_0060d9c0`'s grid form.

The decoded block is freed on each path. The zero scan reads 0x200 bytes
whatever the block holds, so a source under 0x600 bytes makes the body read
past its own allocation: the oracle keeps to 0x600 and above and says so.

## RE-ENCODE IN PLACE: FUN_0060db20

`ECX` the descriptor, nothing on the stack, nothing answered. Takes the block at
`+0x10`, picks `FUN_0060d840` or `FUN_0060d9c0` by `FUN_0060d7e0`'s hole scan,
and frees the old block (line 0x1de). `FUN_0060a650` (`dt1.md`) runs it for a
DT1 block of format 0x2000, and `FUN_0060da80` above for 0x1000.

## Re-check

    tools/emu/.venv/bin/python tools/emu/subtile_diamond.py --exe game.exe --mutation-check
    tools/emu/.venv/bin/python tools/emu/subtile_holes.py   --exe game.exe --mutation-check
    tools/emu/.venv/bin/python tools/emu/subtile_grid.py    --exe game.exe --mutation-check
    tools/emu/.venv/bin/python tools/emu/subtile_encode.py  --exe game.exe --mutation-check
    tools/emu/.venv/bin/python tools/emu/subtile_reencode.py --exe game.exe --mutation-check
    tools/emu/.venv/bin/python tools/emu/subtile_reencode_self.py --exe game.exe --mutation-check
    tools/emu/.venv/bin/python tools/emu/row_run_equal.py    --exe game.exe --mutation-check
    tools/emu/.venv/bin/python tools/emu/row_run_unequal.py  --exe game.exe --mutation-check
    tools/emu/.venv/bin/python tools/emu/subtile_pixels_decode.py     --exe game.exe --mutation-check
    tools/emu/.venv/bin/python tools/emu/subtile_descriptor_decode.py --exe game.exe --mutation-check
    tools/emu/.venv/bin/python tools/emu/tile_hash_free.py --exe game.exe --mutation-check

Each exits non-zero on a disagreement and, with `--mutation-check`, on a defect
its cases miss. The helpers share `tools/emu/_tile_rig.py`; the codec ones add
`tools/emu/_codec_rig.py`.
