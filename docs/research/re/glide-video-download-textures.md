# GLIDE: Download both video textures (`FUN_0050e330`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0050e330` (53 bytes; cited in
`docs/research/re/video-drivers.md` and `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050e330` | `glide_video_download_textures` | 53 bytes (`0x0050e330..0x0050e364`), `void()`, bare `RET`. Invokes the function pointer at `DAT_0087eab8` (`grTexDownloadMipMap`, stdcall 4 args) twice: first with `([0x880bf4], [0x880be8], 3, 0x72f680)`, then re-reading `DAT_00880bf4` with `([0x880bf4], [0x880bec], 3, 0x72f694)`. Verified by `tools/emu/glide_video_download_textures.py --mutation-check` | replaced (own renderer) |

## `FUN_0050e330` (`glide_video_download_textures`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0050e330..0x0050e349` | `call [0x87eab8]([0x880bf4], [0x880be8], 3, 0x72f680)` | download left video texture |
| `0x0050e34a..0x0050e364` | `call [0x87eab8]([0x880bf4], [0x880bec], 3, 0x72f694); ret` | re-read TMU and download right video texture |

## Verification

```sh
cd tools/emu
.venv/bin/python glide_video_download_textures.py --exe /path/to/game.exe --mutation-check
```
