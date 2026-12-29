# SOURCE: the critter stand — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `0046cb40`, the call
critters.md:43 names as the critter's stand step. Read from the disassembly
(139 bytes, plain `RET`); run by `tools/emu/critter_stand.py`
(`--mutation-check`), which hooks the two path readers and the unit-command
handler and watches the point the stand hands over. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x46cb40 0x46cbca`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0046cb40` | `critter_stand` | naked ESI the unit, no stack arguments, plain `RET`. Zeroes a seven-dword local block at `[EBP-0x1c]..[EBP-0x4]`, then takes the unit's x and y — types 2, 4 and 5 read the static path's `+0xc` / `+0x10` dwords with no null check, any other type asks `path_get_x` / `path_get_y` for `[ESI+0x2c]` or takes 0 when that record is null — and hands the pair to `FUN_004aff60` as command 7 (NU, "stop at x, y", net-packets.md:81) with EDX the unit and one stack word pointing at the local block. The type test runs twice, once per coordinate | not compared with d2d yet |

## The position (read from the body)

The prologue clears seven dwords, so the point sits in a block whose remaining
five dwords stay 0 for the whole call. Both coordinates come out of the same
three-instruction test on `[ESI]`: `CMP EAX,2 / JZ` to the static read,
`CMP EAX,3 / JLE` to the dynamic one, `CMP EAX,5 / JLE` back to the static one.
Types 2, 4 and 5 therefore read the static path, and the remaining types ask the
path record. That split is the one collision.md:3528 and the `unit_pos` row
(00620870) describe for units generally; here it is written out inline twice.

The static read has no null check, so a unit of type 2, 4 or 5 with `[ESI+0x2c]`
at 0 loads through address 0xc and 0x10. The dynamic read tests the record and
answers 0 for both coordinates when it is null.

## The handover (read from the body)

`LEA EDX,[EBP-0x1c]` at 0x46cbb4, `PUSH EDX`, `MOV EDX,ESI`, `MOV ECX,7` and the
call at 0x46cbc2. The store of the y coordinate at `[EBP-0x18]` (0x46cbbf) sits
between those moves and the call, after the `LEA`, which is why the point is
filled in by the time the handler runs. equipment-check.md:40 records the same
`FUN_004aff60(ECX 7, EDX unit, one stack word)` shape from the item side, and
collision.md:1877 describes that function as the client's monster unit-command
handler.

## The callers

`XrefsTo 0x46cb40` lists nine call sites in five critter think functions:
`FUN_0046d780` at 0x46d7d8 and 0x46d7f6, `FUN_0046d660` at 0x46d6b1 and
0x46d6f9, `FUN_0046d070` at 0x46d0ec, `FUN_0046d110` at 0x46d1c2, 0x46d20a and
0x46d259, and `FUN_0046d280` at 0x46d2f0. Each site keeps the unit in ESI and
reaches the call through `MOV ECX,ESI; CALL 0x4ae110; TEST EAX,EAX; JZ`, which
is the countdown gate critters.md:39 describes; the site that stores a mode word
into the countdown's answer belongs to the ambient-sound helpers named in
names.tsv (`unit_sound_at`, `unit_sound_request`).

## What the oracle pins

Eight planted model defects, each caught by a fixed case: the static test
inverted into a range test, types 2/4/5 pushed onto the dynamic path, the static
x read from `+0x10` instead of `+0xc`, the static y read from `+0xc` instead of
`+0x10`, a null dynamic path answering 1 instead of 0, the handler handed a
command other than 7, the handler handed 0 instead of the unit, and the point
block pointer shifted one dword. The fixed cases also cover the static types 2,
4 and 5 with a path record, the dynamic types 0, 1 and 3 with one, and the null
path record on a dynamic type and on a static one.

Not covered: the `path_get_x` / `path_get_y` bodies and `FUN_004aff60` itself
(the oracle answers them from a script and records what it was handed).