# SOURCE: the slog_printf wrapper — game.exe 1.14d

One row of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256 `631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`):
`Disasm` over the function's own range and `DumpBytes 0x518ba0 0x518bc0 0x10` for
its bytes (`grep -nE '^00518b' build/gaps/functions.tsv` lists the row). The
wrapper is a thiscall that reads the dword at `this` and forwards it, with one
32-bit stack argument, to `FUN_00420190` (`slog_printf`, [names.tsv](names.tsv)),
and passes the callee's `EAX` on. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00518ba0` | `slog_printf_wrapper` | thiscall, `ret 4`, 22 bytes. `MOV EAX,[EBP + 0x8]` takes the stack argument and `MOV ECX,[ECX]` replaces `this` with the dword it points at; the two `PUSH`es hand `slog_printf` those two words, `[this]` first and the argument second, the last pushed first. The callee cleans nothing, the wrapper's `ADD ESP, 0x8` takes the two words back and the `RET 0x4` takes the incoming argument. Nothing between the `CALL` and the `RET` writes `EAX`, so the callee's answer passes through; `ECX` leaves holding `[this]`, `EBP` comes back through the `PUSH EBP` / `POP EBP` pair and `EBX`, `EDX`, `ESI` and `EDI` keep their values. `XrefsTo 0x518ba0` on 2026-12-09 lists no reference. | no counterpart: d2d logs through `d2d::log` |

## `FUN_00518ba0` (`slog_printf_wrapper`)

22 bytes, `558bec8b45088b095051e8e175f0ff83c4085dc20400` (`DumpBytes
0x518ba0 0x518bc0 0x10`; the `cc` bytes past the `RET` are padding):

```
00518ba0  PUSH EBP                        ; 55
00518ba1  MOV EBP,ESP                     ; 8b ec
00518ba3  MOV EAX,[EBP + 0x8]             ; 8b 45 08      arg, the stack argument
00518ba6  MOV ECX,[ECX]                   ; 8b 09         [this], the log word
00518ba8  PUSH EAX                        ; 50            arg
00518ba9  PUSH ECX                        ; 51            [this]
00518baa  CALL 0x00420190                 ; e8 e1 75 f0 ff
00518baf  ADD ESP,0x8                     ; 83 c4 08      the caller cleans the two words
00518bb2  POP EBP                         ; 5d
00518bb3  RET 0x4                         ; c2 04 00
```

The callee's frame holds the return word `0x518baf` at `[ESP]`, `[this]` at
`[ESP + 4]` and the argument at `[ESP + 8]`, 16 bytes below the entry `ESP`;
the saved `EBP` sits at `[ESP + 12]`. In `slog_printf` itself `[EBP + 0x8]` is
that first word and `[EBP + 0xc]` the argument: `0x420196` keeps the first in
`EDI` across the record lookup `FUN_0041fa80` of `0x42019f`, which runs with
`ECX` = `[this]`, and `0x4201b1` moves the second into `EDX` and pushes it as
the vsprintf format of `0x682da1` (`0x4201c1`) next to the record's text buffer
`[EAX + ESI + 0x1c]`. The registers after the return: the callee's answer in
`EAX`, `[this]` in `ECX`, the incoming values in `EBX`, `EDX`, `ESI`, `EDI` and
`EBP`.

The oracle is `tools/emu/slog_printf_wrapper.py`:

```
cd tools/emu
.venv/bin/python slog_printf_wrapper.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
.venv/bin/python slog_printf_wrapper.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The hook stands in for `slog_printf` with no stack words of its own, reads the
call site (the return word at `[ESP]`), the three frame words and the seven
registers, records them as one event and answers with the case's answer, which
the stub puts in `EAX` and the wrapper passes on; the hook writes no register of
its own. Each case points `this` at one of four heap buffers carrying a single
word the wrapper reads, so the dereference of `0x518ba6` runs on real memory and
the buffer's bytes show up as an observable. The observables of a case: the hook
event, the seven registers after the return, `ESP`, `EIP == emu.RET_MAGIC`, the
0x40 bytes below and at the entry `ESP` (the frame — the return word, `[this]`,
the argument and the saved `EBP` — and the caller's words above), the four
object buffers and a heap buffer the wrapper must not touch. The fixed cases walk
twelve (`[this]`, arg) pairs from the word edges, the float patterns 1.0 and
2.0 and mixed byte patterns; the mutants cover the hook event fields, the
registers, the frame words, the object buffers and the `ESP` the `RET 0x4`
leaves. No callee body runs. The `ok:` line prints the fixed-case count and the
mutation run prints one `caught` line per mutant, so both totals come from the
commands above.