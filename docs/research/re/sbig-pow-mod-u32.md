# SBig modular exponentiation by u32 (`FUN_0052a5b0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0052a5b0` (64 bytes; cited in `docs/research/re/srp-sha.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052a5b0` | `sbig_pow_mod_u32` | 64 bytes (`0x0052a5b0..0x0052a5ef`), `__fastcall` (`ECX = out`, `EDX = base`, stack `(u, mod)`, `ret 8`). Allocates a temporary `SBig` handle via `FUN_00423950(&tmp)`, initializes it from unsigned 32-bit `u` via `sbig_from_unsigned` (`FUN_004238b0`), computes `out = base^tmp mod mod` via `FUN_00425330(out, base, tmp, mod)`, and frees `tmp` via `sbig_delete` (`FUN_00424e40`). Verified by `tools/emu/sbig_pow_mod_u32.py --mutation-check` | not ported |

## `FUN_0052a5b0` (`sbig_pow_mod_u32`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052a5b0..0x0052a5c2` | `esi = edx`, `edi = ecx`; `call FUN_00423950(&tmp)` | save `base`/`out` and allocate temporary bignum |
| `0x0052a5c3..0x0052a5cf` | `call FUN_004238b0(tmp, [ebp+8])` | load unsigned 32-bit exponent `u` into `tmp` |
| `0x0052a5d0..0x0052a5ef` | `call FUN_00425330(out, base, tmp, [ebp+0xc])`; `call FUN_00424e40(tmp)`; `ret 8` | run modular exponentiation and delete temporary |

## Verification

```sh
cd tools/emu
.venv/bin/python sbig_pow_mod_u32.py --exe /path/to/game.exe --mutation-check
```
