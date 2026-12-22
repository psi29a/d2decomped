# PLAYER: C2S merc-to-unit packet handler (`FUN_0054c4b0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0054c4b0` (107 bytes, `PLAYER/PLAYER/PlrMsg.cpp`;
cited in `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0054c4b0` | `c2s_merc_to_unit` | 107 bytes (`0x0054c4b0..0x0054c51a`), fastcall (`ECX=game`, `EDX=player`, stack `pkt`, `pkt_len`), `RET 0x8`, two callees (`unit_walk_to_checked`, `FUN_0054c430`). Rejects `pkt_len != 13` with `3`, and unsigned `target_type = u32[pkt+9] >= 6` with `2`. Validates target reach via `unit_walk_to_checked(game, target_type, target_id, player, 0x32)` and forwards nonzero errors; otherwise calls `FUN_0054c430(EAX=u32[pkt+1], EBX=player, EDI=game, target_id, target_type, 0xc)` and returns its status. Verified by `tools/emu/c2s_merc_to_unit.py --mutation-check` | not ported |

## `FUN_0054c4b0` (`c2s_merc_to_unit`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0054c4b0..0x0054c4cd` | check `[ebp+0xc] == 0xd`; else return `3` | enforce 13-byte packet length |
| `0x0054c4ce..0x0054c4f1` | unpack `[pkt+1]`, `[pkt+5]`, `[pkt+9]`; reject unsigned `type >= 6` with `2` | validate target unit type |
| `0x0054c4f2..0x0054c51a` | `CALL unit_walk_to_checked(..., 0x32)`; on 0 `CALL 0x54c430(..., 0xc)`; `RET 0x8` | check reach and dispatch merc order |

## Verification

```sh
cd tools/emu
.venv/bin/python c2s_merc_to_unit.py --exe /path/to/game.exe --mutation-check
```
