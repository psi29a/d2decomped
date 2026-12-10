# FUN_005087a0 — `popup_list_draw`

A fastcall pass over a popup list (the type-0xb control d2win-messages.md documents, with its
selected row at +0x464) that draws the box and its rows' text. XrefsTo turns up no callers:
nothing dispatches to it from traced code.

## The disassembly (0x5087a0..0x5088b2)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x5087a9 / 0x5087ac | `CMP dword[ECX],0xb`, `JZ` | the type word must be 0xb; a wrong one aborts with id 0xc6 (0x5087ae) |
| 0x5087d0 / 0x5087dc | two `TEST` against [ESI+8] | the mask at +8 must set bits in both 0x6ce270 and 0x6ce268 (the same gate idiom slot_store_at_index uses) or the call answers 0 having touched nothing else |
| 0x5087e9..0x5087f4 | three `PUSH 0x3f`, `CALL FUN_004fb180` | a colour-sample helper (emblem_colours_init uses it) with the constant byte 0x3f; its low byte lands in [EBP-0x4] |
| 0x5087fa..0x508814 | four field reads, ±5 offsets | a rect block at EBP-0x14: `{c-5, d-e-5, f+c+5, d+5}` from the +0xc, +0x10, +0x14 and +0x18 fields (c, d, f, e in that order) |
| 0x508827 / 0x508842 | `CALL FUN_004f62a0` (rect outline), `CALL FUN_004f6300` (rect mode) | the block and 0xff go to the renderer's outline; then c-5, d+5, f+c+5, d-e-5, the kept byte and 2 go to rect mode |
| 0x50884c | `CALL FUN_00502ef0` with ECX=1 | set_font(1), return ignored |
| 0x508851..0x5088a0 | count at +0x40, rows from +0x44 in 0x84-byte steps | signed count positive: each row calls FUN_00502320 (d2d_common_glyph_top) with ECX=row pointer, EDX=c and stack (d + 20*(i-n+1), flags, 0); the xor-then-setnz-then-sub sequence yields flags = 3 exactly when i equals the selected row at +0x464 |
| 0x5088a1 / 0x5088ab | `MOV EAX,1` / `XOR EAX,EAX` | the main path answers 1; the gate failure answered 0 above |

Two notes for a port: the pointer argument advances by 20 bytes per row relative to d
(`(i-n+1)*5*4`, wrapping in 32 bits), and both rect calls read fields as unsigned 32-bit values,
so small c or d wrap through zero. The glyph loop's flags depend on the selected-row word even
though no traced caller of this function exists to set one visibly.

## The oracle

`tools/emu/popup_list_draw.py` runs each case against the real code and compares the outcome
(1, 0 or Fatal 0xc6) plus a log of the callees' arguments in call order with a Python model
that reads the object's own fields and recomputes the block, the mode arguments, the row
pointer arithmetic and the flags. Cases build their own popup object with chosen c/d/e/f
fields, mask, count and selected row, reset both gate masks (mode 1 clears the second so only
the first test passes) and preset what FUN_004fb180 returns. Modes cover a wrong type, a
one-sided gate failure, single-row happy paths, a negative count, a three-row walk hitting its
selected row, a wrap-around pointer offset with d near zero and an empty count. Mutants
`mask_either_gate`, `outline_rect_raw_c_d`, `glyph_ptr_no_scale5` and `sentinel_ignored` plant
an OR-shaped gate test, unoffset rect fields, glyph pointers without the x5 scale and flags that
ignore the selected row; each is caught when a generated case shows the mutant's
expectation disagreeing with the real run.

A bring-up note worth keeping: SETNZ only writes DL, so the flag sequence `xor edx / setnz dl /
sub edx,1 / and edx,3` reads as "3 on a match" rather than the natural reading of "nonzero on a
mismatch"; the raw bytes and the oracle's log agree on 3 at the selected row.