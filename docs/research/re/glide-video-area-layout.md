# VIDEO: Glide video area texture layout (`FUN_0050dfe0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0050dfe0` (78 bytes; cited in
`docs/research/re/video-drivers.md`, `docs/research/re/replaced.tsv`, `tools/emu/video_texture_shares.py`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050dfe0` | `glide_video_area_layout` | 78 bytes (`0x0050dfe0..0x0050e02d`), pure leaf fastcall (`ECX = base_addr`, `EDX = alignment`). Rounds both `0x8000` (stride) and `ECX` up using `mask = EDX - 1`, stores aligned `ECX` to `DAT_00880be8` and `ECX + stride` to `DAT_00880bec`, copies `DAT_00880b70 -> DAT_0072f690` and `DAT_00880b74 -> DAT_0072f6a4`, and returns `stride * 2`. Verified by `tools/emu/glide_video_area_layout.py --mutation-check` | replaced |

## `FUN_0050dfe0` (`glide_video_area_layout`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0050dfe0..0x0050dff7` | `mask = edx - 1`; round `esi = 0x8000` up if `esi & mask` | align single-texture stride |
| `0x0050dff8..0x0050e002` | round `ecx` up if `ecx & mask` | align first texture base address |
| `0x0050e003..0x0050e02d` | store `0x880be8`/`0x880bec`, copy `0x880b70/b74` -> `0x72f690/6a4`, return `esi * 2` | commit layout and return total span |

## Verification

```sh
cd tools/emu
.venv/bin/python glide_video_area_layout.py --exe /path/to/game.exe --mutation-check
```
