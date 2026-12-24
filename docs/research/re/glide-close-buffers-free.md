# Glide close-time buffers free (`FUN_0050a0c0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0050a0c0` (69 bytes; cited in `docs/research/re/video-drivers.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050a0c0` | `glide_close_buffers_free` | 69 bytes (`0x0050a0c0..0x0050a104`), no arguments, plain `RET`. Frees `DAT_0087f0c8` (line `0x74`) and `DAT_0087f0cc` (line `0x7a`) via `FUN_0040b3c0` (source `0x6dd4f8`) when non-null and zeroes each global. Verified by `tools/emu/glide_close_buffers_free.py --mutation-check` | replaced (renderer) |

## `FUN_0050a0c0` (`glide_close_buffers_free`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0050a0c0..0x0050a0e1` | if `[0x87f0c8] != 0`: `FUN_0040b3c0(p, 0x6dd4f8, 0x74, 0)`; `[0x87f0c8] = 0` | free and clear first Glide buffer |
| `0x0050a0e2..0x0050a104` | if `[0x87f0cc] != 0`: `FUN_0040b3c0(p, 0x6dd4f8, 0x7a, 0)`; `[0x87f0cc] = 0`; `ret` | free and clear second Glide buffer |

## Verification

```sh
cd tools/emu
.venv/bin/python glide_close_buffers_free.py --exe /path/to/game.exe --mutation-check
```
