# sbig_shl_core — FUN_00422d00 (game.exe 1.14d)

`FUN_00422d00` (`0x422d00..0x422e65`) is the core of Storm's SBig left shift:
`EAX` a shift count n, the number to shift at `[EBP+8]`, the destination number
in EDI, `RET 4`. Its callers are the wrapper `sbig_shl` (FUN_00423a80, "dst =
a << n") and two uses inside FUN_00423dc0; `XrefsTo` measured 4 call sites on
2026-12-15. The name follows the family's `_core` suffix (`sbig_mul_mod_core`,
`sbig_bytes_copy_to_core`).

The body reads n as s = n & 31 bits within one dword plus w = n >> 5 whole
dwords, and takes the source's live digits between `[src+0x10]` (base index)
and `[src+4]` (count) out of the array at `[src+8]`. For each output word
position it combines digit i shifted left by s with digit i-1 shifted right by
32 − s (positions past either end read as zero), accumulating one word per
step; a width of zero digits skips the loop. Each accumulated word is written
into EDI's ring at its own base `[EDI+0x10]` plus the running index: positions
past EDI's count grow the destination first — the step from `sbig_grow_step`
(0x4210a0) when `[EDI+0xc]` is 0, rounded up by `sbig_resize` (0x4216e0), with
the new part zero-filled through FUN_0041d300 — and the number ends with a
renormalisation call to FUN_00422140. A shift count of 32 skips the low-word
merge entirely (s = 0).

## Oracle

`tools/emu/sbig_shift_left.py` runs game.exe 1.14d's own code: each case builds
the source through SBigFromBinary (FUN_00423850) and a fresh zeroed destination
through SBigNew (FUN_00423950), calls FUN_00422d00 with n in EAX, the source on
the stack and the destination in EDI, then reads the result back with
SBigToBinaryBuffer (FUN_00423b30), which drops high zero bytes. The model is
Python's `a << n`. Seven fixed cases cover an empty source, s = 0, both sides
of the word boundary (31/32/33) and a two-word shift; random cases re-roll up
to 320-bit values and shifts to 95. SMemAlloc / SMemReAlloc are hooked as in
sbig_api.py so the destination's internal growth runs on emulator memory.

Four mutants are planted in the model: `shl_one_less`, `shift_32_more`,
`mask_n_to_low5` (the w = n >> 5 part of the count dropped) and `zero_result`.
Each is caught by a fixed case, so a small mutation run covers the set.

Trace date: 2026-12-15.