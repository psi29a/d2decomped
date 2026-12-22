# D2Win: frontend screen setup (`FUN_004f8fe0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004f8fe0` (77 bytes; cited in
`docs/research/re/d2win-messages.md` and `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004f8fe0` | `d2win_screen_setup` | 77 bytes (`0x004f8fe0..0x004f902c`), `uint32()`, `RET`. Runs `FUN_00502c60()`, `FUN_00502ef0(1)`, `FUN_005070d0()`, and `item_palettes_load` (`FUN_00505550`), clears `DAT_007d55d8`, fetches `hwnd = window_handle_get()` (`FUN_004f59a0`), registers the window-message handler table at `0x0072dc48` (33 rows; count `0x21`) via `FUN_00506da0(hwnd, 0x0072dc48, 0x21)`, calls `FUN_004fb480(0)`, clears `DAT_007d55ec`, and returns `1`. Verified by `tools/emu/d2win_screen_setup.py --mutation-check` | not ported |

## `FUN_004f8fe0` (`d2win_screen_setup`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004f8fe0..0x004f8ff8` | `FUN_00502c60()`, `FUN_00502ef0(1)`, `FUN_005070d0()`, `FUN_00505550()` | initialize D2Win subsystems and load item palettes |
| `0x004f8ff9..0x004f9015` | `[0x7d55d8]=0`; `FUN_00506da0(FUN_004f59a0(), 0x72dc48, 0x21)` | clear flag and register the 33-row handler table at `0x72dc48` |
| `0x004f9016..0x004f902c` | `FUN_004fb480(0)`; `[0x7d55ec]=0`; `return 1` | finalize screen state and return `1` |

## Verification

```sh
cd tools/emu
.venv/bin/python d2win_screen_setup.py --exe /path/to/game.exe --mutation-check
```
