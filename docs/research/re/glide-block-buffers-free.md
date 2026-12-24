# Glide block buffers free (`FUN_0050f8c0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0050f8c0` (69 bytes; cited in `docs/research/re/video-drivers.md`, `docs/research/re/glide-bink-frame.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050f8c0` | `glide_block_buffers_free` | 69 bytes (`0x0050f8c0..0x0050f904`), no arguments, plain `RET`. Frees `DAT_00880bfc` (line `0x3f`) and `DAT_00880c00` (line `0x45`) via `FUN_0040b3c0` (`.\Src\glBlocks.cpp`) when non-null and zeroes each global. Verified by `tools/emu/glide_block_buffers_free.py --mutation-check` | replaced (renderer) |

## `FUN_0050f8c0` (`glide_block_buffers_free`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0050f8c0..0x0050f8e1` | if `[0x880bfc] != 0`: `FUN_0040b3c0(p, 0x6dd5e8, 0x3f, 0)`; `[0x880bfc] = 0` | free and clear `0x400`-byte Glide block buffer |
| `0x0050f8e2..0x0050f904` | if `[0x880c00] != 0`: `FUN_0040b3c0(p, 0x6dd5e8, 0x45, 0)`; `[0x880c00] = 0`; `ret` | free and clear `0x8000`-byte Glide block buffer |

## Verification

```sh
cd tools/emu
.venv/bin/python glide_block_buffers_free.py --exe /path/to/game.exe --mutation-check
```
