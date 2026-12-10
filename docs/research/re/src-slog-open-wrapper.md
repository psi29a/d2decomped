# SOURCE: the slog_open wrapper — game.exe 1.14d

One row of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256 `631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`):
`Disasm` over the function's own range and `DumpBytes 0x518b60 0x518b80 0x10` for
its bytes (`grep -nE '^00518b' build/gaps/functions.tsv` lists the row). The
wrapper is a thiscall that forwards `this` and one 32-bit stack word, with a zero
word between them, to `FUN_0041fd40` (`slog_open`, [names.tsv](names.tsv)), and
answers with `this`. The **d2d** column is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00518b60` | `slog_open_wrapper` | thiscall, `ret 4`, 25 bytes. `MOV EAX,[EBP + 0x8]` takes the stack argument, `MOV ESI,ECX` keeps `this`, and the three `PUSH`es place the callee's three stack words: the argument, then 0, then `this`, the last pushed first. The callee's own `EAX` answer is dropped by `MOV EAX,ESI`, so the wrapper answers with `this`; `ECX` keeps `this`, the `PUSH ESI` / `POP ESI` and the `PUSH EBP` / `POP EBP` pair keep the incoming `ESI` and `EBP`, and `RET 0x4` cleans the one stack argument. `XrefsTo 0x518b60` on 2026-12-09 lists no reference, so the consumers of the three words stay unknown from the image. | no counterpart: d2d logs through `d2d::log` |

## `FUN_00518b60` (`slog_open_wrapper`)

25 bytes, `558bec8b4508568bf1566a0050e8ce71f0ff8bc65e5dc20400` (`DumpBytes
0x518b60 0x518b80 0x10`; the `cc` bytes past the `RET` are padding):

```
00518b60  PUSH EBP                        ; 55
00518b61  MOV EBP,ESP                     ; 8b ec
00518b63  MOV EAX,[EBP + 0x8]             ; 8b 45 08      arg, the stack argument
00518b66  PUSH ESI                        ; 56            the incoming ESI, saved
00518b67  MOV ESI,ECX                     ; 8b f1         ESI = this
00518b69  PUSH ESI                        ; 56            this
00518b6a  PUSH 0x0                        ; 6a 00         the second word
00518b6c  PUSH EAX                        ; 50            arg
00518b6d  CALL 0x0041fd40                 ; e8 ce 71 f0 ff
00518b72  MOV EAX,ESI                     ; 8b c6         the answer is this
00518b74  POP ESI                         ; 5e
00518b75  POP EBP                         ; 5d
00518b76  RET 0x4                         ; c2 04 00
```

The callee's frame holds the return word `0x518b72` at `[ESP]`, the argument at
`[ESP + 4]`, the zero word at `[ESP + 8]`, `this` at `[ESP + 12]`, the saved
`ESI` at `[ESP + 16]` and the saved `EBP` at `[ESP + 20]`, 24 bytes below the
entry `ESP`. The epilogue reaches the two saved registers only when the callee
cleans those three words, which the `RET 0x4` of the wrapper accounts for: the
stack comes back at the entry `ESP` plus 8, the return word plus the argument.
The registers after the return: `this` in `EAX` and in `ECX`, the incoming values
in `EBX`, `EDX`, `ESI`, `EDI` and `EBP`.

The oracle is `tools/emu/slog_open_wrapper.py`:

```
cd tools/emu
.venv/bin/python slog_open_wrapper.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
.venv/bin/python slog_open_wrapper.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The hook stands in for `slog_open` with three stack words, reads the call site
(the return word at `[ESP]`), the three argument words, the two saved words and
the seven registers, records them as one event and answers with the case's
answer, which the stub puts in `EAX` and the wrapper then drops; the hook writes
no register of its own. The observables of a case: the hook event, the seven
registers after the return, `ESP`, `EIP == emu.RET_MAGIC`, the 0x40 bytes below
and at the entry `ESP` (the frame — the return word, the argument, the zero
word, `this`, the saved `ESI` and the saved `EBP` — and the caller's words above)
and a heap buffer the wrapper must not touch. The fixed cases walk twelve
(arg, this) pairs from the word edges, the float patterns 1.0 and 2.0 and mixed
byte patterns, with `this` from 0 up to a heap address; the mutants cover the
hook event fields, the registers, the frame words and the `ESP` the `RET 0x4`
leaves. No callee body runs. The `ok:` line prints the fixed-case count and the
mutation run prints one `caught` line per mutant, so both totals come from the
commands above.