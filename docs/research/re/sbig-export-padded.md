# Padded big-integer binary export (`FUN_0052a2a0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0052a2a0` (49 bytes; cited in `docs/research/re/srp-client-start.md`, `docs/research/re/srp-sha.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052a2a0` | `sbig_export_padded` | 49 bytes (`0x0052a2a0..0x0052a2d0`), `__fastcall` (`ECX` = big integer, `EDX` = output buffer, stack `n`), `RET 4`, two callees (`FUN_00423b30`, `FUN_0041d300`). Calls `FUN_00423b30(num, out, n, &written)`; if unsigned `written < n`, calls `FUN_0041d300(out + written, n - written)` to zero-fill the tail; returns `written`. Verified by `tools/emu/sbig_export_padded.py --mutation-check` | not ported |

## `FUN_0052a2a0` (`sbig_export_padded`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052a2a0..0x0052a2b5` | `FUN_00423b30(ECX, EDX, n, &[ebp+8])` | export bytes and write count to `[ebp+8]` |
| `0x0052a2b6..0x0052a2d0` | if `[ebp+8] < n` call `FUN_0041d300(out + written, n - written)`; return `[ebp+8]` (`RET 4`) | zero-pad tail and return bytes written |

## Verification

```sh
cd tools/emu
.venv/bin/python sbig_export_padded.py --exe /path/to/game.exe --mutation-check
```
