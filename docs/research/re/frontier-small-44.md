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
| `FUN_0044c470` | `gated_record_setup` | One stack argument, a record pointer, cleaned here by `ret 4`, behind the gate `DAT_007a061c`: while that dword is not 0 the function calls `0x469270` (no argument pushed, its hook pops none; a null callback returns on that function's plain `RET`, a callback `IsBadCodePtr` calls bad asserts on line 0x345 and exits, a good one is tail-jumped to), stores 1 at `[record+0x18]` and 0 at `[record+0x1c]`, pushes the record and calls the 9-byte thunk `0x420290` (`PUSH EBP` / `MOV EBP,ESP` / `POP EBP` / `JMP 0x426e80`) to `break_cmd_add`, which builds its own frame, reads the record at `[EBP+8]` and cleans it with `ret 4`; `EAX` then holds that call's answer, the last write to `EAX`. A zero gate takes the `JZ` to `POP EBP` / `RET 4`, so both calls and both stores are skipped and `EAX` keeps what the caller had. XrefsTo: no call site (2026-12-08). Run: `cd tools/emu && .venv/bin/python gated_record_setup.py --exe /path/to/game.exe --mutation-check` | not compared |
