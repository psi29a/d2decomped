# VIDEO: D3D pitched 2D row copy (`FUN_006b1d80`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006b1d80` (52 bytes; cited in `docs/research/re/video-drivers.md`
and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b1d80` | `d3d_copy_rows` | 52 bytes (`0x006b1d80..0x006b1db3`), `__fastcall void(ECX=src, EDX=dst, row_bytes, rows, dst_pitch, unused)`, `RET 0x10`. Returns immediately if signed `rows <= 0`; otherwise loops `rows` times calling `FUN_006829c0(dst, src, row_bytes)` (`memcpy`) and advancing `dst += dst_pitch`, `src += row_bytes`. Verified by `tools/emu/d3d_copy_rows.py --mutation-check` | not ported |

## `FUN_006b1d80` (`d3d_copy_rows`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006b1d80..0x006b1d8f` | if signed `rows <= 0`: return | skip copy on non-positive row count |
| `0x006b1d90..0x006b1db3` | loop `rows` times: `memcpy(dst, src, row_bytes)`; `dst += dst_pitch`; `src += row_bytes` | copy packed source rows into pitched destination |

## Verification

```sh
cd tools/emu
.venv/bin/python d3d_copy_rows.py --exe /path/to/game.exe --mutation-check
```
