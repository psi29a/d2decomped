# Strike and corpse skill hooks (verified against game.exe 1.14d)

Verified by `tools/emu/strike_hooks.py` (2026-12-27: 65 checks, 0 differ);
a subset (2 rows: Charged Strike and Lightning Strike) is replayed in
`tests/game/test_strike_hooks.cpp` (`tests/strike_hooks_cases.inc`). The
remaining 14 dump rows (Psychic Hammer, Dragon Talon, Find Item bucket tiers,
Power Strike) and hook-only helpers (`0057dca0`, `0057e240`, `005d81c0`,
`005d8470`) are covered directly by `tools/emu/strike_hooks.py`.
All 10 target addresses execute unhooked via direct `call(...)` under Unicorn
against stock `Game.exe` 1.14d.

## Verified addresses

| Address | Role | Convention | Key findings |
| --- | --- | --- | --- |
| `004f2060` | `cltdo 3` (Psychic Hammer) | `__fastcall(unit, skill)` + `(lvl)`, `ret 4` | Requires target unit (`0x4648f0`), neither unit nor target in town (`0x61ab00`), target type `<= 1`, and `0x465c60(unit, target) != 0`; sets `unit+0xc4 \|= 0x40` only on success. |
| `004f20c0` | `cltst 6` (Dragon Talon) | `__fastcall(unit, skill)` + `(lvl)`, `ret 4` | Validates skill and selected skill node (`0x620250`); writes `0` when no target, else `calc1` (`+0x138`), into skill `+0x18` (`0x644560`). |
| `004f48f0` | `cltdo 19` (Charged Strike) | `__fastcall(unit, skill)` + `(lvl)`, `ret 4` | Requires target (`0x4648f0`) and missile row (`0x4f21b0`, `< [tables+0xb6c]`). Spawns `calc1` missiles with flags `0x21`, callback `0x4e2ed0`, index at `+0x58`, starting at `target` and aiming at `2 * target - unit`. |
| `004f4d90` | `cltdo 22` (Lightning Strike) | `__fastcall(unit, skill)` + `(lvl)`, `ret 4` | Validates skill, missile (`0x4f21b0`, `< [tables+0xb6c]`), and target (`0x4648f0`). Picks chain target via `0x4c5eb0(unit, target_x, target_y, calc1, 3, target+0xc, 0)`; spawns flags `0x20` missile at the struck target's coords, aimed at chain target coords, with `data+0x28 = calc2` (`0x64a710`). |
| `0057dca0` | Max claw `0x15c` stat helper (`SUnitDmg.cpp`) | `eax=unit`, `ret` | Returns `0` for null unit. Reads equipped items in slots 4 and 5 (`0x63bde0`), scans up to `0x20` entries from `0x6261d0(unit, 0x15c, buf, 0x20)`, and keeps the maximum value whose param matches either slot via `0x629bb0`. When `param == 0` (unsigned 16-bit), it unconditionally overwrites the running maximum without comparing. |
| `0057e240` | Spot skill damage builder (`SUnitDmg.cpp`) | `__fastcall(unit, skill)` + `(lvl, hit_rec)`, `ret 8` | Remaps to `(ecx=unit, edx=hit_rec, skill, lvl)` for both `0x56e170` (physical) and `0x56e0c0` (elemental). |
| `005d81c0` | `srvdo 69` (Find Potion) | `__fastcall(game, unit)` + `(skill, lvl)`, `ret 8` | Checks corpse (`0x645590`) and state `0x76` clear (`0x639df0`); sets state `0x76` (`0x639db0`) and calls `0x64c040` before rolling `rand(100) < calc1`. On hit, calls `0x5d8100` and `0x56dab0(game, corpse, code, 2)`. Returns `1` on miss as well as hit once searched. |
| `005d8470` | Double/Bash odd-frame step | `__fastcall(game, unit)` + `(skill, lvl)`, `ret 8` | On even `unit+0x38 >> 8`, calls `0x5d7ea0` and `0x57d4f0` on the original target. On odd frame, sets `unit+0xc4 \|= 0x40`, retargets via `0x56bd10` (filter `0x20003`, range `0x56e510`), calls `0x620c10`, then `0x5d7ea0` and `0x57d4f0` on the new target. |
| `005d8780` | `srvdo 72` (Find Item) | `__fastcall(game, unit)` + `(skill, lvl)`, `ret 8` | Checks corpse (`0x6455e0`) and state `0x76` clear; marks state `0x76` and calls `0x64c040`, then returns `0` if `rand(100) >= calc1`. On hit, draws a second `rand(100)` against `Param1..Param4` (`+0x148..+0x154`) to pick tier `1..4` and calls `0x5a8000(game, corpse, unit, tier)`. |
| `005da940` | Power Strike start | `__fastcall(game, unit)` + `(skill, lvl)`, `ret 8` | Rolls hit (`0x57ec10`), sets physical bonus to `calc1` (`+0x138`), sets `rec+0x65` to `etype` (`+0x1dc`) when `> 0` and `calc4` (`+0x144`) `> 0`, calls `0x56e0c0`, and applies `0x57dbf0` with skill byte `+0x1a5`. |
