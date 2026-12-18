# FUN_0064cbe0 — `room_collision_grid_word_andnot`

collision.md's batch-31 section names this function for the OR setter it pairs
with: "The clear twin at `0064cbe0` (NOT then AND)" of `FUN_0064cb90`
(`room_collision_grid_word_or`, its own oracle). The stamp family write-up in
the same document describes each sibling reading the room's grid through
`FUN_0061a010` ("`{x0, y0, w, h, .., +0x20 words}`").

## The shape (0x64cbe0..0x64cc27, four stack dwords, RET 0x10)

| Address   | Instruction                              | Reading                                                |
|-----------|------------------------------------------|--------------------------------------------------------|
| 0x64cbe3  | `MOV ECX,[EBP+8]` …                      | a0 the room record, a1 x into EDI, a2 y into ESI       |
| 0x64cbf1  | `CALL 0x463740` with ECX=a0, EDX=x, y pushed | the point lookup picks a cell record                  |
| 0x64cbfc  | `CALL 0x61a010`                          | that cell's grid record                                |
| 0x64cc0c  | `SUB/IMUL/SUB/ADD`                       | `(y - [g+4]) * [g+8] - [g+0] + x`, 32-bit wrap         |
| 0x64cc17  | `LEA EAX,[ECX+EAX*2]`                    | word `index` of the array at `[g+0x20]`                |
| 0x64cc1d  | `NOT ECX` (a3) / `AND word [EAX],CX`     | a3's low word clears itself out of that cell           |

A zero from either lookup stops the function with EAX at 0; a null base at
`[g+0x20]` leaves EAX on the grid record; the write path leaves EAX on the cell
address. No bounds check runs — a bad index writes wherever it lands. The two call sites in `FUN_004afce0` clear the surfacing masks 0x1000 then 0x100
(collision.md); `d2d_missile_do_stamp_then_strike` sets a separate mask, 0x40,
so these clears do not remove the missile's bit.

## The oracle

`tools/emu/room_collision_grid_word_andnot.py` hooks both lookups so the test
supplies the cell, the grid fields and the base array, then models the index and
the clear. Fixed cases cover a mid-array clear of bit 6, junk above the flag
word, a null point lookup, a null room record stopped by the guard, a grid
getter returning null on a live room and a null base; random cases mix origins, strides, out-of-range x/y and null paths, and
check EAX on each stop path too. Five planted defects — x playing the row and y
the column, either origin term dropped, the mask applied without its complement
and the byte offset skipping the ×2 — each diverge on a fixed case at both
`--count 60` and `--count 1`. Checks game.exe only.