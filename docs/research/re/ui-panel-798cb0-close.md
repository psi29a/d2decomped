# UI panel 0x798cb0 close (`FUN_00444e20`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`00444e20` (67 bytes; cited in `docs/research/re/frontier-ring.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00444e20` | `ui_panel_798cb0_close` | 67 bytes (`0x00444e20..0x00444e62`), no args, plain `RET`. Closes four UI controls at `0x798cbc`, `0x798cb0`, `0x798cb4`, `0x798cb8` via `FUN_004f95c0`, zeroes `DAT_00798cc0`, calls `FUN_004fa450(DAT_0077b080)`, and returns `1`. Verified by `tools/emu/ui_panel_798cb0_close.py --mutation-check` | not ported |

## `FUN_00444e20` (`ui_panel_798cb0_close`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00444e20..0x00444e47` | four `FUN_004f95c0(&ctrl)` calls (`798cbc`, `b0`, `b4`, `b8`) | destroy panel controls |
| `0x00444e48..0x00444e62` | zero `[0x798cc0]`; `FUN_004fa450([0x77b080])`; `mov eax, 1; ret` | clear flag, finalize panel, return 1 |

## Verification

```sh
cd tools/emu
.venv/bin/python ui_panel_798cb0_close.py --exe /path/to/game.exe --mutation-check
```
