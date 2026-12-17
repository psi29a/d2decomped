# FUN_004afb60 — `unit_sequence_warm`

collision.md's batch-14 section already describes this function under the title
"Warming a sequence's graphics row by row", and it is the only record here: no
formal parameter exists in the decompile (Ghidra shows an unaffiliated EDI),
but both call sites in `FUN_004aff60` (`004b0c88` and `004b0d08`, measured
2026-12-17 by XrefsTo: `004b0c88` and `004b0d08`) load EDI from their own unit,
so EDI is the unit. The callees are known: `FUN_006633b0` returns the unit's
sequence pointer, `FUN_006633d0` its length in rows as a word shifted left by 8
(units.md:40), `FUN_00663410` is the four-output sequence-row reader (mode /
frame / direction / event, units.md:39) and `FUN_00470610` is
`gfx_unit_mode_load` (names.tsv:779).

## The disassembly (0x4afb60..0x4afbbd)

| Address   | Instruction                          | Reading                                             |
|-----------|--------------------------------------|-----------------------------------------------------|
| 0x4afb69  | `CALL 0x006633b0` → `[EBP-0x4]`      | the sequence pointer, kept as a local                 |
| 0x4afb72  | `CALL 0x006633d0` / `SAR EBX,8`      | the length word; the signed row count is its top bits |
| 0x4afb7e  | `TEST EBX,EBX` / `JLE 0x004afbb8`    | a count of 0 or less skips the loop with both reads done |
| 0x4afb82  | six pushes of locals and `ESI << 8`, twice | `CALL 0x00663410(sequence, row<<8, row<<8, &out0..&out3)` — one reader call per row; the callee cleans the seven words (no `ADD ESP` after it) |
| 0x4afba5  | `MOV [EDI+0x10],ECX`                 | only out0 is kept, in the unit's +0x10 frame-data field (units.md:47 reads it as `+0x10 + frame`) |
| 0x4afbac  | `CALL 0x00470610` with ECX EDI, EDX 0 | gfx_unit_mode_load for the unit before the next row   |
| 0x4afbb8  | `POP`s / `MOV ESP,EBP` / `RET`       | plain RET; +0x10 keeps the last row's value, unrestored |

Net behaviour: walk each row of the unit's current sequence once, loading
(caching) that row's mode graphics in turn, and leave the last row's frame value
in +0x10. collision.md marks out1..out3 as untraced reads that land in locals
and are discarded; why the row index is passed as both reader arguments is not
explained there either.

## The oracle

`tools/emu/unit_sequence_warm.py` hooks the four callees — the sequence and
length getters (no stack words), `FUN_00663410` (seven) and gfx_unit_mode_load
(no stack words) — scripts a sequence pointer and a length word per case, and
writes a distinct first-output value per row from the reader stub. For each case
it compares the tagged call log (including the unit's +0x10 value seen by each
mode-load hook) with a Python model, the +0x10 store afterwards with a
stray-write trap at +0x14, the returned EAX — the mode-load stub's answer
along the loop path and the length word when the guard skips it — and the
post-call ESP after the plain RET; random padding brings the total to the
requested `--count` (at least the fixed set's size), and the fixed cases include
a zero count and a negative one. Planted
defects — an unshifted row argument, a skipped first row, dropped mode
loads, a wrong store offset, an incremented "to" argument, one extra iteration
and a delayed store — each diverge on a fixed case and are caught at the default count and
at `--count 1`. Checks game.exe only; d2d has no counterpart yet.