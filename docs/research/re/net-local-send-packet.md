# Local queue packet send (`FUN_0052b690`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0052b690` (64 bytes; cited in `docs/research/re/net-join.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052b690` | `net_local_send_packet` | 64 bytes (`0x0052b690..0x0052b6cf`), `__fastcall` (`ECX = buf`, `DX = len`), plain `RET`. Asserts `dx <= 0x204` (else logs internal error line `0x217` via `FUN_00408090` / `FUN_00408a60` and exits with `-1` via `FUN_00681e09`), calls `qs_inject` (`FUN_006bf370`) with `([0x00882d08], buf, zext(dx), 0)`, and normalizes the return value to `1` if non-zero else `0`. Verified by `tools/emu/net_local_send_packet.py --mutation-check` | not ported |

## `FUN_0052b690` (`net_local_send_packet`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052b690..0x0052b696` | `cmp dx, 0x204; jbe 0x52b6b6` | validate 16-bit packet length against `0x204` |
| `0x0052b697..0x0052b6b5` | `FUN_00408090(0x217)`; `FUN_00408a60(0x6cc837, eax, 0x217)`; `FUN_00681e09(-1)` | fatal internal error on oversize packet |
| `0x0052b6b6..0x0052b6cf` | `qs_inject([0x882d08], buf, movzx(dx), 0)`; `neg eax; sbb eax, eax; neg eax; ret` | inject for client 0 and return boolean status |

## Verification

```sh
cd tools/emu
.venv/bin/python net_local_send_packet.py --exe /path/to/game.exe --mutation-check
```
