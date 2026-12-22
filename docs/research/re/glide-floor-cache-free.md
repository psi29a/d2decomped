# Glide: Free floor cache (`FUN_0050f7c0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0050f7c0` (84 bytes; cited in
`docs/research/re/replaced.tsv` and `docs/research/re/video-drivers.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050f7c0` | `glide_floor_cache_free` | 84 bytes (`0x0050f7c0..0x0050f813`), fastcall `ECX` cache, `EDX` evict_flag: when `evict_flag != 0`, loops calling `FUN_0050f6d0(cache)` while `[cache+8] != 0`; if `[cache+0x1c] != 0`, frees it via `FUN_0040b3c0([cache+0x1c], ".\\Src\\glFloorCache.cpp", 0x74, 0)`; zeroes all 8 dwords `cache[0..0x1f]`. Verified by `tools/emu/glide_floor_cache_free.py --mutation-check` | replaced (d2d renderer) |

## `FUN_0050f7c0` (`glide_floor_cache_free`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0050f7c0..0x0050f7dc` | if `edx != 0`, while `[esi+8] != 0` call `0x50f6d0(esi)` | evict all active floor slots |
| `0x0050f7dd..0x0050f7f8` | if `[esi+0x1c] != 0`, call `0x40b3c0` (`glFloorCache.cpp:116`) | free slot array |
| `0x0050f7f9..0x0050f813` | zero `[esi+0x00..0x1c]`; `ret` | reset cache header |

## Verification

```sh
cd tools/emu
.venv/bin/python glide_floor_cache_free.py --exe /path/to/game.exe --mutation-check
```
