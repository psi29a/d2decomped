# Small frontier functions at 0x44bdf0..0x44c4a0

Four untouched rows of `build/gaps/functions.tsv` between `FUN_0044bd20` and
`FUN_0044c520`: no module column, and XrefsTo (2026-12-08) lists no call site for
any of them. Each row says what the disassembly of that function's own range shows
(`Disasm start end`, plus `DumpBytes` for the instruction bytes) and, where an
oracle runs it, the command. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044be30` | `word_high_byte_set` | Fastcall record in `ECX`, the byte in `DL` (the low byte of `EDX`), no stack argument and a plain `RET`: `ESI` takes `ECX`, the word at `+0` is read with `MOV AX`, `ECX` is cleared and `CH` takes `DL` (`CX = DL << 8`), the word is masked `0xe0ff` and `OR`ed with `CX`, and the result goes back with a word store (`66 89 06`). Bits 8..15 of the stored word therefore come from `DL` and its low byte keeps its value; the mask reaches only bits the `OR` fills again. `POP ESI` gives `ESI` back its entry value, `EDX` is not written, the two 16-bit operations leave the upper half of `EAX` as it came in, and `ECX` ends as `DL << 8`. XrefsTo: no call site (2026-12-08). Run: `cd tools/emu && .venv/bin/python word_high_byte_set.py --exe /path/to/game.exe --mutation-check` | not compared |