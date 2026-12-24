# Storm BigInt: Multiply SBig by uint32 (`FUN_0052a430`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0052a430` (60 bytes; cited in
`docs/research/re/srp-sha.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052a430` | `sbig_mul_unsigned` | 60 bytes (`0x0052a430..0x0052a46b`), fastcall (`ECX` SBig `out`, `EDX` SBig `a`, stack uint32 `u`), `RET 4`, four callees (`FUN_00423950`, `sbig_from_unsigned` at `0x004238b0`, `sbig_mul` at `0x00424f10`, `sbig_delete` at `0x00424e40`). Allocates temporary SBig, loads `u`, computes `sbig_mul(out, a, tmp)`, and frees `tmp`. Verified by `tools/emu/sbig_mul_unsigned.py --mutation-check` | not ported |

## `FUN_0052a430` (`sbig_mul_unsigned`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052a430..0x0052a442` | `FUN_00423950(&tmp)` | allocate temporary SBig handle on stack |
| `0x0052a443..0x0052a44f` | `sbig_from_unsigned(tmp, [ebp+8])` | initialize temporary SBig from `u` |
| `0x0052a450..0x0052a46b` | `sbig_mul(out, a, tmp); sbig_delete(tmp); ret 4` | multiply into `out` and delete temporary |

## Verification

```sh
cd tools/emu
.venv/bin/python sbig_mul_unsigned.py --exe /path/to/game.exe --mutation-check
```
