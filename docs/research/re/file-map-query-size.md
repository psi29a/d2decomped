# SOURCE: File-map required-size probe (`FUN_00516c40`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00516c40` (57 bytes; cited in
`docs/research/re/stubs.md`, adjacent to `file_map_wrapper` at `0x00516c80`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00516c40` | `file_map_query_size` | 57 bytes (`0x00516c40..0x00516c78`), custom register convention (`ECX` forwarded, no stack args), `RET`, one callee (`FUN_00516ac0`) plus Win32 `GetLastError` (`0x6cc1b4`) and `SetLastError` (`0x6cc2e4`). Zero-initializes a local dword, passes its address in `EDX` and `0` on the stack to `FUN_00516ac0`. If `FUN_00516ac0` returns `0` and `GetLastError() == 0x7a` (`ERROR_INSUFFICIENT_BUFFER`), calls `SetLastError(0)` and returns the local dword; otherwise returns `0`. Verified by `tools/emu/file_map_query_size.py --mutation-check` | not ported |

## `FUN_00516c40` (`file_map_query_size`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00516c40..0x00516c58` | `[ebp-4] = 0`; `FUN_00516ac0(ecx, &local, 0)`; branch if non-zero | probe helper with null buffer |
| `0x00516c59..0x00516c72` | `GetLastError() == 0x7a` -> `SetLastError(0)`; return `[ebp-4]` | return required size on insufficient-buffer error |
| `0x00516c73..0x00516c78` | `xor eax, eax; ret` | return `0` on success or other errors |

## Verification

```sh
cd tools/emu
.venv/bin/python file_map_query_size.py --exe /path/to/game.exe --mutation-check
```
