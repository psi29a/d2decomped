# SOURCE: the calc operand emit — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `006c1a50`. skills.md
reads operand emit as the pair `FUN_006c19c0` / `FUN_006c1a50` (skills.md:225:
"small values emit op 4 (1-byte operand id), larger ones 5 (2-byte) or 6
(4-byte)") and routes the ternary `:` token through this one (skills.md:204).
This row adds the reading from the disassembly and the oracle run. Read from the
disassembly (143 bytes, 0x6c1a50..0x6c1ade), from its twin `FUN_006c19c0`
(0x6c19c0..0x6c1a50, the same body with ops 7, 8 and 9) and from the one caller
XrefsTo lists, `FUN_006c1ae0` at 0x6c1cb1, the skillcalc compiler. Run by
`tools/emu/calc_operand_emit.py` (`--mutation-check`), which seeds a buffer with
a known pattern, a cursor inside it and a context block, and reads the buffer,
the two context dwords and the registers back after the run. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x6c1a50 0x6c1ae0`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006c1a50` | `calc_operand_emit` | One stack word, the cursor (RET 4): EAX the cursor is replaced by it, ECX the buffer base, ESI the buffer size, EDX the value and EDI a context. The value's width comes from two unsigned tests, `(EDX + 0x80) <= 0xFF` then `(EDX + 0x8000) <= 0xFFFF`, so a value in 0..0x7F or 0xFFFFFF80..0xFFFFFFFF emits op 4 with the low byte, 0x80..0x7FFF or 0xFFFF8000..0xFFFFFF7F emits op 5 with the low word and the rest emits op 6 with the dword. The cursor's signed offset from ECX, plus 0, 3 or 5 for those three widths, is compared with ESI; a test that passes writes the op byte and the value at the cursor, steps the cursor by 2, 3 or 5, adds 1 to the dword at [EDI+0x144] and returns the new cursor. A test that fails writes a zero byte at ECX and returns 0, leaving the cursor and the counter alone. | not compared with d2d yet |

## The width tests and their wrap

The two tests add a constant and compare unsigned, so the high values wrap into
the low classes: 0xFFFFFFFF adds 0x80 to give 0x7F and takes the 1-byte form,
and 0xFFFF8000 adds 0x8000 to give 0 and takes the 2-byte form. The value bytes
written are the low byte, the low word or the whole dword, so those two cases
write 0xFF and 0x8000. The oracle pins both.

## The room test and the failed emit

ECX is the buffer the caller was handed and ESI its size: the caller loads EBX
with its second stack argument at 0x6c1afd, moves it into ECX at 0x6c1caf and
takes ESI from its third stack argument at 0x6c1ca5, which skills.md's call of
`FUN_006c1ae0(text, buf, 0x400, ...)` makes 0x400. The cursor argument is the
caller's EDI, the output pointer it walks with `MOV [EDI],AL` / `ADD EDI,1`, and
its EDI is replaced by a local block whose +0x144 the emit counts.

A failed test writes its zero byte at ECX, the buffer base, so a failed emit
leaves the buffer's first byte zeroed and the cursor where it was. The three
slack values differ: the 1-byte form asks for the offset alone, the 2-byte form
adds 3 and the 4-byte form adds 5, each read signed, so a cursor below the
base passes and a cursor well past the end does not.

## What the oracle pins

The oracle compares the whole buffer byte for byte, the counter at +0x144 and
the decoy dword at +0x140, the seven registers, ESP at the `RET 4` and the value
the call returns, over the cases printed by `tools/emu/calc_operand_emit.py --exe /path/to/game.exe --mutation-check`
(run 2026-12-15: `ok: 32 cases`, 15 fixed cases plus 17 random ones with their own
buffer, cursor, size, value and counter).

The `--mutation-check` run (2026-12-15) prints one `caught` line per planted model
defect, each caught by the fixed cases alone: the
wrap of the two width tests dropped and each of the two bounds moved by one, the
three op bytes replaced by a neighbour of another width, the value byte or word
taken from the high half and the dword written big-endian, the room offset taken
as the cursor address or flipped, the comparison read unsigned or as `<=`, the
three slack values dropped, widened or narrowed, the emit taken as happening
whatever the room test says, the failed emit's zero byte written at the cursor
or as 1, the failed emit returning the cursor and counting, the counter taken at
+0x140, left alone or reset to 1, the cursor left unadvanced or advanced one byte
short, the cursor read from the second stack word, ESP left four bytes off and
EBX, ECX, EDX, ESI, EDI and EBP taken as clobbered.