# FUN_006100b0 — `stpl_list_grow_b`

The second list grower of the stpl.h family: a slot-array grow-or-shrink driven by
a descriptor in ECX with the stock field meanings from h-lists.md's record layout
(`+0` capacity, `+4` count, `+8` array base, `+0xc` stride; records are 12 bytes)
and one stack word = a target count N (`RET 4`). `XrefsTo 0x6100b0` measured on
2026-12-19 lists three call sites: `0x610834` inside the nine-byte thunk
`stpl_list_grow_thunk_b`, `0x610b8f` inside `stpl_list_ctor_b` after a `PUSH 4`,
and `0x6109aa` inside `ignorelist_rehash` (FUN_006108d0), which grows the record
array to twice its size. Line 23 of [ignorelist-rehash.md](ignorelist-rehash.md)
already records this function's twin: the same 97 instructions as `FUN_0060f9d0`
with three call targets moved, so the reading below is a transcription, with this
doc carrying the _b instance. Its callee set is FUN_0060e300 (a stride picker),
FUN_0060f720 (the array resize) and FUN_0060ecb0 (`stpl_list_unlink_all`, the
second instantiation, per chat-ignorelist.md line 293); no d2d counterpart exists
yet, so the reading stays mechanical.

## The disassembly (0x6100b0..0x6101a4)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x6100b0..0x6100bf | prologue, `MOV EDI,ECX`, `MOV EAX,[EDI+4]`, `CMP EBX,EAX` / `JBE 0x61013c` | the count is read into EAX and compared with N: an N at or below the count leaves through 0x61013c |
| 0x6100c3..0x6100cc | `CMP EBX,[EDI]` / `JBE 0x6100f2`, then `[EDI+0xc]` tested | a capacity check: N within capacity skips the reallocation block, and a zero stride word routes to the picker call while a stored one becomes the divisor directly |
| 0x6100ce..0x6100d6 | `PUSH EBX`, `MOV ECX,EDI`, `CALL 0x60e300`, `MOV ECX,EAX` | with N pushed and the descriptor in ECX the picker runs: its disassembly returns the low set bit of N below 21 and 0x15 at or above it, storing 0x15 over `[d+0xc]` on the latter |
| 0x6100d8..0x6100e8 | `XOR EDX,EDX`, `MOV EAX,EBX`, `DIV ECX`, rem branch | N is divided by the stride; a zero remainder pushes N itself, a nonzero one pushes the rounded-up multiple `stride - rem + N` into ESI |
| 0x6100ea..0x6100ed | `PUSH ESI`, `MOV ECX,EDI`, `CALL 0x60f720` | the resize helper takes the descriptor and the new capacity; its answer is discarded |
| 0x6100f2..0x6100f7 | `MOV EAX,[EDI+4]`, `CMP EAX,EBX`, `JNC 0x610130` | after the resize a count at or above N skips the fill, so this re-read is load-bearing for any resize that pre-advances the count |
| 0x6100f9..0x61012e | EDI+4 × 12 into EDX, loop over `[EDI+8] + k` while ESI counts down | the fill: each slot takes the dead shape `{0xDDDDDDDD, &(S+4), ~(S+4)}` — the pair is zeroed first, `&S+4` stored at `S+4`, the complement over `+8` and 0xDDDDDDDD into S |
| 0x610130..0x610139 | `MOV [EDI+4],EBX`, four pops, `MOV ESP,EBP`, `POP EBP`, `RET 4` | the shared tail stores N over the count and answers |
| 0x61013c..0x610148 | `JNC 0x610130`, then the shrink arms: `[EBP-4]` ← N, EBX × 12, ESI = base + 12N | an N equal to the count leaves through the shared tail as a no-op; only an N below it falls in here, arming the counter and aiming at slot N of the array |
| 0x61014f..0x610159 | `CALL 0x60ecb0`, `MOV EDX,[ESI+4]`, `LEA EAX,[ESI+4]`, zero-L skip | each record is drained by the FUN_0060ecb0 instantiation, then its `+4` word L is read and the pair address Q = S+4 formed; a zero L jumps past the unlink |
| 0x61015e..0x610179 | R = `[Q+4]`; signed test; negative → target = ~R, positive → target = R + (Q − `[L+4]`); `*target = L`; ECX = `[Q]`, EDX = `[Q+4]`, `[ECX+4]` = that R, pair cleared | the unlink step: a signed-negative R names its own complement, a positive one an arithmetic address built from the neighbour's `+4` word; after the write both registers take re-reads of the Q pair and `[L+4]` absorbs R before S is cleared |
| 0x610187..0x610196 | counter +1, EDX += 0xc, compare with `[EDI+4]`, jump while below | the erasures run over slots N..count−1 in index order |
| 0x610198..0x6101a4 | `MOV EAX,[EBP+8]`, `MOV [EDI+4],EAX`, pops, `RET 4` | the shrink tail reloads the original argument into EAX, stores N over the count and answers |

Three observations pin the model. First, when the stride comes from FUN_0060e300
the divisor is either the low set bit of N or 21 with N ≥ 21 stored — an N made of
its own low set bit times an odd factor divides it with a zero remainder in
the first case, so the rounding branch of the `DIV` at 0x6100dc can only fire
through a stored non-zero stride. Second, the shrink's re-read pair at 0x610172
happens after `*target = L`, and with `L` pointing into a kept region that write
can land on a word the re-read picks up; the order is load-bearing. Third, the
registers ECX, EDX and EAX survive to the `RET 4` in whatever state the last block
left them (the four pops restore only EBX/ESI/EDI), which the oracle compares per
case without claiming any caller-visible meaning.

## The oracle

`tools/emu/stpl_list_grow_b.py` replays the function under Unicorn with the three
callees scripted (0x60e300 as a picker stub, 0x60f720 and 0x60ecb0 as recorders)
and compares, per case: the exact call log, each planted memory word against an
instruction-level transcription, and the final ECX/EDX/EAX plus ESP/EBP/the four
popped registers. Eleven fixed cases carry the claims — rounded and exact-division
grows, realloc through a stored stride, both zero-stride grows including the 0x15
store, the no-op above and at zero count, uniform and mixed-link shrinks whose
links hit written words, and a shrink to zero — and `--count` adds random draws of
the same pools. Twelve planted model defects (a one-slot offset in the fill, the
dead-shape's self-pointer or complement dropped, resize rounding up vs down vs
raw, the stride store omitted, a short shrink bound, an unlink run on a zero L,
the sign branch and the formula inverted, a pair clear skipped, the final count
left stale) are each caught by the run at both the default count and `--count 1`.

The thunk oracle `tools/emu/stpl_list_grow_thunk_b.py` hooks this function's entry
as a stub, so its internal coverage is complementary rather than duplicated; it is
kept for that reason and nothing more.