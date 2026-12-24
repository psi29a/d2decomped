# Storm SFile: Get archive member checksum (`FUN_00416160`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00416160` (86 bytes; cited in
`docs/research/re/storm-file.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00416160` | `sfile_get_archive_checksum` | 86 bytes (`0x00416160..0x004161b5`), stdcall `(file_handle)` (`RET 4`): enters critical section `DAT_00779068`, resolves `file_handle` via `FUN_00415950`; if resolved and `[file+0x110] == -1`, reads expected checksum `[[file+0x118]+0x18]`, leaves `DAT_00779068`, and returns it, else leaves and returns 0. Verified by `tools/emu/sfile_get_archive_checksum.py --mutation-check` | not ported |

## `FUN_00416160` (`sfile_get_archive_checksum`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00416160..0x0041617c` | `EnterCriticalSection(0x779068); call 0x415950` | lock and resolve SFile handle |
| `0x0041617d..0x0041618d` | `LeaveCriticalSection(0x779068); xor eax, eax; ret 4` | unlock and return 0 on failure |
| `0x0041618e..0x004161b5` | check `[eax+0x110] == -1`; read `[[eax+0x118]+0x18]`; unlock and return | return archive block checksum |

## Verification

```sh
cd tools/emu
.venv/bin/python sfile_get_archive_checksum.py --exe /path/to/game.exe --mutation-check
```
