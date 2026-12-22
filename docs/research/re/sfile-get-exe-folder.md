# Storm SFile get exe folder (`FUN_004160a0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004160a0` (66 bytes; cited in `docs/research/re/storm-file.md`, `docs/research/re/names.tsv`, `docs/research/re/stubs.md`, and `tools/emu/exe_folder_init.py`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004160a0` | `sfile_get_exe_folder` | 66 bytes (`0x004160a0..0x004160e1`), `__stdcall` `(buf, size)` (`ret 8`). Enters critical section `0x00779068`, lazily calls `exe_folder_init` (`FUN_004158e0`) when `byte [0x00778f28] == 0`, copies `0x00778f28` into `buf` via `FUN_004135d0(buf, 0x00778f28, size)`, leaves `0x00779068`, and returns `1`. Verified by `tools/emu/sfile_get_exe_folder.py --mutation-check` | not ported |

## `FUN_004160a0` (`sfile_get_exe_folder`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004160a0..0x004160ad` | `EnterCriticalSection(0x779068)` via `[0x6cc218]` | acquire exe-folder lock |
| `0x004160ae..0x004160bb` | `cmp byte [0x778f28], 0; jne; call FUN_004158e0` | initialize cached exe folder on first call |
| `0x004160bc..0x004160e1` | `FUN_004135d0(buf, 0x778f28, size)`; `LeaveCriticalSection(0x779068)`; `return 1` | copy path out, release lock, return 1 |

## Verification

```sh
cd tools/emu
.venv/bin/python sfile_get_exe_folder.py --exe /path/to/game.exe --mutation-check
```
