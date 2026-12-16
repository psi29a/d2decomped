# FUN_006b83a0 — `tile_shadow_perspective_blit`

One caller, `FUN_006b86f0` (unnamed in names.tsv); the body is 841 bytes and returns 1
when at least one tile was drawn, else 0. The routine lays a run of tiles into the
corner-pair grid at 0x971450 with a perspective projection, then hands the filled grid
to an indexed method for the final blit.

## Shape

EDX = the x base, ECX = the tile device (record count at +0x50, record table at +0x54),
stack a1 = the raw y (`[t+8]` shifted left 13 in the prologue along with EBX's x),
a2 = a palette row byte, a3 = alpha, a4 = the side selector; `RET 0x10`.

Per outer iteration (counter `[t-8]`, stepping 0x14):

- FUN_006b7fd0 fills a 16-byte frame rect and drops the margin value q =
  (width + width%4) >> 2 through `[t-0x18]`: negated on side 1, positive on side 2;
  other sides leave the prologue's zero. It shrinks the rect's right field by q on the
  two margin sides. The left field is copied to float form at `[t-0x24]` for gate A.
- Tile records are read as words: +0 raw x, +2 y with a +0x60 bias; handle at +4 must
  be 1 or the tile is culled. From those, `a = sar(ty+0x60, 5)` and `b = sar(tx, 5)`
  seed two Q16 bases (`((b+2a)<<16)-0x38000` for x, `((2a-b)<<16)+0x18000` for y).
- Four corner projections run through FUN_006b9860 (origins at 0x981740/44) and store
  float pairs at the grid slots 0x971450/54 (A), 0x9715d0/d4 (B), 0x971610/14 (C) and
  0x971490/94 (D). Each call's y input rides the frame dword that held the side value
  at entry; the callee overwrites it with out_y, which is read back for the store.
- A gate maze on the x87 picks draw vs skip. The comparisons are not clean: block A
  compares left against gx with FCOM/JP on the parity of AH&0x41, then FCOMP ST2 —
  the second operand sits at a slot reached through an unbalanced pop chain — while
  blocks B..D reuse whatever residue earlier blocks left. The model therefore runs a
  literal x87 emulator with QEMU/unicorn 2.1.4 semantics, including parity on even
  popcount and FCOMP's single pop (verified against translate.c and cc_helper.c).
- Drawn tiles get one bounds call (FUN_006bba00) per tile, then the vertex walk: ESI
  resets to 0x971450 and fills slots in groups of three vertices (counter at `[t-0x1c]`),
  each group advancing x by +0x8000 and y by −0x8000 per vertex, stopping once ESI
  reaches 0x971630 (fifteen slots). Per vertex the callee writes out_x to `[t-4]` and
  out_y to `[t+0x14]`; the loop stores the y as a float at slot+4 first, then FILDs
  out_x, adds the margin float, and stores at the slot; FUN_006b9730 writes the
  palette dword at slot+0x10. Its merge order puts alpha in the top byte (the MOV DH
  of a3 runs before the shifts), with three selector-byte lookups into the 64 KiB
  colour table filling the rest.

The tail ends in an indexed call through the object chain at 0x970e78 to method +0x74
with seven pushed arguments; on return the outer loop re-arms for the next tile.

## The oracle

`tools/emu/tile_shadow_perspective_blit.py` runs FUN_006b83a0 against game.exe 1.14d
with the projection table, palette, margin globals, pool markers and object chain
filled from deterministic formulas shared by rig and model; the observable is the
ordered store trace over the grid span (write callback), the stub-call events for the
bounds and final methods, and the return value. The x87 emulator carries QEMU's FCOMP/
FCOMPP pop counts and the parity flag convention so the gate maze replays exactly.

Fixed cases c0–c5 cover the gate fall-through with three tiles near the view centre,
two far-corner views, the side-1 margin path (the negative stored q) and an empty
count that exercises only the entry guard. Eight mutants are planted in the model
only (`gate_corner_swapped`, `dy_origin_x`, `corner_offset_slip`, `vertex_walk_sign_flip`,
`colour_alpha_position`, `colour_selector_swap`, `rect_margin_sign_flip`,
`count_off_by_one`); case 0 fires six of them on its own, `rect_margin_sign_flip`
needs the side-1 case and `count_off_by_one` runs past the end of the fixed set.
The fixed set catches each of the eight at both the default case count and a
single-case run.

Trace date: 2026-12-13.