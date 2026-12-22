# NET: S->C packet 0x20 player stat set (`FUN_0045d880`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0045d880` (50 bytes; cited in `docs/research/re/net-packets.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045d880` | `pkt_0x20_player_stat_set` | 50 bytes (`0x0045d880..0x0045d8b1`), `__thiscall void(ECX=pkt)`, `RET`. Looks up `unit = client_unit_find(u32 [pkt+1], 0)`; if non-null, reads `stat = u8 [pkt+5]` and `val = u32 [pkt+6]`, calls `FUN_00627260(unit, stat, val, 0)` (`RET 0x10`) and `FUN_0045d4b0(EAX=stat, val)` (`RET 4`). Verified by `tools/emu/pkt_0x20_player_stat_set.py --mutation-check` | not ported |

## `FUN_0045d880` (`pkt_0x20_player_stat_set`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0045d880..0x0045d896` | `client_unit_find(u32 [pkt+1], 0)`; return if null | look up player unit (type `0`) by packet `+1` id |
| `0x0045d898..0x0045d8a5` | `movzx edi, byte [pkt+5]`; `FUN_00627260(unit, stat, u32 [pkt+6], 0)` | set stat on unit with layer `0` |
| `0x0045d8a6..0x0045d8b1` | `FUN_0045d4b0(EAX=stat, u32 [pkt+6])` | dispatch client stat-update notification |

## Verification

```sh
cd tools/emu
.venv/bin/python pkt_0x20_player_stat_set.py --exe /path/to/game.exe --mutation-check
```
