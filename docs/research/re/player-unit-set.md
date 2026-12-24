# CLIENT: Set global player unit (`FUN_00463d90`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00463d90` (60 bytes; cited in
`docs/research/re/collision.md` and `apps/whisper/whisper.cpp`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00463d90` | `player_unit_set` | 60 bytes (`0x00463d90..0x00463dcb`), `__fastcall void(ECX=unit)`, `RET`, four callees (`FUN_00453de0`, `FUN_006488a0`, `set_dword_7a0664`, `FUN_00453d90`). When `DAT_007a6a70 != 0`, calls `FUN_00453de0()`. When `unit != 0`, calls `FUN_006488a0([unit+0x2c], 0)`, writes `byte [unit+4]` to `DAT_007a0522`, calls `set_dword_7a0664(0)`, and calls `FUN_00453d90()`. Finally stores `unit` in `DAT_007a6a70`. Verified by `tools/emu/player_unit_set.py --mutation-check` | not ported |

## `FUN_00463d90` (`player_unit_set`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00463d90..0x00463da0` | `cmp [0x7a6a70], 0; je; call FUN_00453de0` | tear down panel assets if a previous player unit was set |
| `0x00463da1..0x00463dc3` | `FUN_006488a0([esi+0x2c], 0)`; `[0x7a0522] = byte [esi+4]`; `set_dword_7a0664(0)`; `FUN_00453d90()` | initialize path, class byte, and panels for non-null unit |
| `0x00463dc4..0x00463dcb` | `mov [0x7a6a70], esi; ret` | store new global player unit pointer |

## Verification

```sh
cd tools/emu
.venv/bin/python player_unit_set.py --exe /path/to/game.exe --mutation-check
```
