# sbig_append_word: appending one word to a small-big number

The tracing agent chose the name below; the callees were already named
(`sbig_grow_step`, `sbig_resize`, zero_mem). The oracle:

```sh
cd tools/emu
.venv/bin/python sbig_append_word.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00423540` | `sbig_append_word` | ESI the number (L at +0, used at +4, data pointer D at +8, grow step S at +0xc, count N at +0x10), one stack word W (RET 4, void return). When N >= used it builds X = N+1 and if X > L takes the step — S, or `sbig_grow_step`'s result when S is zero, which caches 0x40 above the threshold — rounds X up to a multiple of that step and calls `sbig_resize` with it; then clears (N − used)*4 + 4 bytes from D + used*4 and writes X into used. Stores W at D + N*4. Finally, when N+1 exceeds both used and L it grows again the same way, and in either case writes N+1 back to used | no counterpart found in the tree (`sbig_from_unsigned` cites it) |

## Callers

XrefsTo found four call fragments (measured 2026-12-14): `FUN_004238b0`
(`sbig_from_unsigned`, which documents "dst = the dword u" through this call) at
0x4238bb, and three inside `FUN_00425350` (next to `sbig_div_long_forward`,
`sbig_pow_mod_forward`) at 0x42540a, 0x4254b6 and 0x425562.

## Notes

- Block B's grow branch cannot fire on non-wrapping counts: after block A used is
  already X = N+1, and on the skip path (N < used) X ≤ used too. The oracle still
  covers both branches of its comparison with a mutant that grows on either bound
  instead of both.
- The data pointer sits at +0x8 of the struct, and buffer accesses in the body go
  through `[ESI+8]` each time, so a resize hook that reallocated would move the
  region mid-call; it records the requested size only and zero_mem clears for real.

## The disassembly

The three blocks span `0x423540`..`0x4235ed` (173 octets per functions.tsv, RET 0x4
at 0x4235ea); the count gate is at 0x423548, the grow-round-clear sequence at
0x42354e..0x42359c, and the final write-back at 0x4235ae..0x4235e2. Re-check:
disassemble `0x423540`..`0x4235ed`.