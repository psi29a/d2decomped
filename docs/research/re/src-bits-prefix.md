# SOURCE: prefix-coded reads over the bit reader — game.exe 1.14d

A row of `build/gaps/functions.tsv` that was `untouched` on 2026-12-05. Its
address sits in the automap/UI band, but its disassembly places it with the bit
reader: it pushes two words per read and calls `0x411020`, a thunk
(`PUSH EBP; MOV EBP,ESP; POP EBP; JMP 0x410f60`) to `bits_read` `FUN_00410f60`
(unnamed-frontier.md), which ends on `RET 0x8` and so pops the reader and the bit
count itself. The width of the field is coded by the reads that came before, so
the function returns the answer of the read it ends on. Read from the local
disassembly (0x45c300..0x45c339, 57 bytes, 2026-12-05); the row is run by
`tools/emu/bits_prefix_read.py` (its `gaps-runs` line) against a model, with
`--mutation-check`. Re-check with `tools/ghidra/fn.py <address>`. The **d2d**
column is as in [game-frontier.md](game-frontier.md); d2d has no such bit streams.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045c300` | `bits_prefix_read_8_16_32` | `ECX` a reader, no stack argument, a plain `RET` (the `PUSH ESI` / `POP ESI` pair is the frame): through `0x411020` read 1 bit; when it answers 0, read 8 bits; else read 1 bit again and, when that answers 0, read 0x10 bits, else read 0x20 bits. EAX is the answer of the last read. A call takes the reader at `[esp]` and the count at `[esp + 4]`, and the callee pops both. XrefsTo: 0 (2026-12-05). | no counterpart |

The oracle hooks `0x411020` with the two words the caller pushed (`nstack` 2, the
`ret 8` of `bits_read`), records the return address each call comes from together
with the two words it is entered with, and answers one word per call taken from
the case, so the model has to pick the answer of the right call. It compares that
call log (site, reader, count), the returned EAX, the 0x40 bytes below the entry
ESP (the saved `ESI` at -4, the last call's reader and count at -12 and -8 and
its return address at -16, a sentinel elsewhere), the 0x40 bytes above the entry
ESP, the 64-byte arena holding the reader, and the ESP the plain `RET` leaves. The
fixed cases answer 0 and 1 to the first read and to the probe read, with
`0x7fffffff`, `0x80000000` and `0xffffffff` as the non-zero ends of the dword, and
pass the reader as 0, as the arena or as one of those ends. `--mutation-check`
plants one defect at a time in the model — an inverted or signed test, the
sibling's bit count, the sibling's call sites, the wrong call's answer, a dropped
call, a dropped stack word, a wrong ESP, a returned 0 — and prints one `caught`
line per defect it plants.