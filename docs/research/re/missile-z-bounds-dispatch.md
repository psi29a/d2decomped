# MISSILES: Missile z-bounds keep/despawn dispatch (`FUN_004d7fc0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004d7fc0` (57 bytes; cited in
`docs/research/re/missiles.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004d7fc0` | `missile_z_bounds_dispatch` | 57 bytes (`0x004d7fc0..0x004d7ff8`), `__thiscall int(ECX=missile)`, three `__stdcall` getters (`FUN_0064a730`, `missile_target_y` at `0x0064a780`, `motion_z` at `0x004da150`) and two tail jumps (`FUN_004d30c0`, `unit_despawn_cleanup` at `0x004cd390`). Negates `FUN_0064a730(missile)` to form the signed lower bound and compares `motion_z(missile)` signed against `[-height, target_y]`: tail-jumps to `FUN_004d30c0(missile)` when inside inclusive bounds, else `unit_despawn_cleanup(missile)`. Verified by `tools/emu/missile_z_bounds_dispatch.py --mutation-check` | not ported |

## `FUN_004d7fc0` (`missile_z_bounds_dispatch`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004d7fc0..0x004d7fdc` | `edi = -FUN_0064a730(esi)`; `ebx = missile_target_y(esi)`; `eax = motion_z(esi)` | fetch bounds and current missile z |
| `0x004d7fdd..0x004d7fe4` | `cmp eax, edi; jl`; `cmp eax, ebx; jg` | signed inclusive range check `[-height, target_y]` |
| `0x004d7fe5..0x004d7ff8` | restore regs, `ecx = esi`, `jmp 0x4d30c0` or `jmp 0x4cd390` | tail-call keep step or despawn cleanup |

## Verification

```sh
cd tools/emu
.venv/bin/python missile_z_bounds_dispatch.py --exe /path/to/game.exe --mutation-check
```
