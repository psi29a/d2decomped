# SOURCE: Storm bit reader and writer — game.exe 1.14d

`SOURCE` rows (Storm, statically linked) of `build/gaps/functions.tsv`
that were `untouched` on 2026-11-24: thiscall helpers on two small records,
a bit reader (`+0` the next 16-bit word, `+4` the bits held, `+8` their
count) and a bit writer (`+0` the start, `+4` the room left in bytes, `+8`
the next byte, `+0xc` the bits held, `+0x10` their count). The reader's
only `init` caller is `FUN_0041f9e0`, the writer's `FUN_0041f980`; the
writer's `put` is called by `FUN_0041d9e0` and `FUN_0041f850`
(XrefsTo, 2026-11-24). Read from the disassembly; each row is run by
`tools/emu/storm_bits.py` (its `gaps-runs` line) against a model, with
`--mutation-check`. Re-check with `tools/ghidra/fn.py <address>`. The
**d2d** column is as in [game-frontier.md](game-frontier.md); d2d has no
such Storm bit streams.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041d880` | `storm_bits_read_init` | `ECX` reader, source (`RET 4`): the bits `+4` = the source's first dword, the pointer `+0` = source + 4, the count `+8` = 0x20 | no counterpart |
| `FUN_0041d8d0` | `storm_bits_peek` | `ECX` reader, n, mask (`RET 8`): when the count `+8` is at most n (unsigned), the next 16-bit word goes in above the held bits (`SHL` by the count, mod 32), the count grows by 16 and the pointer by 2; returns the held bits AND mask, nothing consumed | no counterpart |
| `FUN_0041d900` | `storm_bits_skip` | `ECX` reader, n (`RET 4`): the held bits shift right by n (mod 32), the count `+8` goes down by n | no counterpart |
| `FUN_0041d920` | `storm_bits_write_init` | `ECX` writer, destination, size (`RET 8`): the start `+0` and the next byte `+8` = destination, the room `+4` = size, the held bits `+0xc` and their count `+0x10` = 0 | no counterpart |
| `FUN_0041d940` | `storm_bits_written` | `ECX` writer: returns the next byte `+8` minus the start `+0` | no counterpart |
| `FUN_0041d950` | `storm_bits_put` | `ECX` writer, value, n (`RET 8`): value goes in above the held bits (`SHL` by the count, mod 32), the count grows by n; then while 8 or more are held, the low byte is stored at `+8` when the room `+4` is non-zero (next byte + 1, room − 1), else dropped, and the bits shift down by 8 | no counterpart |
| `FUN_0041d9a0` | `storm_bits_flush` | `ECX` writer: while bits are held, the low byte is stored as in `storm_bits_put` (dropped with no room), the bits shift down by 8 and the count goes down by 8 at most | no counterpart |
| `FUN_0041da30` | `storm_bits_widths` | `EDX` selector, `ECX` byte out, `EAX` dword out, no stack arguments: 1 or 2 give 4 and 6, 3 gives 6 and 8, others (0 included) 5 and 7. Callers `FUN_0041e360`, `FUN_0041e3c0` | no counterpart |
| `FUN_0041e9e0` | `storm_bits_take` | `ECX` reader, n, mask (`RET 8`): one 16-bit word goes in above the held bits (`SHL` by the count `+8`, mod 32) and the count grows by 16 when the count is at most n (one conditional refill) (`CMP` / `JA`), the pointer `+0` moving by 2 with it; the function then returns the held bits AND mask, taken before the shift, stores `held >> n` (mod 32) in `+4` and `count - n` in `+8`. XrefsTo: 0 (2026-12-04) | no counterpart |

`FUN_0041e9e0` is `storm_bits_peek` and `storm_bits_skip` on the same record in
one body, read from the local disassembly (0x41e9e0..0x41ea1d, 62 bytes, 22
instructions) on 2026-12-04. Its own oracle is
`tools/emu/storm_bits_take.py`, which runs the count against n over the small
domain `0, 1, 15, 16, 17, 31, 32, 33` — both sides of the `JA` and the equality
it drops through — then moves each of the held bits, the count, n and the mask
to the 32-bit ends, and checks the returned EAX, the three record dwords, the
nine dwords around the record, the source buffer, the two caller words, the
words above the frame and EBX/ESI/EDI; `--mutation-check` catches 28 planted
defects, including the inverted `JA`, a shift by n, a one-byte read and the
masked value taken after the shift.
