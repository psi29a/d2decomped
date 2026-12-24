# SRC: Main-menu Battle.net poll (`FUN_00431c90`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00431c90` (117 bytes, `SRC/Src/MainMenus.cpp`;
cited in `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00431c90` | `mainmenu_bnet_poll` | 117 bytes (`0x00431c90..0x00431d04`), stdcall (1 unused arg), `RET 0x4`, two callees (`FUN_0052a8b0`, `FUN_004f9190`). Polls a 0x200-byte packet via `FUN_0052a8b0(buf, 0x200)`. When return is not `-1`: tag `0xaf` sets `DAT_00779990 = 1` and calls `FUN_004f9190()`; tag `0xb0` clears `DAT_00779990 = 0` and calls `FUN_004f9190()` if `DAT_00779974 != 0`. On `-1` or other tags, calls `FUN_004f9190()` when either `DAT_00779990` or `DAT_00779974` is nonzero. Returns `1`. Verified by `tools/emu/mainmenu_bnet_poll.py --mutation-check` | not ported |

## `FUN_00431c90` (`mainmenu_bnet_poll`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00431c90..0x00431cae` | `CALL 0x52a8b0(&buf, 0x200)`; branch to `0x431ce3` if `-1` | poll pending Battle.net message |
| `0x00431caf..0x00431ce2` | dispatch `buf[0]`: `0xaf` sets `DAT_00779990=1` + `CALL 0x4f9190`; `0xb0` sets `DAT_00779990=0` | update connect-status flag |
| `0x00431ce3..0x00431d04` | if `DAT_00779990 != 0` or `DAT_00779974 != 0` `CALL 0x4f9190`; return 1; `RET 0x4` | trigger UI refresh when active |

## Verification

```sh
cd tools/emu
.venv/bin/python mainmenu_bnet_poll.py --exe /path/to/game.exe --mutation-check
```
