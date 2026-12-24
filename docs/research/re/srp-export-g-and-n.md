# SRP generator and modulus export (`FUN_00528550`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00528550` (68 bytes; cited in `docs/research/re/srp-sha.md`, `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00528550` | `srp_export_g_and_n` | 68 bytes (`0x00528550..0x00528591`), `__thiscall` (`ECX` = `&context`, `g_len_out`, `g_out`, `n_len_out`, `n_out`), `RET 0x10`. Returns `0` if `[ctx] == 0`; otherwise exports `[ctx+4]` (`g`) and `[ctx+8]` (`N`) with max length `0x20` via `FUN_0052a2a0`, writes their byte lengths to `*g_len_out` and `*n_len_out`, and returns `1`. Verified by `tools/emu/srp_export_g_and_n.py --mutation-check` | not ported |

## `FUN_00528550` (`srp_export_g_and_n`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00528550..0x00528563` | `eax = [ecx]`; if `[eax] == 0` return `0` | fail if SRP context is uninitialized |
| `0x00528564..0x00528578` | `FUN_0052a2a0([ctx+4], g_out, 0x20)` -> `*g_len_out` | export generator `g` |
| `0x00528579..0x00528591` | `FUN_0052a2a0([ctx+8], n_out, 0x20)` -> `*n_len_out`; return `1` | export modulus `N` and succeed |

## Verification

```sh
cd tools/emu
.venv/bin/python srp_export_g_and_n.py --exe /path/to/game.exe --mutation-check
```
