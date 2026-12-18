# sbig_add_core — FUN_00422300 (game.exe 1.14d)

`FUN_00422300` (0x422300..0x422432, stdcall RET 8 with two SBig blocks a
and b on the stack, the destination block passed implicitly in ESI by
`sbig_add` FUN_00423790) adds a to b into the destination block
digit-wise. It is the core behind the sbig_add row in names.tsv:293 and
source-sbig-api.md:33. Other callers: `sbig_pow_2_core` FUN_00424700
(names.tsv:324, source-sbig-math.md:106), the divide core FUN_00424fb0
behind `sbig_div_long_forward` FUN_00425310 (names.tsv:336,
tools/emu/sbig_div_long_forward.py:11) and FUN_004255e0 behind the
forwarder `sbig_4255e0_forward` FUN_00425700 (names.tsv:338,
source-frontier.md:74). The blocks use the SBig layout: +0 capacity (in
dwords), +4 used count, +8 buffer pointer, +0xc grow step, +0x10
first-digit index.

```asm
prologue       carry slots [ebp-0x14] and [ebp-0x10] = 0, i = 0
loop head      carry != 0: straight to the digit step; otherwise
               A = a[+0x10] + i and B = b[+0x10] + i, and the stop
               path runs only when A >= a's count AND B >= b's count
digit step     A_in = a's digit at A when A < a's count, else 0
               (B_in the same for b); total = carry + A_in + B_in;
               digit = total mod 2^32; the carry accumulator becomes
               total >> 32 (it holds 0 or 1 here)
word gate      wd + i >= dst's count: n1 = wd + i + 1; when n1 is above
               dst's capacity, round n1 up to a multiple of the grow
               step (step 0 at +0xc first asks FUN_004210a0
               sbig_grow_step with n1) and call FUN_004216e0
               sbig_resize with that size; then FUN_0041d300 zero fill
               gets buffer + count*4 and (wd + i - count)*4 + 4; dst's
               count becomes n1
write          dst's buffer[wd + i] = digit; i = i + 1
stop path      n2 = wd + i; when n2 is above both the count and the
               capacity, the same round-up and resize run with n2 (no
               +1); dst's count becomes n2. EAX on return is the
               leftover accumulator, not a result
```

The carry accumulator is one word, and the stop test consults the
operand ranges only when it is 0. A carry produced by the last word
therefore runs one more digit pass with both operands read as 0, and
that carry lands as an extra word at index wd + n, where n is the max of
the two remainders. With at least one digit written the in-loop gate
covers the last word (dst's count becomes wd + i + 1 when the gate
fires), so the stop path's grow branch runs only for an empty operand
pair (wd above both the count and the capacity).

For a + b in the region sbig_add runs in, the written words are the
little-endian sum. The function also runs for other inputs; the oracle
pins the register-level result there as well.

## Oracle

`tools/emu/sbig_add_core.py` runs the function with a and b as the stack
arguments and the destination in ESI. Fixtures per case: a and b blocks
with seeded digit buffers, and a destination block whose buffer is seeded
with decoy words (the zero fill is hooked, so untouched words keep their
decoys). The three callees (`sbig_grow_step` FUN_004210a0, names.tsv:238;
`sbig_resize` FUN_004216e0, names.tsv:259; FUN_0041d300 zero fill) are
hooked as recorders; the grow step query answers a scripted value of at
least 1 (a 0 answer would fault the DIV at 0x4223a2). The observables
are the logged call list, the destination block fields and the
destination buffer words. 15 fixed cases; 15 planted model defects, each
caught by `--mutation-check` at the default count and at `--count 1`.
Trace 2026-12-18.