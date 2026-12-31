# GAME: Game window activate handler (`FUN_0044e0b0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0044e0b0` (79 bytes, `GAME/GAME/Game.cpp`;
cited in `docs/research/re/net-join.md`).

**The name is wrong: this is WM_CLOSE's handler.** The game's window-message table has it at `0x70f338` as
kind 0, message 0x10. `DAT_007a0620` is the leave flag (net-join.md "The client's leave flags"), so closing
the window sends the leave (`FUN_00477ee0`, C->S 0x69) and keeps the window up; once already leaving, it
shuts the game down. d2d: closing the window saves and leaves in its own loop (apps/d2d/main.cpp).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044e0b0` | `game_window_activate_handler` | 79 bytes (`0x0044e0b0..0x0044e0fe`), `__stdcall void(void *msg)`, `RET 4`, three callees (`FUN_00453de0`, `FUN_00467a00`, `FUN_00477ee0`). Clears `DAT_007a065c = 0`. When `DAT_007a0620 != 0`, calls `FUN_00453de0()` and `FUN_00467a00()` and sets `[msg+0x18] = 0`. When `DAT_007a0620 == 0`, calls `FUN_00477ee0()` and sets `DAT_007a0674 = 1`, `[msg+0x18] = 1`, and `[msg+0x1c] = 0`. Verified by `tools/emu/game_window_activate_handler.py --mutation-check` | not ported |

## `FUN_0044e0b0` (`game_window_activate_handler`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0044e0b0..0x0044e0c5` | clear `DAT_007a065c = 0`; branch on `DAT_007a0620 == 0` | clear flag and test active state |
| `0x0044e0c6..0x0044e0dd` | call `FUN_00453de0()`, `FUN_00467a00()`; set `[msg+0x18] = 0`; `RET 4` | active branch |
| `0x0044e0de..0x0044e0fe` | call `FUN_00477ee0()`; set `DAT_007a0674=1`, `[msg+0x18]=1`, `[msg+0x1c]=0`; `RET 4` | inactive branch |

## Verification

```sh
cd tools/emu
.venv/bin/python game_window_activate_handler.py --exe /path/to/game.exe --mutation-check
```
