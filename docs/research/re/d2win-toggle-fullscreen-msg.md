# D2Win: toggle fullscreen/windowed message handler (`FUN_004fa160`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004fa160` (80 bytes; cited in
`docs/research/re/d2win-messages.md` and
`docs/research/re/source-leaf-routines.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004fa160` | `d2win_toggle_fullscreen_msg` | 80 bytes (`0x004fa160..0x004fa1af`), `void __stdcall(void *msg)`, `RET 4`. Returns immediately if `DAT_007d55e4 == 0` or `FUN_00515060() == 0`. Branches on `FUN_00514d80()` to disable (`FUN_00514960` + `FUN_00514d90(0)`) or enable (`FUN_005148f0(1)` + `FUN_00514d90(1)`), then sets `msg[+0x18] = 1` and `msg[+0x1c] = 0`. Verified by `tools/emu/d2win_toggle_fullscreen_msg.py --mutation-check` | not ported |

## `FUN_004fa160` (`d2win_toggle_fullscreen_msg`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004fa160..0x004fa174` | `cmp [0x7d55e4], 0; je done; call 0x515060; test eax, eax; je done` | feature/availability guards |
| `0x004fa175..0x004fa19a` | branch on `FUN_00514d80()` | toggle fullscreen state |
| `0x004fa19b..0x004fa1af` | `mov [msg+0x18], 1; mov [msg+0x1c], 0; ret 4` | mark message consumed |

## Verification

```sh
cd tools/emu
.venv/bin/python d2win_toggle_fullscreen_msg.py --exe /path/to/game.exe --mutation-check
```
