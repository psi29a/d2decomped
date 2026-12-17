# SOURCE: SBig arithmetic wrappers — game.exe 1.14d

`SOURCE` rows (Storm's big numbers, statically linked) of
`build/gaps/functions.tsv` that were `untouched` on 2026-11-24: stdcall
wrappers after the cited `sbig_delete` (`FUN_00424e40`) of
[source-frontier.md](source-frontier.md). Each takes numbers made by
`SBigNew` (`FUN_00423950`); the first is the result, and its temporaries'
pool (`+0x14`, top `+0x154`) serves the internal routine. Read from the
disassembly; each row is run by `tools/emu/sbig_math.py` (its `gaps-runs`
line) on random values up to 320 bits against Python's integers, with
`--mutation-check`, except the power rows, which are checked by their own oracles
(`sbig_pow.py`, `sbig_pow_2.py`) with the core hooked (forwarding only). Re-check with `tools/ghidra/fn.py
<address>`. The
**d2d** column is as in [game-frontier.md](game-frontier.md): d2d has no
SRP or Warden big numbers, so no row has a counterpart.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00424e70` | `sbig_div` | dst, a, b (`RET 0xc`): takes a pool temporary (top + 1), `EAX` = a, `FUN_00423dc0(dst, temporary, b, pool)`, gives it back; dst = a ÷ b, rounded down (run for b ≠ 0) | no counterpart (as `sbig_pow_mod`) |
| `FUN_00424eb0` | `sbig_gcd` | dst, a, b (`RET 0xc`): `EDI` = dst, `EAX` = b, `FUN_00424180(a, pool)`; dst = gcd(a, b), gcd(a, 0) = a | no counterpart (as `sbig_pow_mod`) |
| `FUN_00424ed0` | `sbig_mod` | dst, a, b (`RET 0xc`): as `sbig_div` with the two outputs swapped, `FUN_00423dc0(temporary, dst, b, pool)`; dst = a mod b (run for b ≠ 0) | no counterpart (as `sbig_pow_mod`) |
| `FUN_00424f10` | `sbig_mul` | dst, a, b (`RET 0xc`): `FUN_004242c0(dst, a, b, pool)`; dst = a × b | no counterpart (as `sbig_pow_mod`) |
| `FUN_00424f30` | `sbig_mul_mod` | dst, a, b, c (`RET 0x10`): `ESI` = pool, `EDX` = b, `FUN_004245f0(dst, a, c)`; dst = a × b mod c (run for c ≠ 0) | no counterpart (as `sbig_pow_mod`) |
| `FUN_00424f50` | `sbig_pow` | dst, a, b (`RET 0xc`): `EBX` = pool (dst + 0x14), `FUN_00424640(dst, a, b)`; dst = a ** b, exponentiation by squaring. Run: `cd tools/emu && .venv/bin/python sbig_pow.py --exe /path/to/game.exe --mutation-check` (core hooked, forwarding only) | no counterpart (as `sbig_pow_mod`) |
| `FUN_00424f70` | `sbig_pow_2` | dst, a, b (`RET 0xc`): pool = dst + 0x14 as the fourth stack arg, `FUN_00424700(dst, a, b, pool)`; dst = a ** b, exponentiation by squaring. Run: `cd tools/emu && .venv/bin/python sbig_pow_2.py --exe /path/to/game.exe --mutation-check` (core hooked, forwarding only) | no counterpart (as `sbig_pow_mod`) |
| `FUN_00424f90` | `sbig_square` | dst, a (`RET 8`): `FUN_00424b00(dst, a, pool)`; dst = a² | no counterpart (as `sbig_pow_mod`) |

## Core of `sbig_mul`: `FUN_004242c0` (`sbig_mul_core`)

The wrapper row above calls this core, and so do the cores of `sbig_mul_mod`
(`FUN_004245f0`), `sbig_pow` (`FUN_00424640`, at two sites), `sbig_pow_2`
(`FUN_00424700`) and the divide forwarder `FUN_00424fb0`. It has its own
oracle: `tools/emu/sbig_mul_core.py` (its `gaps-runs` line cites it). Four
stack arguments dst, a, b, pool with `RET 0x10`; the pool is the scratch area
embedded in the result number (number + `0x14`, slot counter at + `0x140`,
slots of `0x14` bytes).

When dst aliases a or b the core takes one slot from the pool's counter top,
multiplies into that temporary and copies the digits back through
`sbig_set_digits` (`FUN_004215c0`), taking + `0xc` and + `0x10` from the
temporary and putting the counter back at `004245df`; with two different
numbers it multiplies dst in place and leaves the counter alone. A temporary
whose first index + `0x10` sits above both its used count + `4` and its
capacity + `0` goes through the resize prologue at `004242f4` (the grow step
of `sbig_grow_step` `FUN_004210a0`, then `sbig_resize` `FUN_004216e0`, the
size rounded up to a multiple of the step) before the digits are walked.

The product itself is the schoolbook one: for each digit i of a, read with
`sbig_digit` (`FUN_004212d0`), the inner loop runs k over the digits of b and
folds the 64-bit product into the running digit at position first + i + k,
reading the digit already there and adding it with a 64-bit carry chain, and
grows dst through `sbig_resize` plus the zero-fill of `FUN_0041d300` whenever
the position reaches past + `4`. After each row the row's carry is stored one
position past the row's last one, and the next row absorbs it as the digit
already there; at the end the used count of dst is its first index plus the
digit counts of a and b.

The oracle runs the core over real numbers built by `SBigNew`/`SBigFromBinary`,
with dst apart from both operands or aliased to one of them, over pool
counters of 0 to 3 and over dirty pool slots (a first index above the used
count and the capacity), and compares the digits read back with Python's
a × b, the counter at its entry value, the used count at the first index plus
the two digit counts, the first index (0, or 5 on a dirty slot) and the
capacity at least the used count; `--mutation-check` plants defects in the
model and in those expectations, such as adding a to the product, keeping it
one digit high or low, losing the counter restore, shortening the used count
by one or clearing a dirty slot's first index, and requires each to be caught.

## Core of `sbig_mul_mod`: `FUN_004245f0` (`sbig_mul_mod_core`)

The wrapper row above calls this core, which has its own oracle:
`tools/emu/sbig_mul_mod_core.py` (its `gaps-runs` line cites it). It is called
with `ESI` pointing at the result number's embedded scratch pool (number
+ `0x14`, slot counter at + `0x154`), `EDX` carrying b, and the stack
arguments dst, a, c in that order; it returns normally (`RET 0xc`). The body
takes one temporary from the pool's top of the counter, calls the multiply
core `FUN_004242c0(temporary, a, b, pool)` for a × b, then calls the divide
core `FUN_00423dc0(temporary, dst, c, pool)`, giving dst the remainder and
the quotient back to the temporary, and restores the counter to its entry
value. Each random case up to 320 bits (moduli non-zero) compares dst with
Python's (a × b) mod c, requires the pool counter at its entry value after
the call, and `--mutation-check` plants model defects such as ignoring the
reduction or keeping the quotient for the remainder.

## Core of `sbig_pow_2`: `FUN_00424700` (`sbig_pow_2_core`)

The wrapper row above forwards to this core, which has its own oracle:
`tools/emu/sbig_pow_core.py` (its `gaps-runs` line cites it). The core takes four
stack arguments dst, a, b, pool and returns normally (`RET 0x10`). Numbers here are
0x14 bytes: entry count +0, used count +4, dword buffer +8, grow step +0xc, first
digit index +0x10; the pool serves slots of 0x14 bytes with its top counter at
+0x140.

The core counts b + 2 rounds (b + 3 when a temporary is taken for dst), replaces
dst by a pool temporary when it aliases a or b, replaces a by a temporary when the
two arguments are the same number, and then normalizes the base. Four reserve
blocks follow: the first two (the base and its second temporary) grow with the grow
step of `FUN_004210a0` and re-round with `FUN_004216e0`, while the two later ones
take the inline power-of-two choice. The digits of b are copied out of the eight
bytes at `0x6cff68` into the buffer at first digit index × 4, and a further eight
bytes out of `0x6cff60` land in a second temporary after a loop that may resize it
and calls `FUN_0041d300`.

The main loop runs over a's digit span, with the bound `((span << 5) + 0x1f) >> 5`,
and per digit calls the multiply core `FUN_004242c0`, the two shift helpers
`FUN_00422e70` and `FUN_00422d00` and the add helper `FUN_00422300` three times,
with one reserve block inside. It finishes with the divide core
`FUN_00423dc0(temporary, result, span, pool)`, then hands a temporary's grow step
and first index back through `FUN_004215c0` for dst and for the base and lowers the
pool top by two.

The oracle generates synthetic number headers and buffers, stubs the arithmetic
callees rather than checking exponentiation results for 320-bit operands, and
records a call-sequence and state-transcription check: each random case runs the
real core with its twelve callees hooked and compares the ordered callee log, four
header fields (count, used, step, first) and the buffer bytes of dst, of the two
unmodified arguments and of the sixteen pool slots, the pool top and the value left
in `EAX` against the model; the buffer pointer itself is not compared. The
`--mutation-check` run checks the unmutated baseline across the mutation sweep's
seed range before accepting catches, then plants defects in the model, such as
dropping an alias test, the normalizations, a reserve block or one of the two
cleanup copies, and requires each to be caught.

## Core of `sbig_square`: `FUN_00424b00` (`sbig_square_core`)

`FUN_00424f90` (`sbig_square`) and `FUN_00425150` (`sbig_pow_mod`, twice, at
`00425278` and `00425291`) call this core, which has its own oracle:
`tools/emu/sbig_square_core.py` (its `gaps-runs` line cites it). Three stack
arguments (dst, a, pool) with `RET 0xc` at `00424e3b`, `0x2ce` bytes.

With dst and a the same number the core takes one temporary from the pool
(`00424b13`: slot = `[pool+0x140]`, the temporary at `pool + slot * 0x14`,
counter + 1), squares into it and copies the digits back at `00424e0f` through
`sbig_set_digits` (FUN_004215c0), taking `[dst+0xc]` and `[dst+0x10]` from the
temporary and putting the counter back at `00424e2e`. With the two apart it
squares dst in place and the counter stays put. A temporary whose first index
`+0x10` is above both its used count `+4` and its capacity `+0` goes through
the resize prologue at `00424b37` (`sbig_grow_step` FUN_004210a0, then
`sbig_resize` FUN_004216e0) before the digits are cleared at `00424b6d`.

The product itself is the schoolbook one: for each digit i of a the inner loop
runs j over 0..i, reads `a[i]` with `sbig_digit` (FUN_004212d0) and `a[i+j]`
from the buffer directly (`00424ba6`, past the used count it reads 0), folds
the 64-bit product into the running digit with `sbig_add_carry` (FUN_00420eb0)
and grows dst through `sbig_resize` plus the zero-fill of FUN_0041d300 whenever
the position reaches past `+4`. The oracle runs the core over real numbers built
by `SBigNew`/`SBigFromBinary`, aliased and apart, over pool counters of 0 to 3
and over dirty pool slots, and compares the digits read back with Python's
a × a, the counter at its entry value, the used count at twice a's, the first
index still 0 and the capacity at least the used count; `--mutation-check`
plants defects in the model and in those expectations.
