# Glide: Free texture cache (`FUN_0050ecb0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0050ecb0` (84 bytes; cited in
`docs/research/re/replaced.tsv` and `docs/research/re/video-drivers.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050ecb0` | `glide_texture_cache_free` | 84 bytes (`0x0050ecb0..0x0050ed03`), fastcall `ECX` cache, `EDX` evict_flag: when `evict_flag != 0`, loops calling `FUN_0050ec40(cache)` while `[cache+8] != 0`; if `[cache+0x1c] != 0`, frees it via `FUN_0040b3c0([cache+0x1c], ".\\Src\\glTextureCache.cpp", 0x7f, 0)`; zeroes all 8 dwords `cache[0..0x1f]`. Verified by `tools/emu/glide_texture_cache_free.py --mutation-check` | replaced (d2d renderer) |

## `FUN_0050ecb0` (`glide_texture_cache_free`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0050ecb0..0x0050eccc` | if `edx != 0`, while `[esi+8] != 0` call `0x50ec40(esi)` | evict all active texture slots |
| `0x0050eccd..0x0050ece8` | if `[esi+0x1c] != 0`, call `0x40b3c0` (`glTextureCache.cpp:127`) | free slot array |
| `0x0050ece9..0x0050ed03` | zero `[esi+0x00..0x1c]`; `ret` | reset cache header |

## Verification

```sh
cd tools/emu
.venv/bin/python glide_texture_cache_free.py --exe /path/to/game.exe --mutation-check
```
