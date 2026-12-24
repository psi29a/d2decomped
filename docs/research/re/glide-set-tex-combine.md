# Glide: set texture combine mode (`FUN_00509460`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00509460` (71 bytes; cited in `docs/research/re/video-drivers.md` and `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00509460` | `glide_set_tex_combine` | 71 bytes (0x00509460..0x005094a6), __fastcall void(ECX=mode), RET. If mode!=[0x72f254]: mode==1 calls grTexCombine(0,3,8,3,8,0,0) via [0x87ead0], mode==0 calls grTexCombine(0,1,0,1,0,0,0), other values skip the call; stores mode to [0x72f254] on mismatch. Verified by tools/emu/glide_set_tex_combine.py --mutation-check | not ported |

## `FUN_00509460` (`glide_set_tex_combine`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00509460..0x0050946a` | `cmp esi, [0x72f254]; je done` | skip redundant state changes |
| `0x0050946b..0x0050948b` | `if (esi==1) grTexCombine(0,3,8,3,8,0,0); [0x72f254]=esi` | set mode 1 tex-combine |
| `0x0050948c..0x005094a6` | `if (esi==0) grTexCombine(0,1,0,1,0,0,0); [0x72f254]=esi` | set mode 0 or store other mode |

## Verification

```sh
cd tools/emu
.venv/bin/python glide_set_tex_combine.py --exe /path/to/game.exe --mutation-check
```
