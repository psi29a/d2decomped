# Glide: cached `grColorCombine` state setter (`FUN_005094b0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005094b0` (74 bytes; cited in
`docs/research/re/video-drivers.md` and `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005094b0` | `glide_color_combine_set` | 74 bytes (`0x005094b0..0x005094f9`), `__fastcall void(ECX=mode)`, `RET`. Checks cached mode in `DAT_0087efd8`; returns immediately when `cache != 0 && cache == mode`. Otherwise invokes `grColorCombine` via `[0x0087eb2c]` with `(3, 1, 0, 1, 0)` for mode 1 or `(1, 0, 1, 2, 0)` for mode 2 (no call for other values), then stores `mode` in `DAT_0087efd8`. Verified by `tools/emu/glide_color_combine_set.py --mutation-check` | replaced (own renderer) |

## `FUN_005094b0` (`glide_color_combine_set`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005094b0..0x005094be` | `eax = [0x87efd8]; if eax && esi == eax: ret` | skip redundant state updates when cache is non-zero |
| `0x005094c0..0x005094e1` | `mode == 2`: `call [0x87eb2c](1, 0, 1, 2, 0)` | configure Glide colour-combine mode 2 |
| `0x005094e2..0x005094f9` | `mode == 1`: `call [0x87eb2c](3, 1, 0, 1, 0)`; `[0x87efd8] = mode` | configure mode 1 and update cache |

## Verification

```sh
cd tools/emu
.venv/bin/python glide_color_combine_set.py --exe /path/to/game.exe --mutation-check
```
