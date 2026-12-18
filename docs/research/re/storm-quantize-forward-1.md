# FUN_0041e360 — `storm_quantize_forward_1`

Traced 2026-12-17 with tools/emu/storm_quantize_forward_1.py. 55 bytes, one caller
reached through a data reference.

## Disassembly (0x41e360..0x41e394)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 0041e360 | `PUSH EBP` / `MOV EBP,ESP` | frame |
| 0041e363 | `MOV EAX,[EBP+0x10]` | the out-pointer stack word, loaded before anything touches it |
| 0041e366 | `PUSH ESI` / `PUSH EDI` | saved registers |
| 0041e368 | `MOV ESI,EDX` | EDX = the capacity cell, kept for the read-back |
| 0041e36a | `MOV EDX,[EBP+0x14]` | the fourth stack word becomes the widths selector |
| 0041e36d | `MOV EDI,ECX` | ECX = the destination, kept for the quantizer |
| 0041e36f | `LEA ECX,[EBP+0x10]` / `CALL 0x0041da30` | storm_bits_widths: EDX selector, ECX byte out, EAX dword out |
| 0041e377 | `MOV EAX,[EBP+0x10]` | the slot word reloaded: its low byte is now the first width, its upper bytes still belong to the old pointer |
| 0041e37a | `MOV ECX,[EBP+0xc]` / `MOV EDX,[EBP+8]` | the bound item p3 and the source word |
| 0041e380 | `PUSH EAX` | the reloaded slot goes out as the shift byte |
| 0041e381 | `MOV EAX,[ESI]` | capacity = *cell, read after widths ran |
| 0041e383..387 | `PUSH 0x1` / `PUSH ECX` / `PUSH EDX` / `PUSH EAX` | count 1, p3, source, capacity — in that push order |
| 0041e388 | `MOV EAX,EDI` / `CALL 0x0041da60` | quantize_word_stream, five stack words plus EAX as the destination |
| 0041e38f | `POP EDI` / `MOV [ESI],EAX` | the answer lands back through the cell pointer |
| 0041e392 | `POP ESI` / `POP EBP` / `RET 0x10` | the four stack words come off with the return |

## Reading

ECX = destination, EDX = a capacity cell read and written back in place, and four
stack words: source word pointer, bound item p3, an out pointer, a method-bit
selector. The body hands the selector to storm_bits_widths (`FUN_0041da30`,
source-bits.md) with the out-pointer slot as its byte output and the pointer that
slot held as its dword output: one width byte lands in the low byte of the stack
word, a second width goes through the old pointer. The slot word is then reloaded —
low byte replaced, upper bytes untouched — and `FUN_0041da60` (quantize_word_stream,
quantize-word-stream.md) runs over one source word with that reloaded word as its
shift byte, the count fixed at 1, and the result stored back through the cell. The
sibling `FUN_0041e3c0` has the same shape with the count set to 2; both are the
first two entries of the `{mask, function}` table at `0x6cfe9c` documented in
source-scomp-compress-dispatch.md, which calls them as compressor entries with
`(0x40, FUN_0041e360)` first. The one caller reference is that table's data pointer.

## Oracle

    cd tools/emu && .venv/bin/python storm_quantize_forward_1.py --exe /path/to/game.exe --mutation-check

The oracle hooks both callees: the widths hook records the selector and both output
operands and performs its two writes itself; the quantize hook records the five stack
words plus EAX and returns a scripted value. Fixed cases cover a plain run, an aliased
out pointer (the capacity seen at the quantizer call is then the width dword, because
widths wrote through that same cell before the read), selector 0's default pair, a
large unsigned selector, and a slot whose stale low byte already equals the width.
Eight planted defects — the stale shift word, the wrong widths pair for selector 3,
the p3 word fed to widths instead of the selector, the cell pointer passed undereferenced,
a count of 2, an unstored result, a capacity read taken before widths ran, and a
dropped dword output — each diverges on at least one fixed case. ESP must return to
where the call began, EAX leaves carrying the result, the destination buffer stays as
it was and the saved ESI/EDI come back. 60 cases pass with the mutants caught at both
the default count and `--count 1`.