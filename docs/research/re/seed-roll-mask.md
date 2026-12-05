# SOURCE: a two-dword seed step that answers a masked word — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-05, read from
the local disassembly. The function below takes the state in `ECX` (a block whose
`+0` is the low word and `+4` the high word), the word added to the answer in
`EDX`, and one bound on the stack that it pops itself. It steps the state with the
multiplier `0x6ac690c5` that [units.md](units.md) records for the unit seed, the
shape `components/rules/rules.hpp` documents for `Rng`, and answers a masked word.
Its neighbour `FUN_00472280` (`seed_roll_base`, names.tsv) does the same step and
tests the bound: names.tsv records `EDX` for a bound under 1 and `low % n` when
the bound is not a power of two, where the reading below only masks.
`build/gaps/functions.tsv` (2026-12-05) lists no caller and no callee for it, and
`XrefsTo 0x472240` on 2026-12-05 lists no reference. Re-check with
`tools/ghidra/fn.py 00472240`. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00472240` | `seed_roll_mask` | `ECX` is the state block and `EDX` the word added to the answer; the bound is the one stack word above the return address, cleaned by the callee (ret 0x4), so the caller pushes it and the callee pops it. `EAX = [ECX]` is multiplied by `0x6ac690c5` (`MUL EDX`, unsigned, the 64-bit product in `EDX:EAX`); `ESI` takes the product's low word, `ADD ESI,EAX` adds `[ECX + 4]` (the state's high word) to it and `ADC EDX,EBX` adds that sum's carry to the product's high word, `EBX` being zeroed. Both words are stored back, `[ECX] = ESI` and `[ECX + 4] = EDX`, so the new low word is `(low * 0x6ac690c5 & 0xffffffff) + high` and the new high word is `(low * 0x6ac690c5 >> 32) + that carry`, mod 2^32. The answer in `EAX` is `((bound - 1) & new low) + the entered EDX`, mod 2^32: the stack word is read at `[EBP + 8]` (`EBP` is `ESP` after the first push), then `ADD EAX,-0x1`, `AND EAX,ESI`, `ADD EAX,EDI`, where `EDI` holds the `EDX` the function was entered with. The four `POP`s restore `EDI`, `ESI`, `EBX` and `EBP`; `ECX` still points at the block and `EDX` still holds the new high word when the function returns, and `EAX` holds the answer. | differs (`Rng::next` in `components/rules/rules.hpp` keeps the step and the two stores; its roll masks only for a power-of-two bound and `Rng::range` supplies the base) |

`FUN_00472240` (0x472240..0x472271, 50 bytes, 25 instructions, the count the
Ghidra `Disasm` run of 2026-12-05 printed) is run by
`tools/emu/seed_roll_mask.py`:

```
cd tools/emu
.venv/bin/python seed_roll_mask.py --exe "$D2_GAME_EXE" --count 500
.venv/bin/python seed_roll_mask.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The body holds no call and no import, so the oracle hooks nothing and runs
game.exe's own instructions against a model of the reading. It plants a 0x40-byte
state block (the two words at `+0` and `+4`, the sentinel elsewhere) and a
0x40-byte stack window from entry ESP - 0x20 to entry ESP + 0x20 planted as a
sentinel pattern: the saved `EDI`, `ESI`, `EBX` and `EBP` come back at entry ESP -
0x10, - 0xc, - 8 and - 4, the entry ESP holds the return address the oracle
planted, the bound the caller passed sits at entry ESP + 4, and the words below
the frame and above the bound keep the sentinel. Both images are read back after
the call, so a write into the block, past it or into the window shows. The
compared values are EAX, ECX, EDX, EBP, EBX, ESI, EDI, EIP and the ESP the
`RET 0x4` leaves, which is the entry ESP + 8: the return word is popped and the
bound is cleaned by the `RET` immediate. The fixed cases put the bound at 0, 1, 2,
3, 0x100, 0x29A, 0x7fffffff, 0x80000000, 0xfffffffe and 0xffffffff over one
state, then ten states whose words are 0, 1 or 0xffffffff with the bound 0x100, so
both sides of the `ADD ESI,EAX` carry are reached inclusive, plus one case with
the bound 1 whose carry the model computes, and one case whose `ADD EAX,EDI` wraps
past 0xffffffff; the random cases draw each of the four words from that small
domain or from anywhere in the dword range. `--mutation-check` prints one
`caught` line per defect it plants: a different multiplier, the high word or the
carry dropped from the step, the high word read at `+8`, the mask or the `- 1` or
the added word dropped, the mask taken from the state's high word, the added word
taken as 666 or applied before the mask, a returned 0, the incoming EAX, the
state's low word or the new high word, EDX dropped or taken from the low word, one
of the two stores dropped, exchanged or written at another offset, a word expected
in the block or below the frame, an ESP that leaves the bound behind or cleans two
words, one of the four kept registers not restored, and `ECX` moved off the block.

Re-check the reading with `python3 tools/ghidra/fn.py 00472240`. The counts above
come from `python3 tools/gaps.py` (2026-12-05) and from the Ghidra runs named with
their date; the number of defects is the number of `caught` lines that
`--mutation-check` prints.