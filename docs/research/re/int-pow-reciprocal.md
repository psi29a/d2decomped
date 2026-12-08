# Integer power helper `FUN_00414220`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x414220..0x41424f` with the Ghidra `Disasm` script and cross-checked
byte-for-byte against `objdump -d`, 2026-12-08. `XrefsTo 0x414220` found no caller
(measured 2026-12-08), so the exe has no static path into it; the name below is the one
the tracing agent chose. No double integer-power counterpart was found in the tree.

```sh
cd tools/emu
.venv/bin/python int_pow_reciprocal.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00414220` | `int_pow_reciprocal` | One double base on the stack, cleaned with `ret 8`; ECX a signed exponent. Computes x^\|n\| by exponentiation-by-squaring entirely inside the x87 registers (no rounding back to double between steps), or the reciprocal of it when n < 0. \|n\| comes from `NEG EAX` after `TEST ECX,ECX`, so INT_MIN keeps bit 31 set and runs 31 squarings. XrefsTo: 0 (measured 2026-12-08) | no counterpart found in the tree |

## The disassembly

```text
00414220  PUSH EBP
00414221  MOV EBP,ESP
00414223  TEST ECX,ECX
00414225  MOV EAX,ECX
00414227  JGE 0x0041422b
00414229  NEG EAX
0041422b  FLD1
0041422d  FLD ST0
0041422f  FLD double ptr [EBP + 0x8]
00414232  TEST AL,0x1
00414234  JZ 0x00414238
00414236  FMUL ST1
00414238  SHR EAX,0x1
0041423a  JZ 0x00414240
0041423c  FMUL ST0
0041423e  JMP 0x00414232
00414240  TEST ECX,ECX
00414242  FSTP ST0
00414244  JGE 0x0041424c
00414246  FDIVP
00414248  POP EBP
00414249  RET 0x8
0041424c  FSTP ST1
0041424e  POP EBP
0041424f  RET 0x8
```

## What it computes

A leaf, cdecl-style frame with one double argument at `[EBP+8]` and the exponent in ECX.
The loop walks the bits of `|n|` from the bottom: on a set bit it multiplies the running
result by the current base, then (while bits remain) squares the base for the next level.
Every intermediate stays in an x87 register at extended precision, so the stored double
differs from a plain `pow(x, n)` whenever associativity or the extra mantissa bits matter;
the oracle reproduces that bit-for-bit with exact rational arithmetic clamped at the
extended limits. For negative exponents the two `FSTP`s discard the top slot and `FDIVP`
leaves the reciprocal; one that flushed to zero mid-chain stores as +/-inf by sign (for
example x = 0.5 with n = INT_MIN underflows the base and returns +inf). The base is never
inspected: NaN propagates unless n = 0, which returns
1.0 without touching it; negative bases keep their parity sign because plain multiplication
carries it. A negative-base check like libm `pow`'s does not exist here.