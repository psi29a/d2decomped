# item_prop_line_format — FUN_004e5e90, one record-table row's text line

One function per row here; tables sorted by address. Verified with tools/emu/item_prop_line_format.py.

| address | name | what the disassembly shows |
|---|---|---|
| 0x004e5e90 | item_prop_line_format | walks a fixed record table (base in EAX, the sole caller passes 0x72d6c0) and for each record whose +0 word equals the row code FUN_00629da0 answers for the unit at [ebp+8], reads stat 0x47 through FUN_00625480, formats the resolved text of the record's +8 word with the FUN_00413a40/FUN_00526320 pair into two 0x100-byte frame buffers, then appends those pieces plus the whole second buffer into the caller's destination at [ebp+0xc] |

## Signature and the table

- EAX: the record-table base. The one call site (XrefsTo measured 2026-12-12) is
  FUN_004e60a0 at 0x4e60e8, which passes 0x72d6c0; item-names.md places that caller with the
  item property lines ("joins the lines with separators").
- [ebp+8]: a unit pointer `p`, handed to FUN_00629da0 (which type-checks `[p]==4` and then
  resolves a row code; a null or wrong-kind p logs through FUN_00408a60 and dies at the
  FUN_00681e09 wrapper) and to unit_stat_value as its first argument.
- [ebp+0xc]: the destination buffer `D`; only the final append writes into it (through a
  stand-in in the oracle, so the recorded wiring is the observable surface).
- RET 0x8. The return value is the loop's final counter: N for a count global of N ≥ 1, and
  0 otherwise (EAX is zeroed at 0x4e5e9e and the count check `CMP [0x72d720],ESI / JBE`
  exits before anything else touches it).

The table itself (DumpBytes 2026-12-12) holds six 16-byte records at 0x72d6c0..0x72d71f,
each `{code@+0, kind@+4 = 1, strid u16 @+8 (repeated at +0xa), flag@+0xc = 2}`; the real
codes are {0,1,2,3,9,7} and the strids run 0x0daa..0x0daf. The count global sits immediately
after the last record at 0x72d720 (value 6 when dumped). Two reads are hoisted against fixed
addresses: the count at 0x72d720 (`CMP` at 0x4e5eec, tail compare at 0x4e6061), and a per
record check of `[0x72d6cc + 16*i] == 2` — the local at -0x30 is `0x72d6cc - base` (computed
once at 0x4e5f03) added to the walking pointer, which for the caller's base is exactly the
record's own +0xc field.

## One record's pass (only when code == key)

- The frame heads get SI written as a word at -0x23c and -0x13c (0x4e5f22/0x4e5f29). ESI is
  zeroed at 0x4e5eee and no later instruction writes it — the loop counter lives at [ebp-0x8] — so those
  stores write zeros, and each `CMP EDI,ESI` below is a test against zero.
- unit_stat_value(p, 0x47, 0): three pushes at 0x4e5f1e..0x4e5f21 (the first is ESI = 0), the
  callee RETs 0xc; the answer lands in EDI.
- A kind gate then shifts that answer: codes {8,9}, {6,7} and {10,11} each take one `SAR EDI,8`
  (0x4e5f37..0x4e5f60). The compared word is `[EBX]`, which the match gate at 0x4e5f13 has
  already pinned to the key — so the gate tests the matched code, not a second field.
- Positive stat (EDI > 0): CX = the u16 at rec+8 (0x4e5f67), resolved through FUN_00524a30
  (0x4e5f73) and stored to -0x4. A compiler-emitted second source reading rec+0xa at 0x4e5f6f
  is unreachable: the `JGE` at 0x4e5f6d re-tests the flags of the same compare and is taken
  whenever the +8 path was skipped.
- EDI == 0 jumps straight to the loop tail (0x4e5f7d), so such a record contributes nothing
  further; a negative stat would carry -0x4 = 0 into the tail's wide_copy and read address 0,
  which no case here produces.
- Format pair: ten SI words stamp -0x1c..-0xa (0x4e5f8f..0x4e5fb3), then the vsnprintf_cut
  wrapper FUN_00413a40 runs with (dst = -0x3c, size 0xa, fmt 0x6d6454, value = EDI) — four
  pushes cleaned by `ADD ESP,0x10` at 0x4e5fbc; the wrapper hands buffer+size to FUN_00413a00
  and zeroes its return when either checked word is negative. FUN_00526320 then converts the
  -0x3c output into -0x1c with a count of 9 (fastcall ECX dst, EDX src, RET 0x4).
- The +4 kind field must be 1 (`SUB EAX,1 / JNZ` at 0x4e5fcc); the miss reaches the out-of-line
  arm at 0x4e6079, which logs line 0x141 through FUN_00408a60 and calls FUN_00681e09 with -1.
- On a positive stat: wide_copy(BufHi, the -0x2c slot's text) then the append sibling over
  BufHi from -0x1c (0x4e5fe2..0x4e5ff3); otherwise just wide_copy(BufHi, -0x1c) (0x4e5ffa).

## The tail and the exit arms

Per processed record with EDI != 0, after the hoisted `[rec+0xc] == 2` check at 0x4e6005
(miss → arm at 0x4e6098 logging line 0x13d): wide_copy(BufLo, -0x4), then four appends into
BufLo — the -0x20 slot's text (the f9b lookup), BufHi itself, and the -0x28 slot's text (the
f9e lookup) at 0x4e601d..0x4e6045 — and finally an append of BufLo into D ([ebp+0xc]) at
0x4e604a. The three up-front lookups (0x4e5ebf..0x4e5ed9) resolve f9e → -0x28, f9b → -0x20 and
fa2 → -0x2c before the count check.

Both exit arms sit after the last RET behind branches the body takes (0x4e5fd2 and 0x4e6009),
and both end in the FUN_00681e09 wrapper — exactly the shape oracle-scope.md accepts: the
guards are input/invariant checks (a kind word, a flag word) that a plausible entry does not
trip, the oracle traps the wrapper so "the arm is not entered" is asserted per case, and the
model computes the positive-stat branch a negative one would take instead. The loop tail at
0x4e6058 advances the [ebp-0x8] counter and EBX by 16 while the counter stays below the count
global; RET 0x8 follows at 0x4e6076.

## Frame map (from EBP)

| slot | size | role |
|---|---|---|
| -0x23c | 0x100 | BufLo: zero-filled first; receives the tail's copies/appends and is appended into D |
| -0x13c | 0x100 | BufHi: zero-filled second; holds the fa2 text plus the formatted text (or just the formatted text) |
| -0x3c | — | vsnprintf_cut output slot (wrapper dst) |
| -0x1c..-0xa | 0x14 | ten SI-word stamps; utf8_to_units' destination |
| -0x30/-0x2c/-0x28/-0x24/-0x20/-0x4/-0x8 | 4 each | hoisted base+0xc pointer, fa2/f9e/f9b texts, key, per-record text, loop counter |

## The oracle

tools/emu/item_prop_line_format.py plants the table at its real address (so both hoisted
reads hit planted bytes), hooks the string lookup, the row-code resolver, unit_stat_value,
the vsnprintf wrapper, utf8_to_units and the two text copiers as recording stand-ins that
copy nothing, and traps FUN_00681e09 plus its assert/report pair. Cases cover a zero count,
a key no record matches, one match, several matches, a shift-gate case with one raw stat
landing on 0 after SAR 8, a partial-match case, and a count-edge case whose +1 record is the
only matcher. Six mutants — swapped up-front text slots, an off-by-one count, a dropped match
gate, a missing shift, swapped tail appends, and a reversed final append — are caught at
`--count 1` and at the default count (seed sweeps 7/999/31415 also pass).