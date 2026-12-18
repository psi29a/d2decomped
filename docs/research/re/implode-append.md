# FUN_006b10d0 — `implode_append`

Traced 2026-12-18 with tools/emu/implode_append.py. 139 bytes
(`0x6b10d0..0x6b115a`). XrefsTo found nine call sites inside
`FUN_006b0a10` (`implode_main_loop`, storm-file.md:436 and
implode-main-loop.md), plus one recursive call of the function into itself.
Each site pushes a code word from `+0x3a2`, a bit width read at `+0x9c` (the
literal widths — storm-file.md records type-0 binary literals going out in 9
bits) and the work record, then clears them with `ADD ESP, 0xc`: the append is
cdecl over three stack words — the work record W, a bit count n and a word v —
and ends on a plain RET.

## Disassembly (0x6b10d0..0x6b115a)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 006b10d0..d3 | `PUSH EBX/ESI/EDI/EBP` | the four callee-saved registers; no frame pointer, no cookie |
| 006b10d4..db | `MOV EDI,[ESP+0x18]` / `CMP EDI,0x8` / `JBE 006b10f9` | after four pushes `[ESP+0x18]` is the second stack word (n); above 8 takes the recursive path |
| 006b10dd..f7 | three pushes of `(W, 8, v)` / `CALL 006b10d0` / `ADD ESP,0xc` / `SUB EDI,8` / `SHR EBX,8` | one recursive call appends the low byte of v; the body then continues with `v >> 8` and `n - 8` over the state the call left (the push carries the unshifted word) |
| 006b1101..17 | `MOV EAX,[ESI+8]` / `MOV CL,AL` / `SHL DL,CL` / `OR byte ptr [EBP+ESI+0x1fca],DL` | the +8 word is re-read after any recursion and loaded into EAX; `buf[count] \|= (v << ((offset & 0xff) & 0x1f)) & 0xff`, the buffer starting at W+0x1fca and indexed through the count word at +4 |
| 006b111a..37 | `MOV [ESI+8],ECX` / `CMP ECX,8` / two stores and an `INC [ESI+4]` when the summed offset wrapped to zero | the new offset (`offset + n`, stored at 0x6b1117 before being masked) is kept as `& 7`; a wrap to zero advances the count to the next byte |
| 006b111f..2c | `INC EDX` / `SUB CL,AL` / `SHR EBX,CL` / `MOV byte ptr [EDX+ESI+0x1fca],BL` | an offset past 8 spills instead: the count advances and `buf[count] = (v >> (((8 - offset) & 0xff) & 0x1f)) & 0xff` is stored by assignment over whatever byte was there |
| 006b1144..53 | `CMP dword ptr [ESI+4],0x800` / `CALL 0x6b1210` | when the updated count reaches 0x800 unsigned, the flush runs on W: it hands the buffer and a stack word holding 0x800 to the write callback at +0x9b8 (the user value from +0x9b0), subtracts 0x800 from the count, clears the 0x802 bytes, puts the byte read at W+0x27ca back at the buffer start when the new count is non-zero, and stores an uninitialised stack byte at `buf[new count]` while +8 is non-zero (the oracle plants 0xa5 for that store on both sides) |
| 006b1156..5a | four POPs / `RET` | EAX leaves as whatever stood in it: the +8 word re-read at 0x6b1101 when no later flush ran, the flush's return otherwise; the caller's EBX/ESI/EDI/EBP come back unchanged |

The recursive call can itself reach the flush: a count planted at or past
0x800 makes any append whose updated count stays there run it again. The
buffer holds 0x802 bytes up to W+0x27cc (implode-main-loop.md), so the spill
byte at index 0x800 and one past it are inside the record.

## Reading

`implode_append` is the bit sink of PKWARE implode: literals, length codes
and distance field the main loop emits goes through it, eight bits at a time
above that. Bits go in little-endian across byte boundaries; the count word +4
is the byte position and +8 the bits already placed inside it. EAX is not an
error code — the sites ignore it — but its value pins down which path ran last:
the post-recursion offset word, or a flush's answer when one ran at the end of
the call.

## Oracle

    cd tools/emu && .venv/bin/python implode_append.py --exe /path/to/game.exe --mutation-check

The flush is a hook that replays its disassembly and answers a planted random
value; the model replays the append instruction by instruction over its own
image of the record, recursion included. The comparison covers the whole
record region byte for byte, the four saved registers, EAX (entry offset word
on the no-flush paths, including the values 9 and 0x41 planted off the
invariant, and the post-recursion word when a recursive call ran) and ESP at
the plain RET. Fixed cases cover the offset wrapping to zero, the spill by assignment,
a 16-bit value across two bytes, flushes from inside a recursive call, the
zero-bit append, the plant store at an exactly-0x800 flush, the dropped high
bits above 16, off-the-invariant bit offsets, a planted count past 0x800 whose
remainder must be restored, and recursion from an offset above 7. Thirteen
planted defects — `recursion_word_not_shifted`, `spill_uses_or`,
`byte_full_no_advance`, `zero_bits_noop`, `flush_threshold_gt`,
`flush_leftover_not_restored`, `plant_store_skipped`, `shift_no_mod32`,
`spill_shift_mod8`, `bp_store_dropped`, `eax_not_entry_bp`,
`eax_keeps_body_value_on_flush` and `eax_stale_entry_bp` — diverge on a fixed
case, so each is caught at the default count and at `--count 1`.