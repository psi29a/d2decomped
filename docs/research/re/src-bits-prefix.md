# SOURCE: prefix-coded reads over the bit reader — game.exe 1.14d

Two rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-05. Their
addresses sit in the automap/UI band, but their disassembly places them with the
bit reader: each pushes two words per read and calls `0x411020`, a thunk
(`PUSH EBP; MOV EBP,ESP; POP EBP; JMP 0x410f60`) to `bits_read` `FUN_00410f60`
(unnamed-frontier.md), which ends on `RET 0x8` and so pops the reader and the bit
count itself. The width of the field is coded by the reads that came before, so
each function returns the answer of the read it ends on. Read from the local
disassembly (0x45c300..0x45c339 and 0x45c340..0x45c363, 2026-12-05); the two rows
are run by `tools/emu/bits_prefix_read.py` (its `gaps-runs` line) against a model,
with `--mutation-check`. Re-check with `tools/ghidra/fn.py <address>`. The **d2d**
column is as in [game-frontier.md](game-frontier.md); d2d has no such bit streams.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045c300` | `bits_prefix_read_8_16_32` | `ECX` a reader, no stack argument, a plain `RET` (the `PUSH ESI` / `POP ESI` pair is the frame): through `0x411020` read 1 bit; when it answers 0, read 8 bits; else read 1 bit again and, when that answers 0, read 0x10 bits, else read 0x20 bits. EAX is the answer of the last read. Before the `CALL` the reader is at `[esp]` and the count at `[esp + 4]`; at the callee's entry the return address is at `[esp]`, the reader at `[esp + 4]` and the count at `[esp + 8]`, the offsets `emu.arg` reads, and the `RET 0x8` pops the return address and both arguments. XrefsTo: 0 (2026-12-05). | no counterpart |
| `FUN_0045c340` | `bits_prefix_read_8_16` | `ECX` a reader, no stack argument, a plain `RET`: through `0x411020` read 1 bit; when it answers 0, read 8 bits, else read 0x10 bits. EAX is the answer of the last read. The same ladder as `FUN_0045c300` with the probe read and the 0x20 arm left out (35 bytes and 17 instructions against 57 and 27, the two disassemblies read 2026-12-05). XrefsTo: 0 (2026-12-05). | no counterpart |

`FUN_0045c340` is the same ladder one arm shorter, so the two share
`tools/emu/bits_prefix_read.py`, one row each in the table above. The oracle hooks
`0x411020` with the two words the caller pushed (`nstack` 2, the `ret 8` of
`bits_read`), records the return address each call comes from together with the
two words it is entered with, and answers one word per call taken from the case,
so the model has to pick the answer of the right call. It compares that call log
(site, reader, count), the returned EAX, the 0x40 bytes below the entry ESP (the
saved `ESI` at -4, the last call's reader and count at -12 and -8 and its return
address at -16, a sentinel elsewhere), the 0x40 bytes above the entry ESP, the
64-byte arena holding the reader, and the ESP the plain `RET` leaves. The fixed
cases answer 0 and 1 to the first read and to the probe read, with `0x7fffffff`,
`0x80000000` and `0xffffffff` as the non-zero ends of the dword, and pass the
reader as 0, as the arena or as one of those ends; the random cases answer 0 half
of the time, so both arms of both functions are reached. `--mutation-check` plants
one defect at a time in the model — an inverted or signed test, the sibling's bit
count, the sibling's call sites, the wrong call's answer, a dropped call, a
dropped stack word, a wrong ESP, a returned 0 — and prints one `caught` line per
defect it plants.