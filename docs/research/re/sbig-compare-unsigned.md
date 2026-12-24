# Storm BigInt: Compare SBig with uint32 (`FUN_0052a2f0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0052a2f0` (58 bytes; cited in
`docs/research/re/srp-sha.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052a2f0` | `sbig_compare_unsigned` | 58 bytes (`0x0052a2f0..0x0052a329`), fastcall (`ECX` SBig `a`, `EDX` uint32 `u`), plain `RET`, four callees (`FUN_00423950`, `sbig_from_unsigned` at `0x004238b0`, `sbig_compare_jump` at `0x00421530`, `sbig_delete` at `0x00424e40`). Allocates a temporary SBig, loads `u` into it, compares `(a, tmp)`, frees `tmp`, and returns the comparison result. Verified by `tools/emu/sbig_compare_unsigned.py --mutation-check` | not ported |

## `FUN_0052a2f0` (`sbig_compare_unsigned`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052a2f0..0x0052a302` | `FUN_00423950(&tmp)` | allocate temporary SBig handle on stack |
| `0x0052a303..0x0052a30c` | `sbig_from_unsigned(tmp, u)` | initialize temporary SBig from `EDX` |
| `0x0052a30d..0x0052a329` | `esi = sbig_compare_jump(a, tmp); sbig_delete(tmp); return esi` | compare, free temporary, return comparison result |

## Verification

```sh
cd tools/emu
.venv/bin/python sbig_compare_unsigned.py --exe /path/to/game.exe --mutation-check
```
