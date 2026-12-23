# SRP: Unsigned wrapper for `sbig_div` (`FUN_0052a470`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0052a470` (60 bytes; cited in
`docs/research/re/srp-sha.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052a470` | `sbig_div_unsigned` | 60 bytes (`0x0052a470..0x0052a4ab`), `__fastcall void(ECX=dst, EDX=lhs, uint32 rhs)`, `RET 4`, four callees (`FUN_00423950`, `sbig_from_unsigned`, `sbig_div`, `sbig_delete`). Allocates a temporary big-integer handle via `FUN_00423950(&tmp)`, initializes it with `sbig_from_unsigned(tmp, rhs)`, calls `sbig_div(dst, lhs, tmp)`, and frees `tmp` via `sbig_delete(tmp)`. Verified by `tools/emu/sbig_div_unsigned.py --mutation-check` | not ported |

## `FUN_0052a470` (`sbig_div_unsigned`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052a470..0x0052a482` | `FUN_00423950(&tmp)` | allocate temporary `SBigData` handle |
| `0x0052a483..0x0052a48f` | `sbig_from_unsigned(tmp, rhs)` | convert 32-bit unsigned `rhs` |
| `0x0052a490..0x0052a49a` | `sbig_div(dst, lhs, tmp)` | execute big-integer operation |
| `0x0052a49b..0x0052a4ab` | `sbig_delete(tmp); ret 4` | release temporary handle |

## Verification

```sh
cd tools/emu
.venv/bin/python sbig_div_unsigned.py --exe /path/to/game.exe --mutation-check
```
