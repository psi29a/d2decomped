# Direct3D: Release mesh texture handles (`FUN_006bbb90`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006bbb90` (85 bytes; cited in
`docs/research/re/replaced.tsv` and `docs/research/re/video-drivers.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006bbb90` | `d3d_mesh_textures_release` | 85 bytes (`0x006bbb90..0x006bbbeb`), fastcall `ECX` object: if `s16([ecx+0x42]) > 0`, calls `FUN_006bb390(0x96fc9c, val - 1)`; then for each of `[ecx+0x50]` entries (stride `0x14` at `[ecx+0x54]`), if `s16([entry+4]) > 0`, calls `FUN_006bad70(0x96fc80, val - 1)`. Verified by `tools/emu/d3d_mesh_textures_release.py --mutation-check` | replaced (d2d renderer) |

## `FUN_006bbb90` (`d3d_mesh_textures_release`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006bbb90..0x006bbbac` | if `s16([esi+0x42]) > 0` call `0x6bb390(0x96fc9c, val - 1)` | release primary texture handle |
| `0x006bbbad..0x006bbbeb` | loop `[esi+0x50]` entries (`stride 0x14`), release positive `+4` handles via `0x6bad70(0x96fc80)` | release sub-mesh texture handles |

## Verification

```sh
cd tools/emu
.venv/bin/python d3d_mesh_textures_release.py --exe /path/to/game.exe --mutation-check
```
