# Small frontier functions at 0x452510

A row of `build/gaps/functions.tsv` in the `0x45xxxx` range with no module
column that this page reads: XrefsTo (2026-12-08) lists no call site for it. Each row says what the
disassembly of that function's own range shows (`Disasm start end`, plus
`DumpBytes` for the instruction bytes) and, where an oracle runs it, the
command. The **d2d** column is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00452510` | `hover_text_set_thunk` | Nine bytes, `55 8bec 5d e9 d7fd0a00`: `PUSH EBP` / `MOV EBP,ESP` / `POP EBP` cancel, so the `JMP 0x5022f0` (`FUN_005022f0`, the 33-byte hover-text setter that cursor-units.md:874-877 reads as the name and the x / y pushed on `FUN_00502280` with the width stored at `0x8426d8`) is reached with `ESP` where this function took it, the caller's return address at `[ESP]`, its words above and `EBP` holding the value the caller had; the one word the frame writes is the saved `EBP` left at `[entry ESP-4]`. That callee takes four stack words and ends on `ret 0x10`, so the words are cleaned by the callee, and the answer of that call is what this function gives back in `EAX`, the tail jump leaving it nothing of its own. XrefsTo: no call site (2026-12-08). Run: `cd tools/emu && .venv/bin/python hover_text_set_thunk.py --exe /path/to/game.exe --mutation-check` | not compared |