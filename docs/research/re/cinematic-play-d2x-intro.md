# SRC: D2X intro cinematic player (`FUN_00434500`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00434500` (83 bytes, `SRC/SRC/?`;
cited in `docs/research/re/close-expansion-mpqs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00434500` | `cinematic_play_d2x_intro` | 83 bytes (`0x00434500..0x00434552`), `__stdcall int(void *arg)`, `RET 4`, three callees (`close_expansion_mpqs`, `game_data_archives_open`, `cinematic_play`). Calls `close_expansion_mpqs()`, then `game_data_archives_open(ECX=0x434220, EDX=0x4342e0, 0, DAT_007795d4)`, retrying once with the same arguments if the first call returns `0`. Then calls `cinematic_play(EBX=0x6d4894, arg)` (`%s\video\%s\D2x_Intro_%s.bik`) and returns `1`. Verified by `tools/emu/cinematic_play_d2x_intro.py --mutation-check` | not ported |

## `FUN_00434500` (`cinematic_play_d2x_intro`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00434500..0x0043451e` | `close_expansion_mpqs()`, `game_data_archives_open(0x434220, 0x4342e0, 0, DAT_007795d4)` | close expansion MPQs and reopen data archives |
| `0x0043451f..0x00434539` | if `EAX == 0`: retry `game_data_archives_open(0x434220, 0x4342e0, 0, DAT_007795d4)` | single retry on open failure |
| `0x0043453a..0x00434552` | `cinematic_play(EBX=0x6d4894, arg)`; return `1` (`RET 4`) | play D2X intro cinematic |

## Verification

```sh
cd tools/emu
.venv/bin/python cinematic_play_d2x_intro.py --exe /path/to/game.exe --mutation-check
```

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_00434380`, `FUN_004343e0`, `FUN_00434440`, `FUN_004344a0`, `FUN_00434560` | six buttons' starts: expansion archives shut, classic or expansion ones opened, 0x431870 with the button's video; with no archive nothing plays | keeps every video archive open at once (video_mpqs, apps/d2d/main.cpp): none shut or opened round a cinematic |
| `FUN_00482e30` | tries the film's archive under the language folder, then the default one | opens each film by name from its MPQs (apps/d2d/frontend/video.hpp) |
