# SOURCE: the store of the dword at `0x881c04` — game.exe 1.14d

Rows of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`): `Disasm`
over the function's own range, `DumpBytes` for its bytes and `XrefsTo` over the
function and over the global (`grep -nE '^0051ca' build/gaps/functions.tsv`
lists the rows). One seven-byte block stores a dword and returns; the `bnet_`
prefix follows the family of neighbours around it (the same block of functions
that push the buffer at `0x881bf0` into the import at `[0x6cc3a0]`, among them
`FUN_0051c470`, the close side [unnamed-frontier.md](unnamed-frontier.md)
mentions), while what the stored dword itself holds stays unestablished. The
**d2d** column is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0051c9b0` | `bnet_dword_gated_call` | 43 bytes, one callee: `ECX` and `EDX` in, no stack word, bare `RET`. The import at `[0x6cc3a0]` (kernel32 `InterlockedCompareExchange`) is called with the buffer `0x881bf0` and two zero words and answers the dword the buffer holds. A nonzero answer becomes `ECX` to `FUN_0040dee0` with the incoming `ECX` in `EDX` and the incoming `EDX` as its one stack word, and that call's answer is returned; a zero answer returns 0. `XrefsTo 0x51c9b0` on 2026-12-10 lists the `CALL` at `0x51f36b` in `d2d_bnftp_thread` (tools/emu/bnet_dword_gated_call.py) | no counterpart: d2d has no gate of this shape |
| `FUN_0051c9e0` | `bnet_dword_gated_call_2` | 43 bytes, one callee, the same 43 bytes as `FUN_0051c9b0` (`bnet_dword_gated_call`) with that one `CALL` targeting `0x40df20` instead of `0x40dee0`: `ECX` and `EDX` in, no stack word, bare `RET`. The import at `[0x6cc3a0]` takes the buffer `0x881bf0` and two zero words; a nonzero answer becomes `ECX` to `FUN_0040df20`, which ends on `RET 0x4` at `0x40df57`, and that call's answer is returned; a zero answer returns 0. `XrefsTo 0x51c9e0` on 2026-12-10 lists the `CALL` at `0x521c72` in `FUN_00521bf0`, which has no names.tsv row (tools/emu/bnet_dword_gated_call_2.py) | no counterpart: d2d has no gate of this shape |
| `FUN_0051ca30` | `bnet_dword_taken_test` | 60 bytes, three callees, no stack word, bare `RET`: `FUN_005205f0` fills a two-dword record at `[EBP-0x8]`, `FUN_00520ae0` (`bnet_flag_get`) answers `[0x882528]`, and a set flag or a set first record word answers 0. Otherwise the buffer `0x881bf0` goes into the import at `[0x6cc3a0]` (kernel32 `InterlockedCompareExchange`) with the two zero words that `EAX` still holds, and the answer is 1 when that import returns something nonzero. `XrefsTo 0x51ca30` on 2026-12-10 lists one data reference, `0x72fb08`. `tools/emu/bnet_dword_taken_test.py` hooks the record filler, swaps the import's handler and lets `bnet_flag_get` run | not compared |
| `FUN_0051ca80` | `bnet_dword_store` | 7 bytes, no callee: `MOV dword ptr [0x881c04],ECX` then `RET`, with no stack argument and no register changed, so the answer is whatever `EAX` held on entry. `XrefsTo 0x881c04` on 2026-12-09 lists one other write, `FUN_0051d1c0` at `0x51d23f` (`MOV dword ptr [0x881c04],0x0`, just before it calls `[0x6cc250]`), and one read, the accessor block at `0x51ca70` (`MOV EAX,[0x881c04]` then `RET`, inside the range `game-functions.tsv` gives `FUN_0051ca30`). Its one caller is the block at `0x521ab0` (`MOV ECX,0x1`, the call at `0x521ab5`, `MOV EAX,0x1`, `RET`), reached from the data word at `0x730114`. | not compared |

## `FUN_0051ca80` (`bnet_dword_store`)

7 bytes, `890d041c8800c3` (`DumpBytes 0x51ca80 0x51ca90 0x10 /tmp/bk179-b.txt`;
the `cc` bytes past the `RET` are padding):

```
0051ca80  MOV dword ptr [0x00881c04],ECX
0051ca86  RET
```

No callee runs and the stack is untouched, so the whole of the function is the
store. The read side is the six-instruction accessor block at `0x51ca70` above
it (`MOV EAX,[0x881c04]`, `RET`), inside the range `game-functions.tsv` gives
`FUN_0051ca30`, which has no names.tsv row. `FUN_0051d1c0` zeroes
the dword at `0x51d23f` and calls through `[0x6cc250]`; the single caller of this
store is the block at `0x521ab0`, which passes `ECX = 1`, answers 1 and is itself
reached from a data word at `0x730114`, so the store sits behind a table.

The neighbours of the same block push the buffer at `0x881bf0`, 0x14 bytes below
the stored dword, together with two zero words into the import at `[0x6cc3a0]`:
`FUN_0051c9b0` and `FUN_0051c9e0` (`0x51c9b6`, `0x51c9e6`), `FUN_0051ca30`
(`0x51ca4e`), `FUN_0051ca90` (seven sites between `0x51cb4c` and `0x51cfcc`),
`FUN_0051c470`, `FUN_0051c5c0`, `FUN_0051c7e0` and `FUN_0051d1c0`. Neither
address has a names.tsv row, so the row above claims the store and the accessor
and nothing about the meaning of the block.

The oracle is `tools/emu/bnet_dword_store.py`:

```
cd tools/emu
.venv/bin/python bnet_dword_store.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
.venv/bin/python bnet_dword_store.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

No callee needs hooking. The observables of a case are the 32 bytes around
`0x881c04` (the dword and its neighbours), the 0x40 bytes below and at the entry
`ESP`, the seven registers after the return, a heap buffer that stays put and the
`ESP` the `RET` leaves. The fixed cases walk twelve values; the mutants cover the
store (missing, zeroed, high byte, four bytes below and above, a neighbour), the
seven registers, the stack windows and the `ESP`. The `ok:` line prints the
fixed-case count and each mutant prints a `caught` line, so the totals are the
ones the commands above print, not a hand count.
