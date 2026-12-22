# SOURCE: unit move report — game.exe 1.14d

Row of `build/gaps/functions.tsv` that carried status `cited`: `00480ef0`
(310 bytes), module UNIT, source column UNIT, file `UNIT/UnitMode.cpp`, one
caller and seven callees. It is cited at collision.md:1330 (command 7's record
arm: ``with a record `FUN_00480ef0(unit, a, b, result)```), read in prose at
collision.md:1341-1354, cross-referenced at collision.md:1604 and listed as a
caller of `client_position_correction` at position-correction.md:18. Re-check
with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x480ef0 0x481026 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00480ef0` | `unit_move_report` | fastcall with the unit in ECX, the reported x in EDX and two stack words — y, then a result flag — ending in `RET 0x8`. It compares the point against the unit's current path position and answers whatever the stop or recompute call it delegates to returns. `tools/emu/unit_move_report.py` runs it | not compared (UnitMode.cpp has no ported counterpart of this reading) |

The **d2d** column is as in [game-frontier.md](game-frontier.md).

## Reading

`XrefsTo 0x480ef0` lists one call site, `0x461621`, inside
`client_unit_command` (`0x461250`) — the command-7 arm of collision.md:1330.

The entry point keeps the unit in ESI and the reported x in EDI, saves the x
at `[ebp-8]` and zeroes a moved flag at `[ebp-4]`. The type word at
`unit+0x0` picks where the position comes from: type 2 and types 4/5 read the
path struct's `+0xc` / `+0x10` words directly (the path itself from `unit+0x2c`,
so a null path faults there), while the other types call `path_get_x`
(`0x6488c0`) then `path_get_y` (`0x648900`) on it, with 0 in place of either
when the path word is null. Each reported coordinate counts as moved once its
absolute delta past that axis passes 1 (`CMP ECX,edi; JLE`, the flag at
`[ebp-4]`).

A type-1 unit first hands `unit+0x4` and 2 to `FUN_0046c140`; a zero answer
sends it down the stop arm no matter what. The stop arm calls
`0x648750(path, 0)` — flag 0 pushed from this function for both arms that use
it — and returns its answer through `RET 0x8`. With the moved flag set and any
gate passed, a type-0 unit calls `0x463de0` (the local player lookup): when it
answers something other than the unit and the result stack word is nonzero,
`client_position_correction` (`0x4804e0`) takes the unit in ECX, x in EDX and
`y, 2, 0, 0` on the stack (a `RET 0x10` callee), and this function returns that
answer; a zero result word instead falls to the recompute with mode `0x17`. A
type-1 unit tags the record's fourth word 1 before recomputing. What remains
recomputes with mode 1. The recompute is
`FUN_00480c10(mode, unit, &record, 0)` (`RET 0x8`) over a frame record
`{x, y, an unwritten word, tag, 0x64, 0xf}` that the same three words `100` and
`15` finish each arm.

## The oracle

`tools/emu/unit_move_report.py` hooks the seven callees with scripted per-case
values (the gate answer included, since the real function only checks it is
zero), builds a unit block (with a dummy word at `+0x4` for the gate) and a
path block per case, and runs nine fixed cases plus 1000 random ones: the stop
arm for a still unit, the direct read of types 2/4/5 against a moved point, the
monster arm with a zero and a nonzero gate answer, the local player's own
recompute, both remote-player results (the send and the `0x17` recompute), a
delta-2 boundary case, and a null path with no getter calls. It compares the
call trace with arguments — registers included — the six record words handed to
the recompute, the returned EAX on each arm, the preserved EBX/ESI/EDI and the
ESP the `RET 0x8` leaves.

`--mutation-check` plants seven model defects and requires the machine run to
catch each one: a moved-flag boundary off by one, a gate answer ignored, the
local-player check ignored, a recompute mode forced to 1, the stop flag flipped,
the monster tag dropped and the record's x/y order swapped.

Run it with `cd tools/emu && .venv/bin/python unit_move_report.py --exe
/path/to/game.exe [--mutation-check]`.