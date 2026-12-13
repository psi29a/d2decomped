# FUN_004e4670 — `label_row_build`

A label row assembler with no call site in the image: `XrefsTo 0x4e4670` found none
and TODO says zero callers, so nothing pins a d2d counterpart yet and the name below
describes what the body does. It is stdcall-shaped (RET 0xc) and reads only one of
its frame arguments: ECX is an object handed to a formatter, EDX is the output
buffer it appends into, and a stack selector word gates a skill-class suffix.

## The disassembly (0x4e4670..0x4e48aa)

| Address    | Instruction                                   | Role                                                |
|------------|-----------------------------------------------|-----------------------------------------------------|
| 0x4e4685   | two `STOSD.REP` runs over 0x100 bytes each     | zero the frames at -0x244 (A) and -0x144 (B)        |
| 0x4e46a2…  | four `CALL FUN_00524a30` with ids             | texts of 0xf9e, 0xfa2, 0xfa3, 0xf9b kept in slots   |
|            |                                               | -0x8, -0x34, -0x38 and -0x2c                        |
| 0x4e46e2   | `CALL FUN_006261d0(obj, sel, unitbuf, 0x80)`  | the formatter; answers a unit count                 |
| 0x4e46f0   | `JLE`                                         | a count of zero or less leaves via the epilogue     |
| 0x4e4700   | loop head                                     | one round per unit at -0x644 (u16 word + dword)     |
| 0x4e4711   | `MOV word ...,SI` into A[0] and B[0]          | both frames stamped with the round index            |
| 0x4e4722   | `CALL FUN_004e6ce0(word)`                     | row class table read; answers a u16 id              |
| 0x4e4729   | `CALL FUN_00524a30(id)`                       | that id's text, stored at -0x24                     |
| 0x4e473d…  | ten `MOV word ...,SI`                         | the fmt buffer at -0x20 stamped with the index      |
| 0x4e4765   | `CALL FUN_00413a40` (vsnprintf_cut)           | output at -0x44, size 0xa, magic 0x6d6454, the     |
|            |                                               | unit's dword; its ECX is dead — the callee          |
|            |                                               | overwrites it at 0x413a43                           |
| 0x4e4772   | `CALL FUN_00526320` (utf8_to_units)           | fmt buffer and -0x44 output, nine units             |
| 0x4e477a   | `CMP EDI,ESI / JLE`                           | the unit dword's sign picks the copy arm            |
| 0x4e4784   | positive arm: `wide_copy(A, -0x34 text)`      | then the fmt buffer appends into A                  |
| 0x4e479c   | negative arm: `wide_copy(A, fmt buffer)`      |                                                     |
| 0x4e47aa   | `wide_copy(B, A)`                             | B starts from A                                     |
| 0x4e47b5…  | four `CALL FUN_00526700` appends into B       | -0x2c text, -0x38 text, -0x2c again, -0x24 text     |
| 0x4e47ee   | `CMP [sel],0x6b / JNZ`                        | the selector opens the class section                |
| 0x4e4810   | `CALL FUN_00645080` (skill_charclass)         | the unit word as skill id, answer widened at -0xc   |
| 0x4e481c…  | four gates                                    | truthy answer, 0 <= v < 7, v < [+0xbc8], row        |
|            |                                               | [+[+0xbc4]] + v*0xc4 nonzero                        |
| 0x4e4841   | `MOV CX,[row+0x5a]` + lookup + append into B  | the class row's text                                |
| 0x4e4857   | tail on each iteration                        | -0x8 text appended into B, then the whole frame     |
|            |                                               | into EDX                                            |
| 0x4e4888   | duplicate tail ending in RET                  | a gate miss lands here: the remaining units drop    |

The frame arithmetic is plain: `[EBP+0xfffffebc]` is -0x144 and `[EBP+0xfffffdbc]`
is -0x244, while `[EBP+0xfffff9bc]` — the formatter's unit area and the loop's read
source — is -0x644, the bottom of the 0x644-byte frame.

## The oracle

`tools/emu/label_row_build.py` runs each case on game.exe with recording stand-ins
for the string getter, the formatter, vsnprintf_cut, utf8_to_units and both text
copiers (the pattern indexed-message-copy.md uses: they copy nothing, so the planted
output buffer must survive), and lets FUN_004e6ce0 run natively on fake record tables
planted behind a mapped [0x744304]. The tables sit below 0x10000 because T375 leaves
pointer residuals in ECX/EAX that reach the hooked lookups; a high address would leak
its upper half into the recorded ids. Mutants `lookup_ids_swapped`,
`loop_bound_off_by_one`, `append_pair_swapped`, `gate_107_always`,
`class_limit_dropped`, `row_null_check_dropped`, `units_offset_by_two` and
`final_append_swapped` are each caught at the default count and at `--count 1`: for
case 0 only a shape per mutant drives the case into that mutant's branch (early
return, one unit, the entire 0x6b section, class boundary, zero row base), while the
remaining cases stay random. The early-return arm appends nothing and a mid-loop gate
miss ends the function through the duplicate tail; both shapes appear in the fixed
coverage list before the random draws.