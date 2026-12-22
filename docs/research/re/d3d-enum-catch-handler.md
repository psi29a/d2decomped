# Direct3D enumeration catch handler (`FUN_006b4c42`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006b4c42` (49 bytes; cited in `docs/research/re/video-drivers.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b4c42` | `d3d_enum_catch_handler` | 49 bytes (`0x006b4c42..0x006b4c72`), plain `RET`, one callee (`log_printf`). Calls `log_printf(0x006fb8d4)`; if `DAT_00970e88 == 0` clears `DAT_0096f83c = 0`, else if `DAT_00970e88 == 1` clears `DAT_0096f95c = 0`; returns resume address `0x006b43ef`. Verified by `tools/emu/d3d_enum_catch_handler.py --mutation-check` | not ported |

## `FUN_006b4c42` (`d3d_enum_catch_handler`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006b4c42..0x006b4c55` | `log_printf(0x6fb8d4)`; load `DAT_00970e88` | log failure and read active slot index |
| `0x006b4c56..0x006b4c72` | if 0 clear `DAT_0096f83c`, elif 1 clear `DAT_0096f95c`; return `0x006b43ef` | reset active enumeration slot and resume |

## Verification

```sh
cd tools/emu
.venv/bin/python d3d_enum_catch_handler.py --exe /path/to/game.exe --mutation-check
```
