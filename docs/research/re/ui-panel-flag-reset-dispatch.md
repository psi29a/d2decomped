# UI: Flag-gated panel reset dispatch (`FUN_004a0880`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004a0880` (57 bytes; cited in
`docs/research/re/ui-text-frontier.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004a0880` | `ui_panel_flag_reset_dispatch` | 57 bytes (`0x004a0880..0x004a08b8`), no arguments, plain `RET`, three callees (`FUN_004b3d10`, `FUN_0049f960`, `FUN_00453ae0`). When `DAT_007bf20a != 0`, calls `FUN_004b3d10(ECX=DAT_007bf202)`; otherwise calls `FUN_0049f960()`. Both paths then call `FUN_00453ae0()` and clear `DAT_007bf20a = 0`. Verified by `tools/emu/ui_panel_flag_reset_dispatch.py --mutation-check` | not ported |

## `FUN_004a0880` (`ui_panel_flag_reset_dispatch`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004a0880..0x004a0888` | `cmp dword ptr [0x7bf20a], 0; je 0x4a08a4` | dispatch on panel mode flag |
| `0x004a0889..0x004a08a3` | `FUN_004b3d10([0x7bf202]); FUN_00453ae0(); [0x7bf20a] = 0` | non-zero flag path |
| `0x004a08a4..0x004a08b8` | `FUN_0049f960(); FUN_00453ae0(); [0x7bf20a] = 0` | zero flag path |

## Verification

```sh
cd tools/emu
.venv/bin/python ui_panel_flag_reset_dispatch.py --exe /path/to/game.exe --mutation-check
```
