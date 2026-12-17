# The guarded state bit test, `FUN_0063a460`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x63a460 0x63a499` on 2026-12-14.  The oracle is
`tools/emu/state_bit_test.py`; it runs game.exe's own code with no files and no
MPQs:

```sh
cd tools/emu && .venv/bin/python state_bit_test.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0063a460` | `state_bit_test` | stdcall `ret 4`: one stack bit index.  The bit of the bitmap at `[[DAT_00744304] + 0xfc]` under the bound at `+0xc4`, kept as its mask value; 0 for a negative index or an index at or past the bound | not ported |

## `FUN_0063a460` (`state_bit_test`)

57 bytes:

```
0063a460  PUSH EBP
0063a461  MOV  EBP,ESP
0063a463  MOV  ECX,[EBP + 0x8]           ; the stack index
0063a466  TEST ECX,ECX
0063a468  JL   0x0063a493                ; a negative index answers 0
0063a46a  MOV  EAX,[0x00744304]          ; the data tables block
0063a46f  CMP  ECX,[EAX + 0xc4]
0063a475  JGE  0x0063a493                ; at or past the bound: 0
0063a477  MOV  EAX,[EAX + 0xfc]          ; the bitmap
0063a47d  MOV  EDX,ECX
0063a47f  SAR  EDX,0x5                   ; index / 32
0063a482  MOV  EAX,[EAX + EDX*0x4]       ; that dword of the bitmap
0063a485  AND  ECX,0x1f
0063a488  AND  EAX,[ECX*0x4 + 0x6ce268]  ; and the bit mask
0063a48f  POP  EBP
0063a490  RET 0x4
0x63a493  XOR  EAX,EAX
0x63a495  POP  EBP
0063a496  RET 0x4
```

The index arrives as the single stack word at `[EBP+8]` and the callee pops it
with `RET 4`.  `ECX` and `EDX` are scratch.  Two guards come first: the index is
tested against 0 with a signed compare, and against the dword at `+0xc4` of the
block `[DAT_00744304]` points at, again signed, with `JGE` so an index equal to
the bound is refused.

The mask table at `0x6ce268` is 32 dwords and entry `i` is `1 << i`:
`DumpBytes 0x6ce268 0x6ce2e8 0x40` on 2026-12-14 lists
`00000001 00000002 ... 80000000` in order.  So the answer is the bitmap's bit
kept as its mask value, 0 or a power of two, and a caller tests it against zero.
`SAR EDX,5` is a signed shift, and the negative guard above it means the index
reaching that point is not negative.

The same shape appears beside it with a different bitmap and bound:
`0x0063a270` (`word_bitmap_bit_get`) reads `[data tables] + 0xdc`,
`0x0063a2f0` (`word_bitmap_bit_unchecked`) reads `+ 0xd4` with no guard, and
`0x0063a4a0` (`state_flag_test`) tests the bits at `+ 0x100` and `+ 0x104`.
Names.tsv:2990 records the shared mask table for the first of them.

Callers (XrefsTo, 2026-12-14): `FUN_00578c20` at `0x578c4c` and `FUN_005cec90`
at `0x5ced46`.  [combat.md](combat.md):1056 describes the first: the NPC heal
turns off "states 2 (poison) and 1 (freeze) ... and states flagged at
DataTables+0xfc (`FUN_00578c20` → `FUN_0063a460`: the curses)".
[skills-frontier.md](skills-frontier.md):56 records the second testing "a later
state whose `FUN_0063a460` is nonzero".

## The oracle

`tools/emu/state_bit_test.py` builds the block `[DAT_00744304]` points at: it
allocates `0x120` bytes, writes the bound at `+0xc4` and the bitmap pointer at
`+0xfc`, and allocates the bitmap with one dword per 32 indices.  The game's own
mask table is used, since the code reads it at its own address.  Each case checks
`EIP` at the return sentinel, `EAX`, the bitmap and the block byte for byte, the
`ESP` the `ret 4` leaves (the sentinel word plus eight), and `EBP`, `ESI` across
the frame.  `EDX` is left out: the function writes it with the shift.

The 12 fixed cases announce a boundary each: the first bit, a bit set and a bit
clear in the first dword, the low bit of the second, the top bit of the second,
a negative index, an index at the bound and one past it, a bound of 0, a
negative index whose bitmap would answer for it, a clear bit in the second dword
that a wrong word index reads past, and bit 16 set with bit 0 clear so a wrong
mask index answers 1.  The random cases draw a bound from 0, 1, 8, 32, 33 and 64
with a random bitmap and an index from -3 to the bound + 2.  Eight mutants are
planted in the model: `negative_check_dropped`, `bound_off_by_one`,
`bound_check_dropped`, `bound_offset_wrong`, `words_offset_wrong`,
`word_index_wrong`, `mask_index_wrong` and `returns_bit_number`.  The run prints
`ok: 32 cases for FUN_0063a460 state_bit_test`, one
`caught FUN_0063a460.<claim>` line per mutant and `mutants ok`; `--count 1`
gives the 12 fixed cases with the same eight mutants.