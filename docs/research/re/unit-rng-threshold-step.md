# FUN_005b14e0 — `unit_rng_threshold_step`

A threshold step over one unit's 64-bit RNG pair (words at +0x20 and +0x24, layout per
structs.tsv) gated on a record counter. It is cdecl with one stack argument, returns the
last callee's EAX and cleans 4 bytes of stack. XrefsTo for the entry came back empty
(measured 2026-12-10): no recorded call site and no data or table reference to this address.

The arguments: EDI is taken from [ebp+8] as record A, EAX = [A+8] (a value later called
v8), EBX = signed word at [A+0x14] (the counter, x), ESI carries in the caller's EDX
(the unit) and ECX is saved to [ebp-4]. The function returns 0x5b14e0..0x5b15cc.

## The disassembly (0x5b14e0..0x5b15c9)

| Address  | Instruction                                        | Role                                             |
|----------|----------------------------------------------------|--------------------------------------------------|
| 0x5b14f5 | `MOV ECX,ESI` then `CALL FUN_005dd2b0`             | predicate on the unit; it reads no arguments      |
| 0x5b14f7 | `MOV [ebp+8],EAX`                                  | stores v8 over A; dead from the callee's view     |
| 0x5b1501 | `JNZ 0x5b15a7`, `CMP EBX,4` / `JL 0x5b15a7`        | reset gate: predicate nonzero or x < 4 signed    |
| 0x5b1515 | `CMP EBX,0xa` / `JLE`, `CMP [EDI+0x14],EAX` / `JNZ` | flag path needs x > 10 signed and the word at 0  |
| 0x5b152e | `CALL FUN_005df530(v8, 0xc)`                       | flag setter; leaves its EAX as the result        |
| 0x5b1544 | `MUL 0x6ac690c5`, `ADD`, `ADC`                     | u = (lo * multiplier + hi) mod 2^64              |
| 0x5b155d | `CMP EDX,0x4d` / `JNC 0x5b1574`                    | low byte < 0x4d takes the side-effect path        |
| 0x5b1566 | `CALL FUN_005de200(4)`                             | side fx, no finalize after it                     |
| 0x5b1579 | second `MUL` on the fresh halves                   | u2 = (lo' * multiplier + hi') mod 2^64           |
| 0x5b158f | `MOV [EDI+0x14],EBX`                               | clears the word when u2's low byte < 0x1a         |
| 0x5b1599 | `CALL FUN_005de080(10)`                            | finalize on the second-block path                 |
| 0x5b15b3 | `CALL FUN_005b0e00(*A, 0)`                         | reset helper with ecx = saved ECX, edx = unit    |
| 0x5b15be | `CALL FUN_005de080(10)`                            | finalize shared by the reset and second paths     |

On the reset path the pair of pushes is (*A, 0), so arg 1 is A's first word. Each callee
that reads ECX gets it reloaded from [ebp-4] (the saved incoming ECX) except the
predicate, which runs right after `MOV ECX,ESI` and so sees the unit pointer; EDX carries the unit
on each path. None of the five callees has a names.tsv entry yet.

The multiplier 0x6ac690c5 is the one documented for this LCG shape in act1-end.md; here
it advances the unit pair and the two threshold bytes (0x4d, then 0x1a) choose between a
side effect, a flag set or the finalize call.

## The oracle

`tools/emu/unit_rng_threshold_step.py` hooks the predicate, reset helper, finalize, side
fx and flag setter with synthetic returns, drives random counters and RNG pairs, and
checks each call tuple plus the returned dword against the model; it then reads back the
RNG words and the word at (*A)+0x14 and compares them to the same arithmetic. Mutants
`predicate_zero_ignored`, `counter_low_edge_open`, `flag_path_at_ge_10`,
`threshold_a_inclusive`, `flag_clear_kept`, `reset_args_swapped`, `finalize_arg_wrong`
and `side_fx_gone` are each caught at the default count and at `--count 1`. The counter
gates use signed comparisons, so −1 still enters the accumulator branch.