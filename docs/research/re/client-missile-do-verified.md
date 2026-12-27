# Client missile launcher functions (verified against game.exe 1.14d)

Verified by `tools/emu/client_missile_do.py` (2026-12-27: 120 checks, 0 differ);
a subset (10 cases) is replayed in `tests/game/test_client_missile_do.cpp`
(`tests/client_missile_do_cases.inc`, with 14 dump rows oracle-only and no C++
replay for Shock Field). All 10 target addresses execute unhooked
via direct `call(...)` under Unicorn against stock `Game.exe` 1.14d.

## Verified addresses

| Address | Role | Convention | Key findings |
| --- | --- | --- | --- |
| `004c5390` | Fan direction upscaler | `__fastcall(&dx, &dy)`, `ret` | Multiplies `(dx, dy)` by 4 when `dx^2 + dy^2 < 4`, then doubles when `dx^2 + dy^2 < 16`. |
| `004c53d0` | Fan perpendicular step | `__fastcall(&dx, &dy)`, `ret` | Sets `(dx, dy)` to `(dy, -dx)`, halving both toward zero while `dx^2 + dy^2 > 3`. |
| `004f16f0` | Shared wind missile launcher | `__fastcall(unit, count)` + `(row, skill, lvl, rate, first, spin)`, `ret 0x18` | Returns `0` if `0x4c52e0` fails. With `first != 0`, decrements `count` and spawns one straight missile via `0x4c5420`. Spawns remaining missiles with flags `0x21` (OR `0x2000` when `spin != 0`), callback `0x4e2ed0`, index at `+0x58`. Reads `[[unit+0x2c]+0xc/+0x10]` for unit types 2 and 4..5, else `0x6488c0`/`0x648900`. Calls `0x649030(path, 0)` when `spin != 0`, and `0x621780(missile, rate)` on every spawned missile. |
| `004f1850` | `cltdo 67` (Firestorm) | `__fastcall(unit, skill)` + `(lvl)`, `ret 4` | Validates skill, missile (`0x4f21b0`, `< [tables+0xb6c]`), sets `unit+0xc4 \|= 0x40`, checks `calc1 > 0`, calls `0x4f16f0` with `rate = 0x200`, `first = 1`, `spin = 0`. |
| `004f18f0` | `cltdo 68` (Twister) | `__fastcall(unit, skill)` + `(lvl)`, `ret 4` | Same gates as `0x4f1850`; calls `0x4f16f0` with `rate = 0x100`, `first = 0`, `spin = 1`. |
| `004f1990` | `cltdo 69` (Tornado) | `__fastcall(unit, skill)` + `(lvl)`, `ret 4` | Same gates as `0x4f1850`; calls `0x4f16f0` with `rate = 0x200`, `first = 0`, `spin = 1`. |
| `004f1f20` | `cltprg 91` (Volcano) | `__fastcall(unit, skill)` + `(lvl)`, `ret 4` | Validates skill and target pair (`0x4c52e0`). Request flags `1`; spawns `cltmissilea` (`+0xea`) and `cltmissileb` (`+0xec`) independently when in `[0, [tables+0xb6c])`. Sets `cltmissileb` `data+0x28 = unit+0x28` (`0x64a710`). Returns `1` even if neither row is valid. |
| `004f2340` | `cltdo 5` (Shock Field) | `__fastcall(unit, skill)` + `(lvl)`, `ret 4` | Validates skill, sets `unit+0xc4 \|= 0x40`, validates missile (`0x4f21b0`), requires `0x4f2260 > 0`, evaluates `aurarange` (`+0x64`), calls `0x4c7700(unit, row, count, radius, skill, lvl)`. |
| `004f4610` | `cltdo 17` (fan shot) | `__fastcall(unit, skill)` + `(lvl)`, `ret 4` | Sets `unit+0xc4 \|= 0x40` before validating skill. Picks `cltmissilea` (`+0xea`), or `cltmissileb` (`+0xec`) when valid and `0x623c60() != 1`. Computes step via `0x4c5390` then `0x4c53d0`, starting at `target - trunc(step * count / 2)`. Spawns `count` missiles with flags `0x820` and `calc2` (`+0x13c`) at request `+0x44`. |
| `004f47b0` | `cltdo 18` (Guided Arrow / Bone Spirit) | `__fastcall(unit, skill)` + `(lvl)`, `ret 4` | Validates skill, sets `unit+0xc4 \|= 0x40`, validates target pair (`0x4c52e0`) and missile (`0x4f21b0`). Uses flags `0x20` and `data+0x28 = 1` with target unit (`0x4648f0`), else `0x420` and `data+0x28 = 2`. Packs `data+0x2c` using `movsx` + `add`: `((int16(dy) << 16) + int16(dx))` (e.g., `dx = -5, dy = -4` produces `0xfffbfffb`, not `0xfffcfffb`). |

## Fix in `components/game/fight/missiles.cpp`

- `cltdo 68` (Twister, `004f18f0`) passes `anim_rate = 0x100` to `0x621780`.
  `Fight::fire` previously left `anim_rate = 0` for `cltdo 68`, falling back
  to the missile row's `AnimSpeed * 16` in `apps/d2d/render/world_view.cpp`.
  Updated to pass `0x100` for `clt_do_func == 68` alongside `0x200` for `67`/`69`.
