# Storm file: archive member block size query (`FUN_00416320`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00416320` (80 bytes; cited in
`docs/research/re/storm-file.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00416320` | `sfile_get_archive_block_size` | 80 bytes (`0x00416320..0x0041636f`), `uint32_t __stdcall(uint32_t file, uint32_t *out_high)`, `RET 8`. Zeroes `*out_high` if non-null, locks `DAT_00779068`, resolves `file` via `FUN_00415950`, and returns `[[entry+0x118]+4]` when `[entry+0x110] == -1` (else `0`). Unlocks `DAT_00779068`. Verified by `tools/emu/sfile_get_archive_block_size.py --mutation-check` | not ported |

## `FUN_00416320` (`sfile_get_archive_block_size`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00416320..0x00416339` | zero `*out_high`; `EnterCriticalSection(0x779068)` | clear high dword and acquire lock |
| `0x0041633a..0x0041635d` | `call 0x415950`; check `[entry+0x110] == -1`; read `[[entry+0x118]+4]` | read archive member size |
| `0x0041635e..0x0041636f` | `LeaveCriticalSection(0x779068); mov eax, esi; ret 8` | release lock and return |

## Verification

```sh
cd tools/emu
.venv/bin/python sfile_get_archive_block_size.py --exe /path/to/game.exe --mutation-check
```
