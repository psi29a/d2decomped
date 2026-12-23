# Levels.txt Mud (`FUN_0061dc20`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0061dc20` (50 bytes; cited in `docs/research/re/drlg.md`,
`docs/research/re/lvlprest-fill-blanks.md`, and `tools/emu/lvlprest_animate.py`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0061dc20` | `levels_mud` | 50 bytes (`0x0061dc20..0x0061dc51`), `__stdcall uint8_t(int id)`, `RET 4`. Returns `AL = 0` when signed `id <= 0` or `id >= [tbl+0xc5c]` (`tbl = DAT_00744304`); otherwise returns `AL = byte [[tbl+0xc58] + id * 0x220 + 6]` (Levels.txt Mud: all 137 rows of `levels.bin` equal the column; the oracle's file name is from an older reading as LvlPrest KillEdge). Verified by `tools/emu/lvlprest_kill_edge.py --mutation-check` | `level->mud` (gamedata.cpp) |

## `FUN_0061dc20` (`levels_mud`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0061dc20..0x0061dc37` | signed bounds check `0 < id < [tbl+0xc5c]` | reject non-positive or out-of-range level id |
| `0x0061dc38..0x0061dc51` | `imul eax, eax, 0x220; mov al, [[tbl+0xc58]+eax+6]` / `xor al, al` | read the Mud byte at offset `+6` or return `0` in `AL` |

## Verification

```sh
cd tools/emu
.venv/bin/python lvlprest_kill_edge.py --exe /path/to/game.exe --mutation-check
```
