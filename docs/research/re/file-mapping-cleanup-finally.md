# WIN32: File mapping SEH cleanup funclet (`FUN_00516c01`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00516c01` (56 bytes; cited in
`docs/research/re/win32.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00516c01` | `file_mapping_cleanup_finally` | 56 bytes (`0x00516c01..0x00516c38`), SEH `__finally` funclet using caller `EBP`, `EBX` (sentinel), and `EDI` (file handle), bare `RET`. Calls `GetLastError()` (IAT `0x6cc1b4`), `UnmapViewOfFile([ebp-0x24])` when `!= EBX` (IAT `0x6cc2f8`), `CloseHandle([ebp-0x28])` when `!= EBX` (IAT `0x6cc134`), `CloseHandle(EDI)` when `EDI != -1`, and restores `SetLastError(esi)` (IAT `0x6cc2e4`). Verified by `tools/emu/file_mapping_cleanup_finally.py --mutation-check` | not ported (Win32 SEH) |

## `FUN_00516c01` (`file_mapping_cleanup_finally`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00516c01..0x00516c08` | `esi = GetLastError()` | preserve thread error code |
| `0x00516c09..0x00516c30` | unmap `[ebp-0x24]`, close `[ebp-0x28]` and `edi` | release view, mapping, and file handles |
| `0x00516c31..0x00516c38` | `SetLastError(esi); ret` | restore error code and return |

## Verification

```sh
cd tools/emu
.venv/bin/python file_mapping_cleanup_finally.py --exe /path/to/game.exe --mutation-check
```
