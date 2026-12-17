# FUN_0041da60 — `quantize_word_stream`

TODO.md (T378) lists this function with two callers and no internal calls, matching the XrefsTo
run of 2026-12-11: FUN_0041e360 and FUN_0041e3c0 reach it through a shared shape — both first call
FUN_0041da30 (storm_bits_widths) with a stack word, then push five dwords and this function's body.
The sibling word-copy core FUN_0041dce0 is the only other reader of DAT_006cfd38; no d2d
counterpart was found in the tree, so the name describes the mechanics: a word stream leaves an
escape-quantized byte run per entry.

Params (cdecl, ret 0x14): [EBP+8] capacity, [EBP+0xc] source word pointer, [EBP+0x10] a bound item
p3, [EBP+0x14] count n, [EBP+0x18] shift byte; EAX = destination start. The function calls nothing.

## Frame layout and the aliasing that makes it confusing

| Slot | Role during one call |
|------|----------------------|
| `[ebp-0x38] + 4*i` | D[i]: the sign-extended echoed word of entry i (n slots, from the echo loop) |
| `[ebp-0x30] + 4*i` | budget of entry i — two slots past its data word, so budget[i] aliases D[i+2] |
| `[ebp-8]` | current entry index: starts at n-1, toggles between 0 and 1 only while n == 2 |
| `[ebp-0x28]` | loop bound floor(p3/2) as an unsigned shift; for n == 3 this is also budget[2], so it drifts |
| `[ebp-0x20]` | iteration counter, initialised to n; aliases budget[n-2] |
| `[ebp-0x18]/[-0x24]/[-0x14]` | accumulator sum / shifted-table half / OR accumulator of the current run path |
| `[ebp-0x1c]` | the shift byte saved per iteration, then reused as the accumulator cap |
| `[ebp-0x10]` | walk guard: the write-offset term when it is non-negative, else 0 |

Because budget[i] reads D[i+2], an entry's budget can hold an echoed word (any s16 value, so a
negative one makes its table lookup wrap back below DAT_006cfd38 — the oracle resolves these
through machine memory) or a slot the function writes itself at other times.

## The disassembly (0x41da60..0x41dcd9)

| Address | Instruction group | Role |
|---------|-------------------|------|
| 0x41da66..89 | `CMP EDX,2` / `JNC`; else `MOV EAX,2` + ret | a capacity below 2 returns 2 before anything is written |
| 0x41da8c..9c | `SUB AL,1`, store at `[ebp-3]`, write word at ESI | header byte (shift-1) mod 256 << 8; ESI passes two bytes |
| 0x41da9f..ab | `LEA EAX,[EBX+EBX]`, SUB/ADD over ESI, `CMP`/`JG` | signed 2n+2 vs capacity: a miss returns the wrapped 2n+2 after only the header |
| 0x41daad..d5 | budgets 0x2c at `-0x30/-0x2c`; loop: MOVSX into D[i], echo DX, ESI += 2 | the echo fills D[0..n-1] and dst; budget slots of entries 0/1 get overwritten by D[2]/D[3] words when n is large enough |
| 0x41dad7..db | `CDQ`/`SUB EAX,EDX`/`SAR`, `SUB EAX,ESI`, `ADD EDI,EAX` | floor(p3/2) with the negative-correction minus the write position |
| 0x41dae3..f2 | SETL/SUB/AND chain into `[ebp-0x10]`; `[ebp-0x20] = n` | walk guard = the offset term when non-negative, else 0; counter base = n |
| 0x41daf5..db | `SHR EAX,1`, `LEA EDI,[EBX-1]`, store bound and index; `JC` | raw unsigned bound floor(p3/2); entry index starts at n-1; a counter already at or past the bound returns the bytes written (2) without entering the loop |
| 0x41db1b..26 | pos+2 vs capacity, signed `JG` | mid-loop bail at 0x41dccb returns pos+2 |
| 0x41db2c..3a | `CMP EBX,2` / SETZ on the index | while n == 2 the entry index toggles between 0 and 1 each iteration |
| 0x41db3d..55 | MOVSX word, `SUB`/`CDQ`/`XOR EAX,EDX`/`SUB EAX,EDX` | signed magnitude of (word - D[idx]) through the absolute-value trick |
| 0x41db57..7a | signed CMP, SETGE/SUB/AND 0x40; budget word → `[budget*4+DAT_006cfd38]`, `SHR` by the shift byte | flag byte 0x40 when below; unsigned compare of mag against the shifted table value picks walk or escape |
| 0x41db7e..96 | decrement a nonzero budget by one, `MOV byte[ESI],0x80`, JMP to the counter block | escape path: it skips the accumulator and join entirely |
| 0x41db9b..dbe6 | walk while mag > 2*table value: guard and budget<0x58 checks, `budget += 8` clamped at 0x58, reload table, decrement guard, emit 0x81 | the run walk; each emission needs both a nonzero guard and budget under 0x58 |
| 0x41dbe6..dc44 | `SHR` by the header byte into `-0x24`; working bit doubles from 1 to its cap (min(the shift-derived bit, 32)); each pass folds one shifted table bit into the OR accumulator while sum+t stays under mag | half-word accumulation for this iteration |
| 0x41dc46..dca3 | `D[idx] ± join` clamped to [0x8000 neg, 0x7fff], emit flag\|bits low byte, `DAT_006cfcb8` value added to the budget, clamp into [0,0x58] | one joined byte per run-path iteration; the join writes D[idx], which for some n lands on the bound slot itself |
| 0x41dcab..b7 | counter += 1 vs the (possibly drifted) bound, unsigned `JC` back | the loop re-enters while the counter stays below the bound |
| 0x41dcbe..c8 | EAX = ESI - dst | an unbroken pass returns the final write position |

The emitted byte stream is therefore: two header bytes, the n echoed words, then per iteration one
escape byte (0x80) or walk emissions plus one joined byte. The join value does not appear in the
output directly — it lands in D[idx], which steers later iterations' signed compare and, through
the budget/bound aliases, can move the loop bound itself.

## The oracle

`tools/emu/quantize_word_stream.py --exe game.exe [--mutation-check] [--count N]`. The stack window
around sp is re-zeroed before each call so reads of unwritten frame slots see zeros and match
the model's zero-initialised frame; table lookups at DAT_006cfd38/DAT_006cfcb8 resolve through the
machine, wrapped mod 2^32 like the register arithmetic, because budget slots can hold echoed words
that point below the table base. Random cases cover n in 1..8 (n == 0 would read an uninitialised
slot), negative and large p3, tiny caps that trigger both capacity gates, and the safe set of
shift bytes whose accumulator cap stays reachable, and word mixes spanning tiny diffs to the s16 extremes; a seeded
sweep fills up to --count (default 32). Return dword and the whole output window compare against a
literal instruction-level transcription in `Model`.

Mutants claimed: untouched header decrement, ignored pre-loop capacity gate, skipped echo store,
omitted absolute-value trick, budget initialiser 0x2b, swapped escape byte, bail without the
plus-two, entry index initialised to n instead of n-1. Table-aware forced probes pin a threshold
for the ones that need a specific diff or budget state; each claim is caught at the default count
and at `--count 1`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041da60` | `quantize_word_stream` | call-free escape quantizer: header ((shift-1)&ff)<<8, echo of n words, then a per-entry loop over an index that toggles only for n==2 whose budget slots alias the echoed data; magnitude vs a shifted bit table picks 0x80 escapes (budget shrinks) or 0x81 walks (budget grows by 8 to 0x58); run-path iterations join half-word accumulator bits with the clamped D[idx] delta, emit flag\|bits and grow the budget via DAT_006cfcb8; loop runs while an unsigned counter from n stays below floor(p3/2), which aliases budget[2] for n==3; returns final position. Reached by FUN_0041e360 (storm_quantize_forward_1, storm-quantize-forward-1.md) and FUN_0041e3c0 after storm_bits_widths. tools/emu/quantize_word_stream.py | no counterpart found in the tree |