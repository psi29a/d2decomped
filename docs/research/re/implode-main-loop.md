# FUN_006b0a10 — `implode_main_loop`

The main compression loop of the PKWARE implode (SCOMP.CPP's `implode_work` family).
It takes the work record `W` that the builder entry `FUN_006b0870` fills in and runs
the read → index → emit walk until the stream ends. TODO.md counts one caller; the
xref is the entry itself, which calls it once after building the tables (`ADD ESP,4`
after the call, so slots answer with nstack 0 like the other boundaries here).

## The work record (offsets from W)

| Offset | Field                                                          |
|--------|----------------------------------------------------------------|
| +0x0   | `W[0]`, the matcher's distance word                             |
| +0x4   | CNT, output byte count; starts at 2 after the entry's header    |
| +0x8   | OFF, bit offset within the current output byte                  |
| +0xc   | DBITS, dictionary bits (4/5/6 for D = 0x400/0x800/0x1000)       |
| +0x10  | DMASK, the dictionary mask (0xf/0x1f/0x3f)                      |
| +0x14  | type, written to the buffer header as a byte                    |
| +0x18  | D, the dictionary size                                          |
| +0x1c  | DISTLENS, 0x40 bytes copied from 0x74bab0 by the forward copy FUN_006b1160 (implode-forward-copy.md) |
| +0x5c  | DISTCODES, 0x40 bytes copied from 0x74baf0                      |
| +0x9c  | LITBITS, literal bit widths; the length groups continue at +0x100 |
| +0x3a2 | code words for those entries                                    |
| +0x19a | match length bit widths (`+0x19a+L`)                            |
| +0x59e | match length code words (`+0x59e+2L`)                           |
| +0x1fca| the output buffer, up to +0x27cc; header bytes at +0/+1         |
| +0x9b0 | the user value, stored raw by the entry                         |
| +0x9b4 / +0x9b8 | the read / write callbacks                          |

## One round of the loop

The inner read loop pulls up to 0x1000 bytes through the read callback into
`W+D+off+0x29d0`. `FUN_006b1290` then indexes the range (implode-index.md) — three
variants pick the start (the entry cursor, that plus 0x204−D, or that minus D) and
the counter K tells them apart; with D ≠ 0x1000 the first round increments K twice. The cursor walk at
`+0x27cc`-relative addresses decides per position:

- no match, or a two-byte match whose distance word reaches 0x100: emit a literal
  (`LITBITS` width and `LITCODES` word for the byte);
- a match crossing E on the last block (E grows by 0x204 at EOF): truncate to what
  fits, or fall back to a literal when fewer than two bytes remain;
- under 8 bytes with room after: weigh against the match one byte later — keep when
  that is no longer, or only one longer while the saved distance word stays below
  0x81; otherwise the byte goes out as a literal and the later match takes over.

A match emits its length pair, then the distance's high bits and its low two or
dictionary bits (`DBITS` of `DMASK & W[0]` past the two-byte case). Between blocks
the window slides (`+0x27cc ← +0x37cc`, D+0x204 bytes, run through the forward copy FUN_006b1160, implode-forward-copy.md) and the cursor rebases by
−0x1000. At the end the final code goes out (n = byte `+0x3a1`, value = word `+0x9ac`,
both zero on the traced path), CNT bumps when a bit offset remains, and the buffer
reaches the write callback with the count pointer at +4.

## The oracle

`tools/emu/implode_main_loop.py` runs FUN_006b0a10 against game.exe 1.14d. The read
and write callbacks stand in at reserved STUB slots (one shared short-read cadence,
zero at end of stream); `FUN_006b0d90` becomes a canned policy — the longest backward
reference within 0x200 bytes, ties to the closest candidate, runs capped at 0x204 —
and writes `W[0] = C−cand+L−1` (one less at the cap); `FUN_006b1290` is logged and
inert; `FUN_006b1210` is hooked with its disassembly except for one write of an
uninitialised stack byte that cannot be predicted. Append transcribes instruction by
instruction so the model mirrors each store. Observables recorded per case are the
event stream, the final W region bytes and the return sentinel EIP.

`--check-setup` compares the model's table build and W setup against a real entry run
for type 0/1 and the three dictionary sizes. Fixed case 0 carries two embedded
snippets placed so their lookahead sites land mid-block; together with cases for the
small dictionary and an empty input, the sixteen mutants (`header_swap` through
`flush_sub_wrong`) are each caught by a fixed case, which is what lets `--count 1`
pass the mutation check. Trace date: 2026-12-12. Runs at default count and at
`--count 1`, both green; seeds 7, 999 and 31415 pass too.

The real `FUN_006b0d90` (hash-chain longest match) is its own item; this file's
policy is a documented stand-in, not a claim about it.