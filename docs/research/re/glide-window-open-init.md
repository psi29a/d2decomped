# Glide: window open and init (`FUN_00509e90`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00509e90` (76 bytes; cited in
`docs/research/re/video-drivers.md` and `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00509e90` | `glide_window_open_init` | 76 bytes (`0x00509e90..0x00509edb`), `__fastcall uint32(ECX=hwnd, EDX=mode)`, `RET`. Returns `1` immediately if `DAT_0087efc8 != 0`. Otherwise calls `FUN_00509bc0(EAX=mode, EDI=hwnd)` and returns `0` on failure. On success invokes `[0x0087eb88](0, 0, 0)` (`grBufferClear`), reads `cfg = DAT_007c9148`, invokes `[0x0087eb90](1 if [cfg+0x10] != 0 else 0)`, and returns `1`. Verified by `tools/emu/glide_window_open_init.py --mutation-check` | replaced (own renderer) |

## `FUN_00509e90` (`glide_window_open_init`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00509e90..0x00509ea8` | if `[0x87efc8] != 0` return `1`; `FUN_00509bc0(mode, hwnd)` | open Glide window when not already open |
| `0x00509ea9..0x00509eb4` | `call [0x87eb88](0, 0, 0)` | clear initial framebuffer |
| `0x00509eb5..0x00509edb` | `call [0x87eb90]([DAT_007c9148 + 0x10] != 0)`; `return 1` | apply config flag and succeed |

## Verification

```sh
cd tools/emu
.venv/bin/python glide_window_open_init.py --exe /path/to/game.exe --mutation-check
```
