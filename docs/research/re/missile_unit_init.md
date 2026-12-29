# SOURCE: a unit's missile row is turned into its client-side path setup — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `004cd0a0`, the step
units.md:312 describes as reading a Missiles.txt row and setting mode, path and
collision flags. Read from the disassembly (203 bytes, `RET 0xc`) and its five
callees; run by `tools/emu/missile_unit_init.py` (`--mutation-check`), which
hooks each callee, records the registers and stack words it is handed and the
stores the real callee makes. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x4cd0a0 0x4cd16b`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004cd0a0` | `missile_unit_init` | Custom registers: **ECX** the unit, **EDX** the room, two stack words at `[EBP+8]` and `[EBP+0xc]`. A null unit, a row index at +4 below zero, or an index at or past the count word at `[[0x744304]+0xb6c]` skips to the epilogue with nothing done. Past the gates the index is scaled by 0x1a4 and added to the row base at `[[0x744304]+0xb64]`, giving the Missiles.txt row. `missile_data_alloc` (`FUN_0064a100`, RET 4) runs on the unit and its answer is stored at row +0x14, then `FUN_00624690(row +0x183, unit)` sets the unit's mode at +0x10. `unit_path_make` (`FUN_00649d00`, RET 0x18) takes the two stack words, the room, the unit, the row and a trailing 1, and its path record lands at unit +0x2c. `path_restamp_bits` (`FUN_00648c30`, RET 8) restamps that record with 0x40 when the row's +0x184 byte is set and with 0 otherwise. `FUN_00648ce0` (RET 8) stores the dword at `[row +0x183]*8 + 0x72a354` at record +0x50. The tail then tests the row's +0x187 byte against the mask byte at `0x6ce278` (stock 0x10): a hit ORs bit 2 into the unit's flag word at +0xc4, a miss clears it, and in both cases bits 1 and 3 are cleared and bit 5 forced. One caller (XrefsTo, measured 2026-12-24): `LAB_004cd105`'s function, which monster-ai.md:259 cites | not compared with d2d yet |

## The row lookup and the mask table

The row lookup is the one missile_light_roll (`004cd1c0`) performs: the same
`[[0x744304]+0xb64]` base, the same 0x1a4 stride and the same count word at
+0xb6c, so both read the Missiles.txt row of the unit whose index sits at +4.

The nine 8-byte slots at `0x72a354`, read out of the binary, carry
`(0, 0x4ccfe0) (0x84, 0x4ccfb0) (0x104, 0x4cd020) (0x184, 0) (0, 0x4ccfb0)
(0x104, 0) (4, 0x4cd050) (0x40, 0x4cd020) (0x185, 0)`. Their first words match
the collision-mask column `DAT_0073c724` that missiles.md:49 names as
`[CollideType]`, the value path +0x50 receives; the second words are labels
inside `FUN_004ccf40`, the client's candidate-unit filter missiles.md:1745
describes. path.md:85 names `FUN_00648ce0` as the collision pattern setter, so
the store here installs the row's mask on the fresh path record.

The mask byte at `0x6ce278` is the queue bit stats.md:326 records for row +5;
cursor-units.md:409 measures its stock value 0x10. The table at `0x6ce268`
holds `1 << i` for i from 0, which is how the byte gets its value.

## What the oracle pins

Sixteen planted model defects, each caught: the row index bound dropped or moved
to the count's neighbour word, the stride taken as 0x100 or 0x200 bytes, the row
base read from +0xb6c in place of +0xb64, the missile data store placed at unit
+0x18, the mode call given the row's +0x184 byte, the path record stored at unit
+0x30, the restamp bits taken as 0x20 or as the row byte itself, the field table
indexed by the mode byte shifted one slot, the field store dropped, the tested
row byte read from +0x184, the mask byte taken as 0x04, the flag branch's bit
taken as bit 0, the clear branch's mask clearing bit 4, and the tail's forced
bit 5 removed.

Fixed cases cover an in-range index, the first and last row, the first index
past the count, a negative index, a null unit, a count short of the rows planted
and rows planted past the count; both sides of the +0x184 gate; both sides of
the +4 test on a word that already carries the bit either branch writes, with
the tail's own mask clearing bit 1 or bit 3 so only the branch's write is left to
check; a mode byte past the scripted field table; and a flag word carrying bits
the tail's mask clears. Forty-five more are random at the default `--count 60`.

Two details the cases pin through the real code: the record address the field
store writes through comes back from the path stub, so a dropped store shows as
an untouched sentinel at record +0x50, and the tail's mask runs after either
branch, so a flag branch that writes the wrong bit is only visible when the tail
leaves that bit alone.