# Oracle scope — when a CRT or import call excludes an item

The standing rule for the tracing batches ("skip an item that touches the CRT
or calls an import") is too wide. A fatal call that sits behind the assert
trio (`FUN_00408090` line, `FUN_00408a60` report) and the `d2d_crt_exit`
wrapper `0x681e09` is not on the path an oracle walks: the oracle picks the
inputs, the guard refuses them only on a diagnosed shape, and the run can
prove the address is not reached.

## The rule

Exclude an item only when a CRT-band call (`0x681000..0x6b0000`) or an
indirect call through an IAT slot inside the function is reachable from its
entry along a path the oracle can traverse. Accept an item whose only such
contact is the exit wrapper when these hold:

1. Each case traps `0x681e09` and the run fails if the trap is hit, so "the
   arm is not entered" is asserted, not assumed.
2. The guard that leads there is an input or computed-invariant check that a
   plausible entry does not trip: a kind/tag check on the argument, a null
   check, or a post-computation bound (the kind-7 gate in
   [control-label-record-add.md](control-label-record-add.md), the null guard
   in [iso-box-outline-draw.md](iso-box-outline-draw.md), the non-positive
   span in [rect-clip-to-screen.md](rect-clip-to-screen.md)).
3. The model also computes when the guard *would* fire, so the case generator
   can keep each case on the normal side instead of relying on luck.

Anything else on the ordinary path still excludes the item: `_memset`
(`0x681ef0`), `_memmove` (`0x683840`), `__allmul` (`0x684c60`), the
case-folding and divide helpers, `vsprintf` and the other IAT slots, and the
critical-section imports. A callee the oracle replaces with a stand-in does
not count, whatever it does inside.

## Measuring the function first

Three mis-attributions in the 2026-12-10 skips came from reading past the
function's own bytes:

- `FUN_00507b30` (T358) was skipped for a `_memset` at 0x507cc4, which is
  inside `FUN_00507ca0` (the next function, at 0x507ca0); `FUN_00507b30`
  ends with `RET` at 0x507c9e and `INT3` after it.
- `FUN_004fe7c0` (T374) was skipped for the abort trio at 0x4fea02, which is
  inside `FUN_004fe9f0`; the T374 body ends at 0x4fe9e3.
- `FUN_004fd1f0` (T350) cited "again near 0x4fd49d", past its own end; its
  first `_memset` at 0x4fd27b is enough to exclude it, so the entry stands.

An out-of-line fatal block after the last `RET` is still part of the
function when a conditional jump inside the body targets it: `FUN_00552000`
(T345) reaches its block at 0x55211f from the `JE` at 0x5520c3, and
`FUN_004e5e90` (T372) reaches 0x4e6079 from the `JNE` at 0x4e5fd2. Those
blocks carry the exit wrapper and are exactly the case this rule accepts.

The check: take the size from `build/gaps/functions.tsv`, find the last `RET`,
and only attribute a call site to the function when it lies before that
`RET` or behind a branch the body takes.
