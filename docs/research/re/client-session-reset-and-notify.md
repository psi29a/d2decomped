# CLIENT: Reset session globals and notify (`FUN_0045ff70`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0045ff70` (55 bytes; cited in
`docs/research/re/net-join.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045ff70` | `client_session_reset_and_notify` | 55 bytes (`0x0045ff70..0x0045ffa6`), `__stdcall(void *arg)`, `RET 4`. Sets `DAT_007a5254 = 1` and `DAT_007a5248 = 0`, calls `FUN_0044da70()`, sets `[arg+0x18] = 1` and `[arg+0x1c] = 0`, and calls `FUN_00420290(arg)`, returning its `EAX`. Verified by `tools/emu/client_session_reset_and_notify.py --mutation-check` | not ported |

## `FUN_0045ff70` (`client_session_reset_and_notify`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0045ff70..0x0045ff8b` | `[0x7a5254] = 1; [0x7a5248] = 0; call 0x44da70` | reset session globals and run hook |
| `0x0045ff8c..0x0045ffa6` | `[arg+0x18] = 1; [arg+0x1c] = 0; call 0x420290(arg); ret 4` | mark record and notify |

## Verification

```sh
cd tools/emu
.venv/bin/python client_session_reset_and_notify.py --exe /path/to/game.exe --mutation-check
```
