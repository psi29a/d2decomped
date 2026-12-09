# SOURCE: a key compare with a flag tie break — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-05, read from
the local disassembly. The helper below is a leaf: no call, no import and no FPU
instruction, and `XrefsTo 0x469450` on 2026-12-05 lists no reference to it, so
none of its callees has a names.tsv row to cite. Re-check with
`tools/ghidra/fn.py <address>`. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00469450` | `key_flag_compare` | Two stack words, the left pointer at `[EBP+8]` and the right one at `[EBP+0xc]`, both read and left where they are (the function ends on a plain `RET`, so the caller cleans them). The dwords at `+0` of the two are compared as signed: a smaller left answer is -1 (`OR EAX,0xffffffff`), a larger one is 1 (`MOV EAX,1`). On a tie the dword at `+6` is read: with a 0 left flag the answer is 1 when the right flag is not 0 and 0 when it is (`XOR`/`CMP`/`SETNZ`); with a left flag that is not 0 the answer is `(right flag != 0) - 1`, that is 0 when the right flag is not 0 and -1 when it is (`NEG`/`SBB EAX,EAX`/`NEG`/`SUB EAX,1`). The two `+6` words are read on the tie path only; the keys are read on each path. | not ported |

`FUN_00469450` (0x469450..0x469492, 66 bytes, 34 instructions, the count the
Ghidra `Disasm` run of 2026-12-05 printed) is run by
`tools/emu/key_flag_compare.py`:

```
cd tools/emu
.venv/bin/python key_flag_compare.py --exe "$D2_GAME_EXE" --count 500
.venv/bin/python key_flag_compare.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The oracle plants two argument blocks (16 bytes each, the key at `+0`, the flag at
`+6`, sentinel elsewhere), passes them as the two stack words and reads both blocks
back after the call, so a write into an argument shows. It compares that with the
0x20 bytes from entry ESP - 0x10 to entry ESP + 0x10 planted as a sentinel pattern
(the saved `ESI` at entry ESP - 8 and the saved `EBP` at entry ESP - 4 come back,
the entry ESP holds the return address the oracle planted, the two argument words
above it keep the block addresses and the words outside those keep the sentinel),
EAX, EBP, ESI, EBX, EDI, EIP and the ESP the plain `RET` leaves, which is the
entry ESP + 4 because the function leaves its two arguments for the caller. The
fixed cases put the two keys at 0, 1, 0x7fffffff, 0x80000000 and 0xffffffff, so
both sides of the signed `CMP` and the tie are reached inclusive: all 25 pairs,
each with eight flag pairs — (0, 0), (0, 1), (0, 0x80000000), (1, 0),
(0x80000000, 1), (0xffffffff, 1), (1, 0xffffffff) and (0x80000000, 0x80000000),
200 fixed cases. Both flags therefore take 0, 1, 0x80000000 and 0xffffffff, and
each of the four arms of the tie path runs: a 0 left flag answers 0 with a 0
right flag and 1 with 1 or 0x80000000 (`XOR`/`CMP`/`SETNZ` at 0x469487), a left
flag that is not 0 answers -1 with a 0 right flag and 0 with 1, 0xffffffff or
0x80000000 (`NEG`/`SBB EAX,EAX`/`NEG`/`SUB EAX,1` at 0x469478). The random cases
make one case in four a tie and one each the left key larger or smaller. `--mutation-check`
prints one `caught` line per defect it plants: an unsigned compare, the operands
swapped, the -1 answer taken as 1 and the 1 answer as 0, the tie returning 0, the
left flag test dropped or inverted, the right flag read from the other block, the
`SUB EAX,1` dropped, the `SETNZ` taken as `SETZ`, a returned 0, the left key
returned, the incoming EAX returned, a saved register word dropped, taken from the
sibling slot or not kept, an argument word dropped or taken from the other block,
a written argument block and an ESP that leaves the arguments behind or cleans
them.

Re-check the reading with `python3 tools/ghidra/fn.py 00469450`. The counts above
come from `python3 tools/gaps.py` (2026-12-05) and from the Ghidra runs named
with their date.