# SRP: Unsigned wrapper for `sbig_sub` (`FUN_0052a3d0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0052a3d0` (60 bytes; cited in
`docs/research/re/srp-sha.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052a3d0` | `sbig_sub_unsigned` | 60 bytes (`0x0052a3d0..0x0052a40b`), `__fastcall void(ECX=dst, EDX=lhs, uint32 rhs)`, `RET 4`, four callees (`FUN_00423950`, `sbig_from_unsigned`, `sbig_sub`, `sbig_delete`). Allocates a temporary big-integer handle via `FUN_00423950(&tmp)`, initializes it with `sbig_from_unsigned(tmp, rhs)`, calls `sbig_sub(dst, lhs, tmp)`, and frees `tmp` via `sbig_delete(tmp)`. Verified by `tools/emu/sbig_sub_unsigned.py --mutation-check` | not ported |

## `FUN_0052a3d0` (`sbig_sub_unsigned`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052a3d0..0x0052a3e2` | `FUN_00423950(&tmp)` | allocate temporary `SBigData` handle |
| `0x0052a3e3..0x0052a3ef` | `sbig_from_unsigned(tmp, rhs)` | convert 32-bit unsigned `rhs` |
| `0x0052a3f0..0x0052a3fa` | `sbig_sub(dst, lhs, tmp)` | execute big-integer operation |
| `0x0052a3fb..0x0052a40b` | `sbig_delete(tmp); ret 4` | release temporary handle |

## Verification

```sh
cd tools/emu
.venv/bin/python sbig_sub_unsigned.py --exe /path/to/game.exe --mutation-check
```
