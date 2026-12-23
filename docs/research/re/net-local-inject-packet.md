# Local queue packet inject (`FUN_0052b640`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0052b640` (65 bytes; cited in `docs/research/re/net-join.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052b640` | `net_local_inject_packet` | 65 bytes (`0x0052b640..0x0052b680`), `__fastcall` (`ECX = data`, `DX = len`, stack `client`, `ret 4`). Asserts `dx <= 0x204` (else logs internal error line `0x209` via `FUN_00408090` / `FUN_00408a60` and exits with `-1` via `FUN_00681e09`), calls `qs_inject` (`FUN_006bf370`) with `([0x00882d08], data, zext(dx), client)`, and returns its raw `EAX`. Verified by `tools/emu/net_local_inject_packet.py --mutation-check` | not ported |

## `FUN_0052b640` (`net_local_inject_packet`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052b640..0x0052b649` | `cmp dx, 0x204; jbe 0x52b669` | validate 16-bit packet length against `0x204` |
| `0x0052b64a..0x0052b668` | `FUN_00408090(0x209)`; `FUN_00408a60(0x6cc837, eax, 0x209)`; `FUN_00681e09(-1)` | fatal internal error on oversize packet |
| `0x0052b669..0x0052b680` | `qs_inject([0x882d08], data, movzx(dx), [ebp+8]); ret 4` | inject packet for specified client and return raw result |

## Verification

```sh
cd tools/emu
.venv/bin/python net_local_inject_packet.py --exe /path/to/game.exe --mutation-check
```
