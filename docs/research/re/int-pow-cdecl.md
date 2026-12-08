# Stack-argument integer power helper `FUN_00414260`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x414260..0x414292` with the Ghidra `Disasm` script, 2026-12-08. Three
callers measured by `XrefsTo`: `FUN_00414370`, `FUN_004144c0`, `FUN_004146f0` (all three
unnamed in names.tsv; the first builds its arguments around a decimal-digit loop). The
name below is the one the tracing agent chose.

```sh
cd tools/emu
.venv/bin/python int_pow_cdecl.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00414260` | `int_pow_cdecl` | Double base at `[EBP+8]`, signed exponent dword at `[EBP+0x10]`, plain RET (callers add 12 to ESP): computes x^\|n\| by exponentiation-by-squaring inside the x87 registers, or its reciprocal when n < 0; \|n\| via NEG so INT_MIN keeps bit 31. Callers FUN_00414370, FUN_004144c0, FUN_004146f0 (unnamed) | no counterpart found in the tree |

## The disassembly

```text
00414260  PUSH EBP
00414261  MOV EBP,ESP
00414263  MOV ECX,dword ptr [EBP + 0x10]
00414266  FLD double ptr [EBP + 0x8]
00414269  TEST ECX,ECX
0041426b  MOV EAX,ECX
0041426d  JGE 0x00414271
0041426f  NEG EAX
00414271  FLD1
00414273  FLD ST0
00414275  TEST AL,0x1
00414277  JZ 0x0041427b
00414279  FMUL ST2
0041427b  SHR EAX,0x1
0041427d  JZ 0x00414285
0041427f  FLD ST2
00414281  FMULP ST3
00414283  JMP 0x00414275
00414285  TEST ECX,ECX
00414287  FSTP ST2
00414289  JGE 0x0041428f
0041428b  FDIVRP
0041428d  POP EBP
0041428e  RET
0041428f  FSTP ST0
00414291  POP EBP
00414292  RET
```

## Relation to `FUN_00414220`

The semantics match the ECX-exponent twin of [int-pow-reciprocal.md](int-pow-reciprocal.md)
bit-for-bit: the oracle suite runs both over the same adversarial set (signed zeros,
NaN/inf bases, INT_MIN's wrap, smallest and largest doubles, underflowing reciprocal
chains) and every stored double agrees, including the extended-precision intermediates.
The internals differ — this one loads the base first and carries two 1.0s beneath it,
duplicating slots with `FLD ST2`/`FMULP ST3` instead of squaring in place — so the two
are separate functions even though one model describes both. The observable contract is
the one documented for the twin: exponentiation by squaring at extended precision,
reciprocal for negative exponents, no libm-style negative-base check.