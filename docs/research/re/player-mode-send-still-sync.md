# Player mode send still sync (`FUN_0054da10`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`0054da10` (65 bytes; cited in `docs/research/re/items.md` and `docs/research/re/player-frontier.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0054da10` | `player_mode_send_still_sync` | 65 bytes (`0x0054da10..0x0054da4e`), fastcall `(ECX, EDX=unit)` + stack `(client, arg)`, `RET 8`. Calls `unit_mode_send_still(ecx, unit, client, arg)` (`FUN_00548350`), then `client_player_unit(client, 0)` (`FUN_00537860`); when `unit == player`, queries `unit_stat_value(unit, 0xaf, 0)` and calls `scmd_stat_update(unit, 0xaf, val, unit)`. Verified by `tools/emu/player_mode_send_still_sync.py --mutation-check` | not ported |

## `FUN_0054da10` (`player_mode_send_still_sync`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0054da10..0x0054da23` | `unit_mode_send_still(ecx, edx, [ebp+8], [ebp+0xc])` | send unit still mode |
| `0x0054da24..0x0054da2f` | `client_player_unit(client, 0)`; `cmp esi, eax; jne ret` | check if unit is the client player |
| `0x0054da30..0x0054da4e` | `unit_stat_value(unit, 0xaf, 0)`; `scmd_stat_update(unit, 0xaf, val, unit)`; `ret 8` | sync stat `0xaf` |

## Verification

```sh
cd tools/emu
.venv/bin/python player_mode_send_still_sync.py --exe /path/to/game.exe --mutation-check
```
