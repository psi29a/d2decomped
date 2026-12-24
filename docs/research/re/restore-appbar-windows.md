# Restore saved appbar windows (`FUN_004f5f60`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004f5f60` (49 bytes; cited in `docs/research/re/win32.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004f5f60` | `restore_appbar_windows` | 49 bytes (`0x004f5f60..0x004f5f90`), plain `RET`. Returns immediately if `DAT_007c8cb4 == 1`; otherwise loops over 4 records of stride `0x30` at `0x007c9278..0x007c9338` and calls `ShowWindow([rec+0], [rec+0xc])` (`IAT 0x006cc4ec`) for each non-null handle. Verified by `tools/emu/restore_appbar_windows.py --mutation-check` | not ported |

## `FUN_004f5f60` (`restore_appbar_windows`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004f5f60..0x004f5f68` | `cmp DAT_007c8cb4, 1; je ret` | skip when already restored/suppressed |
| `0x004f5f69..0x004f5f90` | loop `esi = 0x7c9278; esi < 0x7c9338; esi += 0x30`; if `[esi] != 0` call `ShowWindow([esi], [esi+0xc])` | restore each non-null saved window |

## Verification

```sh
cd tools/emu
.venv/bin/python restore_appbar_windows.py --exe /path/to/game.exe --mutation-check
```
