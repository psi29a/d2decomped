# SOURCE SCOMP.CPP compressor dispatcher

Trace date: 2026-12-13. `FUN_0041e570`, the `SOURCE/SCOMP.CPP` compressor
dispatcher, read from the local Ghidra disassembly
(`tools/ghidra/scripts/Disasm`, 0x41e570..0x41e716, 423 bytes) and checked
against game.exe 1.14d, SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`. The
persistent oracle is `tools/emu/scomp_compress_dispatch.py`:

```sh
cd tools/emu && .venv/bin/python scomp_compress_dispatch.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041e570` | `scomp_compress_dispatch` | (destination, size in/out, source, count, methods in/out, a5 by address, a6; `RET 0x1c`): the SCOMP.CPP compressor dispatcher. A null destination, or `*size < count` unsigned, pushes 0x57 and calls `FUN_0041c340`, then returns 0. Five method bits are counted and cleared in the order 0x40, the sign bit, 0x1, 0x2, 0x8; the count lands in the reused count stack slot, and a bit outside 0xcb returns 0 with the error word untouched. Two methods or more, or one whose `[dst, dst+count)` range overlaps `[src, src+count)`, take SCOMP's shared work buffer (`FUN_0041e440`, EAX = count, EBX = `&[EBP-0xc]`). The `{mask, function}` table at `0x6cfe9c`..`0x6cfec4` then runs in table order while its bit is still set, each entry called as `fn(staged_buffer, EDX = &[EBP-0x8]` preloaded with count-1, `src, count, &a5, a6;` `RET 0x10)`. A produced size of count-2 or less keeps the staged buffer as the output and shortens count; the entry's mask bit comes out of the method word otherwise. The payload copies to `dst + 1` with the low byte of the method word at `dst[0]` and count grown by one, while a zeroed method word copies to `dst` with no header byte. The work buffer goes back through `FUN_0041e510`, `*size` is set and 1 is returned | no counterpart: d2d stores MPQ sectors with StormLib's own compressors |

## The seven stack words

`PUSH EBP; MOV EBP,ESP; MOV ECX,[EBP+0xc]; SUB ESP,0xc; PUSH EBX;`
`MOV EBX,[EBP+0x10]; PUSH ESI; MOV ESI,[EBP+0x8];` builds the frame. The frame
slots the function writes are `[EBP-0xc]` (the work-buffer flag), `[EBP-0x8]`
(the produced-size cell handed to each compressor) and `[EBP-0x4]` (the work
pointer); `[EBP-0x10]`, `[EBP-0x14]` and `[EBP-0x18]` hold the saved EBX, ESI
and EDI. The oracle prefills the six slots with 0xa5 so a slot the model
believes is written shows up when the exe leaves the pattern in place.

## The method table

Five 8-byte `{mask, function}` pairs at `0x6cfe9c`, walked to the bound
`0x6cfec4`: `(0x40, FUN_0041e360)`, `(0x80, FUN_0041e3c0)`, `(0x01,
FUN_0041f980)`, `(0x02, FUN_0041e1f0)`, `(0x08, FUN_0041df40)`. The counter
clears bits in the order 0x40, the sign bit, 0x1, 0x2, 0x8 while the table walks
in its own order, and the table order is the order the entries run in. `FUN_0041e360`
and `FUN_0041e3c0` are the two callers of `quantize_word_stream` (`FUN_0041da60`)
recorded in `names.tsv`; `FUN_0041e360` carries the row `storm_quantize_forward_1`
with its oracle and reading in storm-quantize-forward-1.md. The three further
entries carry no row on main.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041e3c0` | `scomp_method_0x80` | The `{0x80, FUN_0041e3c0}` entry, read from the local Ghidra disassembly (0x41e3c0..0x41e3f7, 56 bytes) on 2026-12-19 and pinned by `tools/emu/scomp_method_0x80.py`: loads the size cell's address into EAX, keeps EDX as the size cell and ECX as the source pointer, calls `storm_bits_widths` (`FUN_0041da30`) with the a5 word in EDX, `&[EBP+0x10]` in ECX and that address in EAX, then calls `quantize_word_stream` with the slot's word, the staged capacity, the source pointer, the constant shift byte 0x2 and the size cell's word; `RET 0x10`, and the quantizer's return lands in the size cell. The sibling entry `FUN_0041e360` is the same shape with the shift byte 0x1 | no counterpart: d2d stores MPQ sectors with StormLib's own compressors |

The oracle hooks both callees, so the five words the entry stages are observed
rather than run, and `--mutation-check` plants one defect at a time in the model.

## Staging, and the zero work pointer

Each entry stages a buffer before the call: the work buffer when the counter is
even, `dst + 1` when it is odd, and `dst + 1` when the staged range collides
with the output range while the work buffer does not clear it. With one method
bit and no overlap the work buffer is skipped, `[EBP-0x4]` stays 0, and
the staging test `(scratch + count) <= stage` can hand that 0 to the compressor.
The tail copy then reads through the real `memmove` (`FUN_0041d2a0`, `RET 0xc`,
forwarding to the CRT copy at `0x6829c0`) and game.exe faults at address 0. The
oracle keeps that layout clear of a collision, or overlaps the ranges on purpose
so the work buffer is taken, which is the layout a caller reaches in practice.

## Callers

`XrefsTo 0x41e570` on 2026-12-13 reports no call, jump or pointer reference:
the function is an orphan, listed in `stubs.md` beside the other SCOMP.CPP
entries. `storm-file.md` carries the same function in its "Fifteen more" table.
