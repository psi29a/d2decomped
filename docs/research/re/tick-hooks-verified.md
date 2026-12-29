# Fight and tick hooks (verified against game.exe 1.14d)

Verified by `tools/emu/tick_hooks.py` (2026-12-27: 77 checks, 0 differ); all
12 frozen dump rows (`tests/tick_hooks_cases.inc`) are replayed in
`tests/game/test_tick_hooks.cpp` across `Fight::shrine_missiles` (Fire,
Exploding, and Poison shrines) and `Fight::skill_status` (restrict-form state
gate). The remaining 6 oracle-only functions (`004adce0`, `004c85b0`,
`00580280`, `0058f090`, `005c6dc0`, `0063a690`) are covered directly by
`tools/emu/tick_hooks.py`. All 10 target addresses execute unhooked via direct
`call(...)` under Unicorn against stock `Game.exe` 1.14d.

## Verified addresses

| Address | Role | Convention | Key findings |
| --- | --- | --- | --- |
| `004adce0` | Impregnate death client FX | `ecx=unit`, `ret` | For unit types `2`, `4`, or `5`, reads `[path+0xc]`/`[path+0x10]` directly; otherwise calls `0x6488c0`/`0x648900` (falling back to `0` if path is null). Spawns client missiles `0x75` and `0x221` (`p5=0`, `p6=1`) via `0x4cdb40`, then plays sound `0x99a` via `0x4b9a00`. |
| `004bd0c0` | Fire shrine client missiles | `__fastcall(shrine, player)` + `(unused)`, `ret 4` | Spawns 16 flags-`3` missiles (row `0x3e`) via `0x4cd540` with outer `dx` in `(5, -10, 15, -20)` and inner `dy` in `(5, -10, 15, -20)`. Reads player level stat `0xc` (`0x625480`) and clamps `clvl / 5` to `[1, 8]` on each spawn. |
| `004bd220` | Exploding shrine client missiles | `__fastcall(shrine, player)` + `(unused)`, `ret 4` | Spawns 6 flags-`0x520` missiles (row `0x2d`, `+0x08=shrine`, `+0x24=1`) aimed at `(-6,6), (-6,-6), (0,6), (0,-6), (6,6), (6,-6)` off the shrine coords, with level `clamp(clvl / 5, 1, 8)`. |
| `004bd360` | Poison shrine client missiles | `__fastcall(shrine, player)` + `(unused)`, `ret 4` | Same 6-offset flags-`0x520` burst as `004bd220`, using missile row `0x30` (choking gas potion) and level `clamp(clvl / 5, 1, 8)`. |
| `004c85b0` | Client Leap path start | `__fastcall(unit, skill_node)`, `ret` | Requires non-null `[unit+0x2c]` path and non-zero coords from `0x6444a0`/`0x6444d0`. Sets skill flags `0x1101` (`0x644660`), resets path (`0x648ce0`, `0x648c30`), targets `(x, y)` (`0x648ad0`), sets mode `9` (`0x648cf0`), computes velocity from `s16([monstats+0x34]) << 8` (type `1`, returns `0` if row null) or `u8([charstats+0x41]) << 8`, calls `0x648690(path, vel, 0x6dae58, 0x237)` and `0x649970(path, unit, 0)`. |
| `00580280` | Restore saved hand skills | `esi=unit, edi=saved_hands`, `ret` | Restores left (`+0x04`/`+0x0c`) then right (`+0x00`/`+0x08`) saved skills when non-zero: resolves node (`0x6439b0`), skips if already active (`0x620190`/`0x6201d0`) or if `0x647960` returns `2` or `7`, else calls `0x5701b0(unit, is_left, sid, item_id)`. |
| `0058f090` | Read monster owner type/id | `__fastcall(unit, out_type)` + `(out_id)`, `ret 4` | Runs with zero hooks. Writes `*out_type = -1` if `unit == 0`, `[unit] != 1`, or `[ai+0x28] == 0`; otherwise writes `*out_type = [ai+0x2c]` and `*out_id = [ai+0x30]`. |
| `005c6dc0` | Apply passive skill stats | `__fastcall(unit, stat_list)` + `(skill_row, skill_id, lvl)`, `ret 0xc` | Exits if `unit` or `stat_list` is null, or if `skill_row` lookup (`[tables+0xb98]`, stride `0x23c`, `< [tables+0xba0]`) fails. Iterates 5 `passivestat`/`passivecalc` slots (`+0x98`/`+0xa4`), skips out-of-range stat IDs (`< 0` or `>= [tables+0xbd4]`) and zero calc values, sets stat via `0x6270b0`, mirrors stat `0x44` to `0x45` via `0x627150`, and calls `0x623f50(unit, 0x6e30ac, 0x12c)`. |
| `0063a510` | Restrict-form state check | `ecx=unit`, `ret` | Loads `[tables+0x110]` into `ebx`, `unit` into `eax`, calls `0x63a130`, and returns its result unchanged. |
| `0063a690` | Drop-state mask check | `__stdcall(unit)`, `ret 4` | Loads `[tables+0x144]` into `ebx`, `unit` into `eax`, calls `0x63a130`, and returns its result unchanged. |
