# UNIT: Missile candidate target unit filter (`FUN_004ccf40`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004ccf40` (111 bytes, `UNIT/UNIT/?`;
cited in `docs/research/re/missiles.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004ccf40` | `missile_target_unit_filter` | 111 bytes (`0x004ccf40..0x004ccfae`), custom register convention (`ESI=target`, `EBX=row`, `EDI=owner`, stack `missile`), `RET 4`, three callees (`FUN_00639df0`, `FUN_0064a470`, `FUN_00465c60`). Rejects (`0`) when `target == 0` or either bit `3` (`0x08`) or bit `2` (`0x04`) of `[target+0xc4]` is clear. When `byte [row+0x188] != 0`, rejects if `FUN_00639df0(target, 0x56) != 0`. Rejects if `FUN_0064a470(missile, target) != 0`. When `owner != 0`, calls `FUN_00465c60(ECX=owner, EDX=target)` and rejects if that returns `0` while `byte [row+0x187] == 0`. Otherwise returns `1`. Verified by `tools/emu/missile_target_unit_filter.py --mutation-check` | not ported |

## `FUN_004ccf40` (`missile_target_unit_filter`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004ccf40..0x004ccf67` | require `ESI != 0` and both bit `3` and bit `2` of `[ESI+0xc4]` set | basic targetability flag gate |
| `0x004ccf68..0x004ccf8a` | optional `FUN_00639df0(ESI, 0x56)` if `[EBX+0x188]!=0`; then `FUN_0064a470(missile, ESI)` | state `0x56` exclusion and range check |
| `0x004ccf8b..0x004ccfae` | if `EDI != 0`: `FUN_00465c60(EDI, ESI)`, reject if `0` and `[EBX+0x187]==0`; else return `1` | owner hostility / friendly-fire gate |

## Verification

```sh
cd tools/emu
.venv/bin/python missile_target_unit_filter.py --exe /path/to/game.exe --mutation-check
```
