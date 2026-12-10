# SOURCE: the slog close-and-free wrapper — game.exe 1.14d

One row of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256 `631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`):
`Disasm` over the function's own range and `DumpBytes 0x518bd0 0x518c00 0x10` for
its bytes (`grep -nE '^00518b' build/gaps/functions.tsv` lists the row). The
wrapper is a thiscall that closes the log whose id is the dword at `this`, frees
`this` when one 32-bit stack argument carries bit 0, and answers with `this`.
The **d2d** column is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00518bd0` | `slog_close_free` | thiscall, `ret 4`, 42 bytes. `MOV ESI,ECX` keeps `this`, `MOV EAX,[ESI]` reads the id word and the `PUSH EAX` hands it to `FUN_0041fd00`, the close [win32.tsv](win32.tsv):65 lists with CloseHandle and [source-frontier.md](source-frontier.md):51 describes; that callee cleans the word with its own `RET 0x4`. `TEST byte ptr [EBP + 0x8],0x1` then reads the argument's bit 0: with it set the wrapper pushes 0, -1, the string `delete` (`0x6cc824`) and `this` and calls `FUN_00412650` (`SMemFree(ptr, file, line, flags)`, [chat-ignorelist.md](chat-ignorelist.md):172), which cleans the four words with the `RET 0x10` of `0x4126a0`. Both callees' answers are dropped, `MOV EAX,ESI` answers with `this`, `ECX` keeps `this`, the two `POP`s bring back the incoming `ESI` and `EBP`. `XrefsTo 0x518bd0` on 2026-12-09 lists no reference. | no counterpart: d2d logs through `d2d::log` |

## `FUN_00518bd0` (`slog_close_free`)

42 bytes, `558bec568bf18b0650e82271f0fff6450801740f6a006aff6824c86c0056e85d9aefff8bc65e5dc20400`
(`DumpBytes 0x518bd0 0x518c00 0x10`; the `cc` bytes past the `RET` are padding):

```
00518bd0  PUSH EBP                        ; 55
00518bd1  MOV EBP,ESP                     ; 8b ec
00518bd3  PUSH ESI                        ; 56            the incoming ESI, saved
00518bd4  MOV ESI,ECX                     ; 8b f1         ESI = this
00518bd6  MOV EAX,[ESI]                   ; 8b 06         the log id word
00518bd8  PUSH EAX                        ; 50
00518bd9  CALL 0x0041fd00                 ; e8 22 71 f0 ff  the log close
00518bde  TEST byte ptr [EBP + 0x8],0x1   ; f6 45 08 01    the argument's bit 0
00518be2  JZ 0x00518bf3                   ; 74 0f
00518be4  PUSH 0x0                        ; 6a 00         flags
00518be6  PUSH -0x1                       ; 6a ff          line
00518be8  PUSH 0x6cc824                   ; 68 24 c8 6c 00 the tag, the string "delete"
00518bed  PUSH ESI                        ; 56            this
00518bee  CALL 0x00412650                 ; e8 5d 9a ef ff  SMemFree
00518bf3  MOV EAX,ESI                     ; 8b c6         the answer is this
00518bf5  POP ESI                         ; 5e
00518bf6  POP EBP                         ; 5d
00518bf7  RET 0x4                         ; c2 04 00
```

With bit 0 clear the close leaves the stack at the saved `ESI` slot
(`[ESP0 - 8]`, `ESP0` the entry `ESP`) and the two `POP`s plus the `RET 0x4`
bring it back to `ESP0 + 8`. With bit 0 set the four pushes reach
`[ESP0 - 28]` and the `RET 0x10` of `SMemFree` lands on the same slot, so both
paths leave the same way. The close's frame holds the return word `0x518bde` at
`[ESP]`, the id word at `[ESP + 4]`, the saved `ESI` at `[ESP + 8]` and the
saved `EBP` at `[ESP + 12]`; the free's holds the return word `0x518bf3`, then
`this`, the tag, -1, 0, the saved `ESI` and the saved `EBP`. The registers after
the return: `this` in `EAX` and in `ECX`, the incoming values in `EBX`, `EDX`,
`ESI`, `EDI` and `EBP`.

The oracle is `tools/emu/slog_close_free.py`:

```
cd tools/emu
.venv/bin/python slog_close_free.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
.venv/bin/python slog_close_free.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The two hooks stand in for the close (nstack 1) and for `SMemFree` (nstack 4),
read the call site, the frame words and the seven registers, record one event
each and answer with the case's own answer, which the stub puts in `EAX` and the
wrapper drops; they write no register of their own, so the `EAX` of the free is
the answer of the close. Each case points `this` at one of four heap buffers
carrying the id word the wrapper reads. The observables of a case: the hook
events in order, the seven registers after the return, `ESP`,
`EIP == emu.RET_MAGIC`, the 0x40 bytes below and at the entry `ESP`, the four
object buffers and a heap buffer the wrapper must not touch. The fixed cases walk
twelve (id word, argument) pairs, five with bit 0 clear and seven with it set;
the mutants cover the two hook events, the registers, both frames, the object
buffers and the `ESP` the `RET 0x4` leaves. No callee body runs. The `ok:` line
prints the fixed-case count and the mutation run prints one `caught` line per
mutant, so both totals come from the commands above.