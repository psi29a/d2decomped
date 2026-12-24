# NET: QServer game listener setup (`FUN_0052b7a0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0052b7a0` (52 bytes; cited in `docs/research/re/net-join.md`,
`docs/research/re/qserver.md`, and `docs/design/battlenet.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052b7a0` | `qserver_start_game` | 52 bytes (`0x0052b7a0..0x0052b7d3`), `__stdcall int(mode, force98)`, `RET 8`. Calls `FUN_006bf760(mode, 3, 4000, force98, 0x52b100, 0x52b720, 0x52b750, 0x52b0e0)`, stores the returned handle in `DAT_00882d08`, and returns it. Verified by `tools/emu/qserver_start_game.py --mutation-check` | not ported |

## `FUN_0052b7a0` (`qserver_start_game`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052b7a0..0x0052b7ca` | `FUN_006bf760(mode, 3, 0xfa0, force98, 0x52b100, 0x52b720, 0x52b750, 0x52b0e0)` | start QServer on port 4000 with 3 queues and callbacks |
| `0x0052b7cb..0x0052b7d3` | `mov [0x882d08], eax; ret 8` | save server handle to `DAT_00882d08` and return it |

## Verification

```sh
cd tools/emu
.venv/bin/python qserver_start_game.py --exe /path/to/game.exe --mutation-check
```
