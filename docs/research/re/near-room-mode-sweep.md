# SOURCE: the near-room mode sweep — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `004608c0`, read from
its disassembly (111 bytes, no arguments, a plain `RET`) and from its two
callers and four callees; run by `tools/emu/near_room_mode_sweep.py`
(`--mutation-check`), which hooks the two lookups, the state test and the mode
load and leaves the near-list accessor native. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x4608c0 0x460930`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004608c0` | `near_room_mode_sweep` | No arguments. Takes the client player (`FUN_00463de0`) and its room (`FUN_004646a0`), returns when either is null, reads the room's near list through `FUN_00619790`, then for each near room walks the unit list at room + 0x74 through unit + 0xe8. A unit whose type word at + 0 is 1 gets the state test `FUN_00639df0(unit, 0x3f)`; when that returns nonzero, `gfx_unit_mode_load` (`FUN_00470610`) runs on it with EDX zero. Two callers (XrefsTo, measured 2026-12-15): 0x460d3e in `FUN_00460bf0` and 0x460dd2 in `FUN_00460d50`, the player unit init and its free documented in unit-player-trace.md | not compared with d2d yet |

## The near list (native in the oracle)

`FUN_00619790(room, &array, &count)` is `RET 0xc` and copies `room + 0` into
the array and `room + 0x24` into the count; a null room takes the internal
error path at line 0xec. The sweep guards a null room before the call, so the
assert stays out of the run, and leaving the accessor native makes the two
offsets part of what the cases pin. cursor-units.md reads the same pair for
the label walk.

## The two filters

The type word at unit + 0 selects the branch inside `gfx_unit_mode_load`: 0
goes to `FUN_0046e740`, 1 to `FUN_0046f9e0`, 2 to `FUN_0046e980` and anything
else to the fatal path at line 0xd26 (Gfx.cpp 0xd17, 0xd26, the names.tsv row
for that address). The sweep keeps type 1, the monster branch.

`FUN_00639df0(unit, index)` is `RET 8` and returns 0 unless the unit exists,
its type word is 0, 1 or 3, and the index is between 0 and the count at
`[0x744304] + 0xc4`; otherwise it returns `FUN_00625b70(unit, index)`. The
sweep asks for index 0x3f, the state collision.md tests units by.

## What the oracle pins

Nineteen planted model defects, each caught: a dropped player or room lookup,
either null guard dropped, the room count one short or the last room walked
twice, the walk dropped, a room's unit list read as empty, only the first unit
of a chain, the first unit skipped, the chain reversed, the type test dropped,
the type value wrong, the state index 0x3e, the state result inverted or
ignored, the mode load dropped, the room passed to the mode load in place of
the unit and EDX one instead of zero. Fixed cases cover an empty near list,
type words 0 and 3, a state test that fails, a mixed chain, three rooms, a
null player, a null room and a room with no units; 20 more are random.
