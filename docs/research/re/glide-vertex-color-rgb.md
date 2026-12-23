# SOURCE: Pack Glide vertex ARGB colour from light table row into [ECX+8] (`FUN_0050dbe0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0050dbe0` (67 bytes; cited in docs/research/re/smack-vertex-color.md:5, docs/research/re/video-drivers.md:409).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050dbe0` | `glide_vertex_color_rgb` | 67 bytes (0x0050dbe0..0x0050dc22), fastcall (ECX vertex, EDX light_index, ret). Indexes [0x880b5c] + (dl << 8) using byte offsets [0x880b5a] (R), [0x880b58] (G), [0x880b59] (B) and stores 0xFF000000 \| (R<<16) \| (G<<8) \| B into [ECX+8]. Verified by `tools/emu/glide_vertex_color_rgb.py --mutation-check` | not ported |

## Verification

```sh
cd tools/emu
.venv/bin/python glide_vertex_color_rgb.py --exe /path/to/game.exe --mutation-check
```
