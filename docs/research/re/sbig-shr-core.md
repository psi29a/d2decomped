# sbig_shr_core — FUN_00422e70 (game.exe 1.14d)

`FUN_00422e70` (`0x422e70..0x422fb8`) is the core of Storm's SBig right shift:
`EAX` a shift count n, the number to shift at `[EBP+8]`, the destination number
in ESI, `RET 4`. Its callers are the wrapper `sbig_shr` (FUN_00423aa0, "dst =
a >> n"), two uses inside `sbig_pow_2_core` (FUN_00424700), one in FUN_00423dc0
and one in FUN_00425350; `XrefsTo` measured 5 call sites on 2026-12-28. The name
follows the family's `_core` suffix, mirroring `sbig_shl_core` (FUN_00422d00).

The body reads n as s = n & 31 bits within one dword plus w = n >> 5 whole
dwords, and takes the source's live digits between `[src+0x10]` (base index) and
`[src+4]` (count) out of the array at `[src+8]`. Output word w is the first one
written: for each position it combines digit i shifted right by s with digit i+1
shifted left by 32 − s (positions past the source's count read as zero),
accumulating one word per step. When the whole shift lands past the source's
digits the loop is skipped and the tail only adjusts the destination's count.
Each accumulated word is written into the destination's ring at its own base
`[dst+0x10]` plus the running index: positions past the destination's count grow
it first — the step from `sbig_grow_step` (0x4210a0) when `[dst+0xc]` is 0,
rounded up by `sbig_resize` (0x4216e0), with the new part zero-filled through
FUN_0041d300 — and the count at `[dst+4]` is then stored. The loop's exit path
(0x422f76) grows the destination the same way without the zero-fill, and the
function returns without a renormalisation call, so a shift that empties the
high words leaves the count adjusted rather than shrinking it. A shift count of
32 skips the high-word merge entirely (s = 0).

## Oracle

`tools/emu/sbig_shr_core.py` runs game.exe 1.14d's own code: each case builds
the source through SBigFromBinary (FUN_00423850) and a fresh zeroed destination
through SBigNew (FUN_00423950), calls FUN_00422e70 with n in EAX, the source on
the stack and the destination in ESI, then reads the result back with
SBigToBinaryBuffer (FUN_00423b30), which drops high zero bytes. The model is
Python's `a >> n`. Seven fixed cases cover an empty source, s = 0, both sides of
the word boundary (31/32/33) and a shift wider than the source; random cases
re-roll up to 320-bit values and shifts to 95. SMemAlloc / SMemReAlloc are hooked
as in sbig_api.py so the destination's internal growth runs on emulator memory.

Four mutants are planted in the model: `shr_one_less`, `shift_32_more`,
`mask_n_to_low5` (the w = n >> 5 part of the count dropped) and `zero_result`.
Each is caught by a fixed case, so a small mutation run covers the set.

Trace date: 2026-12-28.