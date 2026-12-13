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
