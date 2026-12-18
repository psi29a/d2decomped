# The portal coord link pairs two units' positions `FUN_00553590`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x553590..0x5536db`, 2026-12-18. collision.md's batch 20 documents this function from its decompile as
`LinkPortalCoords` and notes the offsets were not re-read; this page re-reads them and ties the routine to
its oracle.

```text
00553598  MOV EDI,ECX / MOV ESI,EDX                  ; the two units
0055359a..005535ba  null unit -> line 0x753, null unit2 -> line 0x755, the fatal path:
                    0x408090 (runs for real), 0x408a60 with the line as its third stack word, exit(-1)
005535ca..005535f7  unit2's x: type 2/4/5 reads [path + 0xc] (no null check), else GetXPos(path)
                    (FUN_006488c0) or 0 with no path;  -> [ [unit + 0x14] + 0x20 ]
005535fa..00553627  unit2's y: the same gate, [path + 0x10] or GetYPos (FUN_00648900) or 0;
                    -> [ [unit + 0x14] + 0x24 ]
0055362a..00553657  the unit's own x, the gate on the unit's type -> [ [unit2 + 0x14] + 0x20 ]
0055365a..00553688  the unit's own y -> [ [unit2 + 0x14] + 0x24 ]
00553687  PUSH ESI / CALL FUN_00620bb0               ; unit_room(unit2), RET 4
00553692..005536ad  a room: PUSH buf / PUSH room / CALL FUN_00619730 (RET 8);
                    [ [unit + 0x14] + 0x18 ] = buf+0x10, [ .. + 0x1c ] = buf+0x14
005536b0..005536d3  the same pair for unit_room(unit) into unit2's data block
005536d6..005536db  POP EDI / POP ESI / MOV ESP,EBP / POP EBP / RET
```

Fastcall with no stack arguments and a 0x20-byte local buffer; the epilogue restores ESP from EBP, so the
function takes and pops nothing. EAX at return is the first rect dword when the unit's own room is
non-null, and 0 (the last `unit_room` answer) when it is null.

```sh
cd tools/emu
.venv/bin/python link_portal_coords.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00553590` | `link_portal_coords` | Fastcall (ECX unit, EDX unit2), no stack arguments, plain RET via `MOV ESP,EBP`. A null unit or unit2 raises the internal error at line 0x753 / 0x755. Each unit's data block (`[unit + 0x14]`) takes the other's x and y at +0x20 / +0x24: types 2, 4 and 5 read the static path's +0xc / +0x10 dwords with no null check, any other type reads through `FUN_006488c0` / `FUN_00648900` or takes 0 with no path. Then, when `unit_room` (FUN_00620bb0) answers a room, `FUN_00619730`'s rect buffer feeds the other's data block at +0x18 / +0x1c from the dwords at rect+0x10 / rect+0x14. XrefsTo: one call site, `FUN_0056cf40` at 0x56d110 (measured 2026-12-18) | no counterpart found in the tree (measured 2026-12-18) |

## What belongs to it

The type gate is the position idiom collision.md documents for the client handlers: types 2, 4 and 5 read
the static path (+0xc x, +0x10 y), any other type reads the dynamic path through `0x6488c0` (x) and
`0x648900` (y), or 0 when the path is null. structs.tsv maps those two getters to the dynamic path's
subtile words at +0x02 and +0x06 (`path_get_x`, `path_get_y`; both raise the internal error on a null
path, which is why the caller guards the null).

`unit_room` (FUN_00620bb0) is documented in names.tsv: types 2/4/5 take the static path's +0, other
types resolve through `FUN_00648a80`, no path gives 0, and a null unit asserts. `FUN_00619730` is the
room-rect getter collision.md's grid section cites ("`FUN_00619730` gives the rect"): its disassembly
(0x619730..0x61978b, measured 2026-12-18) copies eight dwords from room+0x4c into the buffer, or
zero-fills the buffer when the room is null, and a null buffer raises line 0xd1. The caller reads the
dwords at buffer+0x10 and +0x14, which land at room+0x5c and room+0x60 — past the room's subtile origin
and size that structs.tsv maps at +0x4c..+0x58 (act1-end.md), the fields collision.md's batch 20 calls
the room's tile-rect top-left.

The single call site sits in `FUN_0056cf40`, the routine object-event-player-moved-and-room-flags.md
re-read on 2026-12-10: it finds a free 3x3 spot in the destination level, makes the portal's twin there
and links the two objects both ways — the coords link is what pairs the twin's position with the
original's. The name `d2d_gamedata_player_moved` that Ghidra carries for it comes from the earlier
reading that same doc corrects.

## Oracle

`tools/emu/link_portal_coords.py` hooks the five callees — `FUN_006488c0`, `FUN_00648900`,
`FUN_00620bb0`, `FUN_00619730` and the fatal reporter `0x408a60` (which raises the line, taken as its
third stack word, exactly as unit_sunit_small.py does), while `0x408090` runs for real. The rig carves
the two units, their two data blocks, the two path blocks and the two room blocks out of one
allocation, so the model predicts each logged pointer; the blocks take a sentinel fill
(0x0C0FFEE0) and the static path's +0xc/+0x10 dwords are seeded per case. The rect hook writes the two
scripted dwords at buffer+0x10/+0x14 and logs the room.

The observables are the result (`ret` + EAX, or `halt` + the line), the ordered hook log, the four data
dwords at +0x18..+0x27 of each unit's data block, the 0x100-byte unit images (the function reads
them and writes nothing), EAX and ESP. Sixteen fixed cases cover both null halts, the static and dynamic
reads with null and present paths, the static set's three members, types past the set, both rooms null,
one null and both set, equal rect dwords and the mixed type pairs.

Seventeen mutants are planted — the static set dropping 4 or 5, the gate reading the wrong unit's type,
the static x and y offsets wrong, the dynamic null guard dropped, the path answer ignored, x and y
swapped, the data block offset wrong, the second pair stored into the wrong unit's block, the room
queries swapped, the rect writes dropped, the second rect dword wrong, the halt line off by one, the
second null check dropped, EAX zeroed and the last `unit_room` call dropped. Each is caught at
`--count 1` as well as on the default run.