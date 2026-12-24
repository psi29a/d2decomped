# GAME: Send unit add-packet when visible (`FUN_005531e0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005531e0` (53 bytes; cited in
`docs/research/re/net-join.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005531e0` | `unit_send_add_if_visible` | 53 bytes (`0x005531e0..0x00553214`), `__fastcall void(ECX=unit, EDX=ctx)`, bare `RET`. Calls `FUN_00620f50(unit)` (stdcall); if it returns non-zero and either `unit` is null or `([unit+0xc4] >> 4) & 1 == 0`, calls `FUN_00538410(ECX=ctx, EDX=unit)`. Verified by `tools/emu/unit_send_add_if_visible.py --mutation-check` | not ported |

## `FUN_005531e0` (`unit_send_add_if_visible`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005531e0..0x005531f3` | `FUN_00620f50(ECX)`; return if `0` | check unit eligibility |
| `0x005531f4..0x00553205` | if `unit != 0` and `([unit+0xc4] >> 4) & 1 != 0`: return | skip units with flag `0x10` |
| `0x00553206..0x00553214` | `FUN_00538410(ECX=ctx, EDX=unit); ret` | dispatch add-unit send |

## Verification

```sh
cd tools/emu
.venv/bin/python unit_send_add_if_visible.py --exe /path/to/game.exe --mutation-check
```
