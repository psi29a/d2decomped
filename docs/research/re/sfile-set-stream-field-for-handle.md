# Storm SFile: Update stream field for matching handle (`FUN_0041a8f0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0041a8f0` (63 bytes; cited in
`docs/research/re/frontier-ring.md`, `docs/research/re/names.tsv`, and `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041a8f0` | `sfile_set_stream_field_for_handle` | 63 bytes (`0x0041a8f0..0x0041a92e`), custom `ESI=handle`, `EDI=val`, `RET`, two Win32 IAT calls (`EnterCriticalSection`, `LeaveCriticalSection`). Returns immediately when `ESI == 0`; otherwise acquires `0x779068`, walks the intrusive stream list starting at `[0x708368]` (next at `+4`) while signed-positive, writes `[node+0x1c] = EDI` for every node with `[node+0x24] == ESI`, and releases `0x779068`. Verified by `tools/emu/sfile_set_stream_field_for_handle.py --mutation-check` | replaced (StormLib) |

## `FUN_0041a8f0` (`sfile_set_stream_field_for_handle`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0041a8f0..0x0041a8fe` | `test esi, esi; je ret; EnterCriticalSection(0x779068)` | skip null handle, else acquire SFile lock |
| `0x0041a8ff..0x0041a922` | `walk [0x708368] while >0: if [eax+0x24]==esi, [eax+0x1c]=edi` | update field +0x1c on every matching stream node |
| `0x0041a923..0x0041a92e` | `LeaveCriticalSection(0x779068); ret` | release SFile lock and return |

## Verification

```sh
cd tools/emu
.venv/bin/python sfile_set_stream_field_for_handle.py --exe /path/to/game.exe --mutation-check
```
