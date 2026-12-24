# Glide: draw 8-point automap dot (`FUN_0050bd30`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0050bd30` (73 bytes; cited in `docs/research/re/video-drivers.md` and `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050bd30` | `glide_draw_automap_dot` | 73 bytes (0x0050bd30..0x0050bd78), custom regcall void(EAX=color, EBX=x, EDI=y), RET. Calls grConstantColorValue(color) via [0x87efa0], then loops 8 times drawing grDrawPoint(&v) via [0x87eaa0] at float32 (x+dx[i], y+dy[i]) using offset tables 0x72f2c8 {1,2,0,1,2,3,1,2} and 0x72f2e8 {0,0,1,1,1,1,2,2}. Verified by tools/emu/glide_draw_automap_dot.py --mutation-check | not ported |

## `FUN_0050bd30` (`glide_draw_automap_dot`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0050bd30..0x0050bd3d` | `grConstantColorValue(eax)` | set constant point color |
| `0x0050bd3e..0x0050bd73` | `for i in 0..7: v.xy = float(x+dx[i], y+dy[i]); grDrawPoint(&v)` | emit 8-pixel dot pattern |
| `0x0050bd74..0x0050bd78` | `pop esi; mov esp, ebp; pop ebp; ret` | epilogue |

## Verification

```sh
cd tools/emu
.venv/bin/python glide_draw_automap_dot.py --exe /path/to/game.exe --mutation-check
```
