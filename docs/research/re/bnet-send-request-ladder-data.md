# BNET: Battle.net MCP 0x11 REQUESTLADDERDATA sender (`FUN_0044aa10`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0044aa10` (53 bytes; cited in `docs/design/battlenet.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044aa10` | `bnet_send_request_ladder_data` | 53 bytes (`0x0044aa10..0x0044aa44`), `__fastcall int(CL=ladder_type, DX=start_rank)`, `RET`. Calls `publish_arg_79929c(0)`, packs the 4-byte stack frame `<BBH(0x11, ladder_type, start_rank)`, and returns `FUN_006bc8a0([0x798fb4], &frame, 4)` (`RET 0xc`). Verified by `tools/emu/bnet_send_request_ladder_data.py --mutation-check` | not ported |

## `FUN_0044aa10` (`bnet_send_request_ladder_data`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0044aa10..0x0044aa21` | `publish_arg_79929c(0)` | reset MCP response slot before sending |
| `0x0044aa22..0x0044aa44` | pack `[0x11, CL, DX]` (4 bytes) and call `FUN_006bc8a0([0x798fb4], buf, 4)` | send MCP `REQUESTLADDERDATA` packet |

## Verification

```sh
cd tools/emu
.venv/bin/python bnet_send_request_ladder_data.py --exe /path/to/game.exe --mutation-check
```
