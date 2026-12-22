# Client skills: consume charge and scale down (`FUN_004f2160`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004f2160` (76 bytes; cited in
`docs/research/re/frontier-ring.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004f2160` | `skill_charge_consume_scale` | 76 bytes (`0x004f2160..0x004f21ab`), `__thiscall uint32(ECX=unit, stack0=unused)`, `RET 4`. Fetches context `ctx = FUN_00620250(unit)` (returns `0` if null) and checks `FUN_004648f0(unit)` (returns `0` if zero). Computes `rem = FUN_006444a0(ctx) - 1`; if signed `rem > 0`, calls `FUN_00644560(ctx, rem)` and `scale_down_percent(unit, 100)` (`FUN_004c76d0`). Returns `1`. Verified by `tools/emu/skill_charge_consume_scale.py --mutation-check` | not ported |

## `FUN_004f2160` (`skill_charge_consume_scale`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004f2160..0x004f2181` | `ctx = FUN_00620250(unit)`; `FUN_004648f0(unit)` | return `0` if context missing or gate fails |
| `0x004f2182..0x004f21a1` | `rem = FUN_006444a0(ctx) - 1`; if `rem > 0`: `FUN_00644560(ctx, rem)`, `FUN_004c76d0(unit, 0x64)` | update remaining count and scale animation position `+0x44` by 100% (resets position, not animation rate `+0x4c`; oracle checks the `FUN_004c76d0` call) |
| `0x004f21a2..0x004f21ab` | `mov eax, 1; ret 4` | return `1` |

## Verification

```sh
cd tools/emu
.venv/bin/python skill_charge_consume_scale.py --exe /path/to/game.exe --mutation-check
```
