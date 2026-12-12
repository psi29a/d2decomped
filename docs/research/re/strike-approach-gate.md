# FUN_005aeb60 — `strike_approach_gate`

TODO.md (T346) counts 0 callers and 9 internal calls, and XrefsTo for 0x5aeb60 finds a single
reference: the data xref at 0x73c794, among the srvdofunc-family handler table around 0x73c768
(the pSrvDoFunc base named in missiles.md). No code jump into the function was found by the scan;
it is reached through that table. Param1 arrives in ECX and is not dereferenced here — it only
travels to the callees; param2 (the mover's record) arrives in EDX. The frame restores ESP from
EBP on the way out, so a stray word left above the argument area harms nothing.

## The disassembly (0x5aeb60..0x5aec9e)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x5aeb6a..0x5aeb94 | ESI = EDX, null test; `[ESI+4]` signed vs 0 and vs the count at `[[DAT_00744304]+0xb6c]`; entry = `[[DAT_00744304]+0xb64] + idx*0x1a4`, must be non-zero | the index gate; each failure path falls through to EAX = 2 with no calls made |
| 0x5aeba1..0x5aebae | PUSH EDI / ESI / ECX, `CALL FUN_00553540`; then ECX/EDX reloads and `CALL FUN_00552fd0` | the target lookup takes (param1, param2) — the callee's `ret 8` consumes the last two pushed words and leaves the EDI word for the frame epilogue; the pass-through runs right after with EDX = param2 and its result stays in EAX |
| 0x5aebb5..0x5aebcf | first target non-null → continue; else fallback non-null → PUSH the fallback, reload param1, `CALL FUN_00553540` a second time on (param1, fallback); still null → final call sequence | the retry passes the fallback result in the second stack slot, so the recorded call tuple carries it |
| 0x5aebd5..0x5aebf2 | `[entry+0x38]` when signed > 0 else 5; PUSH param2, `CALL FUN_0064a380`; CDQ / IDIV; remainder non-zero → final sequence | the roll gate: the word from the record helper must divide by the entry's divisor with zero remainder (IDIV truncates toward zero) |
| 0x5aebf8..0x5aec02 | PUSH EDI / ESI, `CALL FUN_006416d0`; result compared signed against `[entry+0x3c]`, greater → final sequence | the range gate: distance from param2 to the target must stay ≤ the entry's limit (both signed) |
| 0x5aec08..0x5aec28 | four fastcall getter calls with ECX = param2, param2, target, target (`FUN_0045adf0` for x, `FUN_0045ae20` for y), results kept in EBP locals | mover and target coordinates, each fetched through the x/y getters; step comes from `[entry+0x40]`, forced to 1 when signed < 1 |
| 0x5aec3d..0x5aec63 | two CMP/JG/JGE/NEG arms: x delta = ±step by target.x vs mover.x, else 0; same shape for y | the deltas compare signed and land as +step / −step / 0 |
| 0x5aec65..0x5aec7d | tail re-fetches: gy(param2) then gx(param2); each result gets its delta added before being pushed; `CALL FUN_00648ad0(route, x'+xd, y'+yd)` with route = `[param2+0x2c]` (three words, `ret 0xc`) | the move target is built from the freshly re-fetched mover coordinates, not the earlier ones |
| 0x5aec82..0x5aec9e | PUSH 0 / ESI / route, `CALL FUN_00649970`; then ECX/EDX reloads and `CALL FUN_005ae1f0` — the srvdofunc-1 frame step; its result is EAX at return | `d2d_internal_move_route(route, param2, 0)`, then the frame step whose answer becomes this function's return value |

The gates answer 2 through one shared exit; only the pass-through path reaches the move
sequence and returns whatever FUN_005ae1f0 gave.

## The oracle

`tools/emu/strike_approach_gate.py --exe game.exe [--mutation-check] [--count N]`. Nine callees
are hooked with return queues (t3540 takes two stack words including the stray one above,
fd0 / gx / gy are register calls, roll takes one word, dist two, rset and move three; frame is a
plain fastcall whose queued answer becomes the function's EAX). A unit record, the entry row and
the global table at 0x744304 are written in emu memory, then the real function runs. The recorded
call tuples — in order, with their stack words or ECX/EDX for the register calls — plus the final
EAX are compared against a Python simulation consuming private copies of the same queues; any
control-flow divergence mismatches a tuple, the trace length, or EAX, and an unexpected flow
exhausts a queue.

Eighteen fixed shapes cover the arms: null record; negative index; index past the count; zero
entry pointer; target found on the first lookup (the fallback result is consumed but unused);
fallback flows in and the retry hits; retry returns null; the fallback itself is null so no
second lookup happens; roll remainder non-zero; a negative divisor falling back to 5, failing and
passing it; distance one over the limit; exactly at the limit (signed); a negative signed limit
with a negative distance inside; step 0 and a negative step clamping to 1; target left of and
above the mover; equal coordinates giving no delta. A seeded sweep fills up to --count (default
20).

Mutants claimed: a range gate that also exits on equality, a roll gate that ignores the
remainder, an index test that rejects zero as well, a flipped x-axis comparison, and a y delta
that negates on equality. Each is caught against the real run on the default sweep;
`--mutation-check` prints which case catches it.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005aeb60` | `strike_approach_gate` | pSrvDoFunc handler (data ref 0x73c794, no direct caller found): index gate on `[unit+4]` against a count at `[[DAT_00744304]+0xb6c]` with entry = base + idx*0x1a4; target from FUN_00553540(unit-ish, param2) with an unconditional FUN_00552fd0 pass-through retry on a miss; record word from FUN_0064a380 must divide the entry divisor (else 5) exactly; FUN_006416d0 distance signed within `[entry+0x3c]`; then clamped step deltas move freshly re-fetched mover coordinates through FUN_00648ad0 and d2d_internal_move_route(route, unit, 0); the FUN_005ae1f0 frame-step answer is returned; gates answer 2. tools/emu/strike_approach_gate.py | no counterpart found in the tree |