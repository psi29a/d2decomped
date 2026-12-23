# Glide: apply light table color to vertex (`FUN_0050dc30`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0050dc30` (71 bytes; cited in `docs/research/re/video-drivers.md` and `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050dc30` | `glide_apply_light_color` | 71 bytes (0x0050dc30..0x0050dc76), __fastcall void(ECX=vertex, EDX=packed), RET, leaf function. Indexes 256x256 light table at [0x880b5c] by row=(EDX&0xFF)<<8, looks up channels (EDX>>8)&0xFF, (EDX>>16)&0xFF, (EDX>>24)&0xFF, and stores 0xFF000000\|(c1<<16)\|(c2<<8)\|c3 to [vertex+8]. Verified by tools/emu/glide_apply_light_color.py --mutation-check | not ported |

## `FUN_0050dc30` (`glide_apply_light_color`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0050dc30..0x0050dc4a` | `row = [0x880b5c] + ((edx & 0xff) << 8)` | select light-level row in 256x256 table |
| `0x0050dc4b..0x0050dc6f` | `c1=row[b1]; c2=row[b2]; c3=row[b3]; pack 0xFF\|c1\|c2\|c3` | map 3 color channels and set opaque alpha |
| `0x0050dc70..0x0050dc76` | `mov [esi + 8], ecx; ret` | store packed ARGB color at vertex+8 |

## Verification

```sh
cd tools/emu
.venv/bin/python glide_apply_light_color.py --exe /path/to/game.exe --mutation-check
```
