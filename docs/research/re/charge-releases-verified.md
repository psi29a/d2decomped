# Charge-up release functions (verified against game.exe 1.14d)

Verified by `tools/emu/charge_releases.py` (2026-12-27: 113 checks, 0 differ) and
replayed in `tests/game/test_charge_releases.cpp` (`tests/charge_releases_cases.inc`).
All 14 target addresses are executed unhooked via direct `e.call(...)` under
Unicorn against stock `Game.exe` 1.14d.

## Verified addresses

| Address | Role | Convention | Key findings |
| --- | --- | --- | --- |
| `004c70d0` | Client 64-point nova launcher | `__fastcall(caster, target)` + `(row, second_row, skill, lvl, vel)`, `ret 0x14` | Request flags `0x3`, ORs `0x4` when `vel != 0`, toggles `^= 0x4000` each step for row `0xb0` (`diabfire`, 32/64 set). Offsets from `0x6dacc0`/`0x6dabc0`. Reads `[[target+0x2c]+0xc/+0x10]` for unit types 2 and 4..5, else `0x6488c0`/`0x648900`. Delegates to `0x4c7000` when `second_row != -1`. |
| `004f2260` | Client charge-up `prgcalc` selector | `__fastcall(unit, skill)` + `(lvl)`, `ret 4` | Invalid skill returns `0`. Requires charge-up mask (`[0x6ce270] == 4`) on row byte `+4`, valid `aurastate` (`+0x80`), valid `aurastat1` (`+0x54`), and non-null state list (`0x6256b0`); otherwise evaluates `+0x38` (`prgcalc1`). Clamps charge count from `0x625d00` to `[1, 3]`, evaluating `+0x38/+0x3c/+0x40`. |
| `004f29f0` | `cltprg 9` (scatter release) | `__fastcall(unit, skill)` + `(lvl)`, `ret 4` | Calls `0x4f21b0` and `0x4f2260`; falls back to `aurarange` (`+0x64`) when `prgcalc <= 0`. Uses target unit coords (`0x4648f0` -> `0x45adf0`/`0x45ae20`), else `0x4c52e0`. Calls `0x4f28a0`. |
| `004f2ac0` | Ring release path callback | `__fastcall(missile, seed_low)`, `ret` | No-op on null missile. Clamps frame count to `0x4d` (77) via `0x64a2b0`/`0x64a330` when `>= 0x4e`. Seeds missile `+0x20/+0x24` with `{seed_low, 666}` (`0x650e40`), sets path type `10`, frames, and invokes `0x649970`. |
| `004f2b20` | `cltprg 11` ring launcher | `ebx=skill, edx=seed_low` + `(unit, row, x, y, lvl, step)`, `ret 0x18` | Steps byte offset by `step * 4` while `< 0x100` over `0x6dbfe8`/`0x6dc0e8`, attaches callback `0x4f2ac0`, stores `param2 + 1` (`0x4efc20`, `Skills+0x14c`) in missile `data+0x28` (`0x64a710`). |
| `004f2be0` | Wobbling route path callback | `__fastcall(missile, seed_low)`, `ret` | Same frame clamp (`0x4d`) and seeding as `0x4f2ac0`. Walks `frames` 2-subtile steps from `0x6dc208`/`0x6dc1e8` using direction mapping `0x63e7a0` (`0x745600`), starting from `0x621dc0` direction. Flips turn sign and redraws `turn = (rand % 3) + 2` (`0x72d990`) when `i % 15 == 0` (`0x72d98c`). Writes int16 `(x, y)` pairs into `path+0x9c` (`0x6487d0`) and stores count via `0x648790`. |
| `004f2dd0` | `cltprg 83` wobble ring launcher | `ebx=skill, edx=seed_low` + `(unit, row, x, y, lvl, step)`, `ret 0x18` | Same as `0x4f2b20` using offset tables `0x6dc228`/`0x6dc328` and callback `0x4f2be0`. |
| `004f2e90` | `cltprg 10` (nova release) | `__fastcall(unit, skill)` + `(lvl)`, `ret 4` | Validates skill, missile (`0x4f21b0`), and target (`0x4648f0`), computes velocity via `0x663270` (`Missiles.txt` at `0x96c794`/`0x96c79c`, stride `0x1a4`, `+0x9a + (+0x9b * lvl) / 8`), and calls `0x4c70d0` with `second_row = -1`. |
| `004f2f20` | `cltprg 11` (ring release) | `__fastcall(unit, skill)` + `(lvl)`, `ret 4` | Validates skill, missile, target. Step is `0x4f2260`, falling back to `aurarange` (`+0x64`) when `<= 0`. Calls `0x4f2b20`. |
| `004f2fe0` | `cltprg 83` (wobble ring release) | `__fastcall(unit, skill)` + `(lvl)`, `ret 4` | Same as `0x4f2f20`, calling `0x4f2dd0`. |
| `004f3290` | `cltprg 15` spread launcher | `eax=count, edx=seed_low` + `(unit, x, y, skill, lvl, row)`, `ret 0x18` | Fires `0` missiles when `count <= 0`. Otherwise loops `count` times drawing `dx, dy = (rand % 40) - 20` (rewriting `(0, 0)` to `(20, 0)`), writes `seed.low` to `data+0x28` (`0x64a710`) and `((dy & 0xffff) << 16) \| (dx & 0xffff)` to `data+0x2c` (`0x64a760`). |
| `004f33b0` | `cltprg 14` (at target) | `__fastcall(unit, skill)` + `(lvl)`, `ret 4` | Validates skill, missile (`0x4f21b0`), and target pair (`0x4c52e0`), then calls `0x4c5470(unit, row, skill, lvl)`. |
| `004f3430` | `cltprg 15` (spread release) | `__fastcall(unit, skill)` + `(lvl)`, `ret 4` | Validates skill, missile, and target pair (`0x4c52e0`). Uses `0x4f2260` directly with no fallback; returns `0` when count `<= 0`. Seeds `0x4f3290` with `target_x` in `EDX`. |
| `005d3cf0` | Server charge-up `srvmissile` pick | `__fastcall(unit, skill)`, `ret` | Invalid skill returns `-1`. Reads sign-extended `srvmissilea` (`+0x48`) when not a charge skill or when state/stat/list checks fail; otherwise clamps `0x625d00` count to `[1, 3]` and returns sign-extended `+0x48/+0x4a/+0x4c`. |

## Fixes in `components/game/fight/states.cpp` (`Fight::prg`)

Disassembling the server release handlers (`005d3f90`, `005d4e70`, `005d4f40`,
`005d5010`, `005d5080`) alongside the client release table above turned up
several mismatches in `Fight::prg`:

- Clamp `count` to `[1, 3]` before indexing `skill.prgcalc`, and remove the
  non-existent fallback to `skill.prgcalc[0]` shared across all release kinds.
- Step the caster's seed for `kReleaseSpread` (`005d5080`) before the missing
  missile early return, matching `005d3f90`/`005d4e70`/`005d4f40`.
- `kReleaseScatter` (`005d3f90`) falls back to `skill.aurarange` when
  `prgcalc[clamped - 1] == 0`, and fires 0 missiles when `radius <= 0`.
- `kReleaseAtTarget` (`005d5010`) requires `lvl > 0`.
- `kReleaseSpread` (`005d5080`, `004f3430`/`004f3290`) uses
  `prgcalc[clamped - 1]` with no fallback and fires 0 missiles when `<= 0`.
- `kReleaseMissileAtUnits` / `kReleaseMissileAtUnitsSecondScan` fall back to
  `skill.aurarange` when `prgcalc[clamped - 1] <= 0` (matching `004f2f20` and
  `004f2fe0`).
