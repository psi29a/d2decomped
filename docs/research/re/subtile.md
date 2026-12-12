# Subtiles — game.exe 1.14d

`Src/SubTile.cpp`'s helpers, the isometric window they share and the
0x14-byte descriptor two of them fill. The assert strings in
`game-srcfiles.tsv` place `0x60d510`, `0x60d7e0` and `0x60d9c0` in
`Src/SubTile.cpp`; `0x60d6f0`, `0x60d840` and `0x60da80` are the same file's
compression pipeline, covered by their own oracles.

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
