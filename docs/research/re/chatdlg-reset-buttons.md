# SOURCE: Close chat dialogs, raise four buttons in order, clear DAT_0077bbe4 (`FUN_0043fbd0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0043fbd0` (68 bytes; cited in docs/research/re/chatdlg.md:336).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0043fbd0` | `chatdlg_reset_buttons` | 68 bytes (0x0043fbd0..0x0043fc13), no args (ret). Calls chatdlg_close_all (0x43f8c0), then FUN_005009a0(btn, 0) for DAT_0077b074, DAT_0077b070, DAT_0077b078, DAT_0077b07c in that order, then clears DAT_0077bbe4 = 0. Verified by `tools/emu/chatdlg_reset_buttons.py --mutation-check` | not ported |

## Verification

```sh
cd tools/emu
.venv/bin/python chatdlg_reset_buttons.py --exe /path/to/game.exe --mutation-check
```
