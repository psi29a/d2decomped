# sbig_sub_core — FUN_00423100 (game.exe 1.14d)

`FUN_00423100` (0x423100..0x423247, stdcall RET 8 with two SBig blocks a
and b on the stack, the destination block passed implicitly in ESI by
`sbig_sub` FUN_00423ac0) subtracts b from a into the destination block
digit-wise. It is the core behind the sbig_sub row in names.tsv:290 and
source-sbig-api.md:50. The blocks use the SBig layout: +0 capacity (in
dwords), +4 used count, +8 buffer pointer, +0xc grow step, +0x10
first-digit index.

```asm
prologue       L1 = [ebp-0x14] = 0, L2 = [ebp-0x10] = 0, i = 0
loop head      A = a[+0x10] + i, B = b[+0x10] + i
               A >= a's count AND B >= b's count: stop path
               A_in = a's digit at A when A < a's count, else 0
               (B_in the same for b)
               diff = A_in - B_in (mod 2^32); borrow = A_in < B_in
               lo = L1 + diff (mod 2^32); carry = the overflow of
               that add; hi = L2 - borrow + carry (mod 2^32)
               rotate: L1 <- hi; L2 <- 0xFFFFFFFF when hi has its top
               bit set, else 0 (the JA at 0x42317d reads the flags left
               by XOR EAX,EAX and is dead; the live test is
               CMP EDX,0x80000000 / JC)
word gate      wd + i >= dst's count: n1 = wd + i + 1; when n1 is above
               dst's capacity, round n1 up to a multiple of the grow
               step (step 0 at +0xc first asks FUN_004210a0
               sbig_grow_step with n1) and call FUN_004216e0
               sbig_resize with that size; then FUN_0041d300 zero fill
               gets buffer + count*4 and (wd + i - count)*4 + 4; dst's
               count becomes n1
write          dst's buffer[wd + i] = lo; i = i + 1
stop path      n2 = wd + i; when n2 is above both the count and the
               capacity, the same round-up and resize run with n2 (no
               +1); dst's count becomes n2 unconditionally. EAX on
               return is the leftover accumulator, not a result
```

A digit is skipped only when both operands ran out, so the iteration
count is max(a-remainder, b-remainder, 0) and the exhausted operand's
missing digits read as 0. When at least one digit is written, the
in-loop gate (`wd + i >= count`) may fire on the last word: when it
does, dst's count becomes wd + i + 1; when it does not (count already
above wd + i, e.g. count 10 with wd 0 and one digit written), the count
already covers the word. The stop path then sets dst's count to
wd + i unconditionally, and its grow branch runs only for an empty
operand pair (wd above both the count and the capacity).

For a >= b, the region sbig_sub runs in, the written words are the
little-endian difference a - b. The function also runs for other inputs;
the oracle pins the register-level result there as well.

## Oracle

`tools/emu/sbig_sub_core.py` runs the function with a and b as the stack
arguments and the destination in ESI. Fixtures per case: a and b blocks
with seeded digit buffers, and a destination block whose buffer is seeded
with decoy words (the zero fill is hooked, so untouched words keep their
decoys). The three callees (FUN_004210a0, FUN_004216e0, FUN_0041d300)
are hooked as recorders; the grow step query answers a scripted value of
at least 1 (a 0 answer would fault the DIV at 0x4231b7). The observables
are the logged call list, the destination block fields and the
destination buffer words. 16 fixed cases; 15 planted model defects, each
caught by `--mutation-check` at the default count and at `--count 1`.
Trace 2026-12-16.