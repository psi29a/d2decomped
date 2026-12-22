# SRC: D2X outro cinematic player (`FUN_00434560`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00434560` (83 bytes, `SRC/SRC/?`;
cited in `docs/research/re/close-expansion-mpqs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00434560` | `cinematic_play_d2x_outro` | 83 bytes (`0x00434560..0x004345b2`), `__stdcall int(void *arg)`, `RET 4`, three callees (`close_expansion_mpqs`, `game_data_archives_open`, `cinematic_play`). Calls `close_expansion_mpqs()`, then `game_data_archives_open(ECX=0x434220, EDX=0x4342e0, 0, DAT_007795d4)`, retrying once with the same arguments if the first call returns `0`. Then calls `cinematic_play(EBX=0x6d4c40, arg)` (`%s\video\%s\D2x_Out_%s.bik`) and returns `1`. Verified by `tools/emu/cinematic_play_d2x_outro.py --mutation-check` | not ported |

## `FUN_00434560` (`cinematic_play_d2x_outro`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00434560..0x0043457e` | `close_expansion_mpqs()`, `game_data_archives_open(0x434220, 0x4342e0, 0, DAT_007795d4)` | close expansion MPQs and reopen data archives |
| `0x0043457f..0x00434599` | if `EAX == 0`: retry `game_data_archives_open(0x434220, 0x4342e0, 0, DAT_007795d4)` | single retry on open failure |
| `0x0043459a..0x004345b2` | `cinematic_play(EBX=0x6d4c40, arg)`; return `1` (`RET 4`) | play D2X outro cinematic |

## Verification

```sh
cd tools/emu
.venv/bin/python cinematic_play_d2x_outro.py --exe /path/to/game.exe --mutation-check
```
