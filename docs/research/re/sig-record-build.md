# FUN_0041d3b0 — `sig_record_build`

The function sits in the SSignature area of Storm: its second allocation is
tagged with `.\SOURCE\SSignature.cpp` at 0x6cf388 and line 0x57. XrefsTo on
2026-12-17 finds two callers: `strong_sig_context_build` (named, names.tsv row
for `FUN_0041d7d0`) calls it at 0x41d7e3 with the address of one of its own stack
slots as the out pointer, and an unnamed `FUN_00415bb0` calls it at 0x415c1a.
The allocator is `storm_mem_alloc`, `FUN_00413020`; chat-ignorelist.md:28
documents its `(size, file, line, flags)` stdcall shape and gateway-ini.md:172
shows the same call elsewhere. The initializer it finishes with is `sha1_init`,
`FUN_00425d90` (names.tsv).

## The disassembly (0x41d3b0..0x41d40e)

| Address   | Instruction                          | Reading                                                |
|-----------|--------------------------------------|--------------------------------------------------------|
| 0x41d3b5  | pushes `0`, `-1`, `0x6cc82c`, `0x78` | the first `storm_mem_alloc(0x78, "new", -1, 0)` — 0x6cc82c reads `new` |
| 0x41d3c4  | `CALL 0x00413020`                    | the record block; its result goes to `[ECX]`, the out slot (RET 0x4 cleans one stack word, stored at +4) |
| 0x41d3ce  | stores                               | +0 the data pointer (EDX), +4 the stack word, +8 zero, then `ADD EDI,4` into +0xc — a tail link at data+4 |
| 0x41d3ed  | pushes `0x57`, `0x6cf388`, `data+4` — `CALL 0x00413020` | a second allocation with three words only (the allocator exits `RET 0x10`; the oracle measures the frame still balancing), result into +0x10 |
| 0x41d3ff  | `ADD ECX,0x18` / `CALL 0x00425d90`   | sha1_init on the embedded region at block+0x18          |
| 0x41d409  | `POP`s / `RET 0x4`                   | the return value is whatever sha1_init leaves in EAX    |

## The oracle

`tools/emu/sig_record_build.py` hooks `storm_mem_alloc` (four stack words; it
hands out fresh blocks and records their addresses) and `sha1_init` (none),
scripts an out slot pre-filled with junk, two data buffers and varied stack
words, and compares the allocation log with a Python model plus the filled
field of the block, the out slot and the returned EAX — the sha1 stub's fixed
answer. Random padding brings the total to the requested `--count` (at least the
fixed set's size).
Six planted defects — a missing second allocation, an unstored out slot, the
stack word at the wrong offset, a tail link without the +4, sha1 initialised on
the block start and a wrong first-allocation size — each diverge on a fixed case
and are caught at the default count and at `--count 1` (run 2026-12-17: `cd tools/emu && .venv/bin/python sig_record_build.py --exe /path/to/game.exe --mutation-check`). Checks game.exe only;
d2d has no counterpart yet.