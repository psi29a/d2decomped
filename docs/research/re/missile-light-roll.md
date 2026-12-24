# SOURCE: the missile light roll — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `004cd1c0`, the call
collision.md:1561 notes inside the missile per-frame step. Read from the
disassembly (117 bytes, a plain `RET`) and its three callees; run by
`tools/emu/missile_light_roll.py` (`--mutation-check`), which hooks each callee
and records the registers and stack words it is handed. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x4cd1c0 0x4cd235`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004cd1c0` | `missile_light_roll` | Takes the unit in EBX, the caller's own register, with no stack arguments. The row is `[[0x744304] + 0xb64] + (unit + 4) * 0x1a4` when that index is at least 0 and below the count at +0xb6c, else no row. With either of the bits 0x100 and 0x200 set in the unit's flags at +0x44, or no light record at +0x64, it returns. Otherwise `FUN_00474350` of the record (the radius) is compared signed with the row's +0x130 byte; at or above it, `seed_rand_below` of the unit's seed pair at +0x20 below the row's +0x131 byte is added to that byte and tail-called into `FUN_00474290` with the record. One caller (XrefsTo, measured 2026-12-15): `FUN_004d2c70` at 0x4d2caf, which calls it while the row's +0x131 byte is set | `rules::flicker_to` (components/rules/world/light.cpp), each 40 ms in view.cpp |

## The three callees

`FUN_00474350(record)` returns `(signed)(record + 0x18 >> 3)` and is fatal at
line 0x155 on a null record; unit-player-trace.md reads it as the light radius
of the record `FUN_00474160` stores at unit +0x64. `FUN_0045c3e0` is
`seed_rand_below`, named in missiles.md and documented in names.tsv: the seed
pair is the unit's own +0x20 / +0x24. `FUN_00474290(record, value)` returns on
a value of zero or less, clamps it to 0x12, is fatal at line 0x131 on a null
record and otherwise stores `value * 8` at record +0x1c.

## What the oracle pins

Sixteen planted model defects, each caught: the first or last row used in place
of the indexed one, the row's two bytes swapped, the count bound one short, the
flags test dropped, its mask 0x100 instead of 0x300, the null record check
dropped, the radius call dropped, its gate dropped or inverted, that gate
compared unsigned, the seed pair swapped, the roll count taken from the base
byte, the base left out of the stored value, the store dropped and the unit
passed to it in place of the record. Fixed cases cover an in-range index on the
first, middle and last row, an index past the count, a negative index, either
flag bit, other flag bits, a missing record, a negative radius and a gate that
lands exactly on the base; 17 more are random at the default --count 32.

Two details the cases pin through the real code: the radius compare is signed,
so a radius of 0xFFFFFFFF stops where an unsigned compare would go on, and the
value stored is the roll result plus the base byte, not the row's count byte.
A missing row with a live record would read the byte pair at address 0x130, so
the out-of-range cases leave the record null, the shape `FUN_004d2c70` keeps by
only calling this while the row exists.
