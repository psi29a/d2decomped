# Pet, summon, and vine hooks (verified against game.exe 1.14d)

Verified by `tools/emu/pets_hooks.py` (2026-12-27: 169 checks, 0 differ); all
14 frozen dump rows (`tests/pets_hooks_cases.inc`) are replayed in
`tests/game/test_pets_hooks.cpp` across `Fight::pet_cast` (Vine Attack,
CorpseCycler, Death Sentry `cltdofunc 78`), `Fight::golem_blast` (Fire Golem
death FX), and `Fight::pets_turn` (`DruidWolf` class-ID dispatch). The
remaining 5 oracle-only functions (`004f0c20`, `005751a0`, `005ded00`,
`00621ce0`, `0063a2b0`) plus the internal `0x5c`-byte create struct assertions
of `005d1c30` are covered directly by `tools/emu/pets_hooks.py`. All 11 target
addresses execute unhooked via direct `call(...)` under Unicorn against stock
`Game.exe` 1.14d.

Commit 1 on this branch gates Death Sentry `cltdofunc 78` `prgsound` queueing
in `Fight::pet_cast` (`components/game/fight/pets.cpp`) on `cltmissilea` being
present in `game_data->missiles`, matching `004f0cd0`.

## Verified addresses

| Address | Role | Convention | Key findings |
| --- | --- | --- | --- |
| `004ad0c0` | Fire Golem death FX (`goboom`) | `__fastcall(unit, unused)` + `(arg1)`, `ret 4` | Exits early if `arg1 == 0`, if `unit != 0 && unit+0x10 != 0`, or if frame from `0x621810` is `!= 4`. On frame `4`, spawns 5 client missiles (row `0x52`, `p5=0`, `p6=1`) via `0x4cdb40` at `(x,y)`, `(x+1,y+1)`, `(x+1,y-1)`, `(x-1,y+1)`, `(x-1,y-1)` and plays sound `0x99a` via `0x4b9a00`. |
| `004f0c20` | Corpse Explosion client start | `__fastcall(unit, unused)` + `(unused)`, `ret 4` | Returns `0` if `0x620250(unit)` or `0x4648f0(unit)` is null. For unit types `2`, `4`, or `5`, reads `[path+0xc]` and `[path+0x10]` directly; otherwise calls `0x6488c0`/`0x648900` (falling back to `0` if path is null), saving `(x, y)` into skill `+0x18`/`+0x1c` (`0x644560`/`0x6445a0`). |
| `004f0cd0` | `cltdo 78` (Death Sentry CE) | `__fastcall(unit, skill_id)` + `(lvl)`, `ret 4` | Bounds-checks `skill_id` against `[tables+0xba0]` (stride `0x23c` at `[tables+0xb98]`). Reads saved `(x, y)` via `0x6444a0`/`0x6444d0` (returns `0` if either is `0`). Spawns `cltmissilea` (`+0xea`, `< [tables+0xb6c]`), returning `0` if spawn returns `0`; plays `prgsound` (`+0x10e`, when `> 0`) on the returned missile handle; then spawns `cltmissileb` (`+0xec`, `< [tables+0xb6c]`). |
| `005751a0` | Pet death list & merc notify | `__fastcall(game, owner)` + `(pet_unit)`, `ret 4` | Asserts (`0x6cc837:0x2a0`, exit `-1`) if `0x6221a0(owner)` is null. Uses `pet_id = -1` if `pet_unit == 0`. Returns if `[player_data+0x44]` is null. Calls `0x574a20(owner, pet_id)` for `pet_type`; if `!= 7`, calls `0x5750e0(game, owner, pet_id, 0)`. When `0 <= pet_type < [tables+0xbf0]`, walks bucket `pet_type * 12`; on match (only), sets `[node] \|= 1`, calls `0x6637b0(pet_unit)`, `0x5531c0(owner, 0x6e15d8, 0x2ba)` (leaving cost on stack for `0x53e0e0`). Always calls `0x5538d0(game, 0x574410, ctx)` with `ctx[0] = pet_id`, `ctx[1..6] = 0` when in bounds, even if no node matched. |
| `005d1c30` | Vine Attack missile launcher | `eax=unit, edi=game, ebx=count` + `(missile_id, skill_id, lvl)`, `ret 0xc` | Zeroes `0x5c`-byte create struct (`0x681ef0`), sets `flags=3`, `owner=unit`, `missile_id`, `skill_id`, `lvl`, callback `0x5c9290`. Calls `0x56d2c0(game, unit, &tx, &ty)` (returns `0` on failure). Spawns `count` missiles via `0x59fa30` with index `k` at `+0x58` and 4-way heading `(0,1), (0,-1), (1,0), (-1,0)` indexed by `k & 3` (`0x6e3254`/`0x6e3264`). |
| `005d1cd0` | `srvdo 130` (Vine Attack) | `__fastcall(game, unit)` + `(skill_id, lvl)`, `ret 8` | Bounds-checks `skill_id` (`< [tables+0xba0]`) and `srvmissilea` (`+0x48`, `> 0` and `< [tables+0xb6c]`). Sets `unit+0xc4 \|= 0x40` before evaluating `calc1` (`+0x138`) via `0x646ca0`; returns `0` if `<= 0`. Calls `0x5d1c30` and unconditionally returns `1` regardless of `0x56d2c0`'s result. |
| `005d2a10` | `srvst 63` (CorpseCycler) | `__fastcall(game, unit)` + `(skill_id, lvl)`, `ret 8` | Requires non-null monster `unit` (`[unit] == 1`), valid `skill_id` and `srvmissilea` (`+0x48`), non-null owner (`0x58f0d0`), non-null corpse (`0x553540`), and state `0x76` clear (`0x639df0`). Sets state `0x76` to `1` (`0x639db0`), calls `0x64c040(corpse)`, spawns flags-`0` missile via `0x59fa30`, and calls `0x571aa0(unit, corpse, skill_id, 1, 0, 0, 0)`. |
| `005ded00` | Pet approach wrapper | `__fastcall(game, unit)` + `(arg1, arg2)`, `ret 8` | Forwards `(game, unit, arg1, 0xf, 0, 0, 1, arg2)` directly to `0x5deb60` (`ret 0x18`) and returns its result unchanged. |
| `005ed710` | `DruidWolf` AI think dispatch | `__fastcall(game, unit)` + `(ai_param)`, `ret 4` | Tail-jumps to Spirit Wolf think `0x5ecee0` when `unit != 0 && [unit+4] == 0x1a4`; otherwise tail-jumps to Fenris (Dire Wolf) think `0x5ed2a0`. |
| `00621ce0` | Set/clear rider unit | `__stdcall(unit, rider_target)`, `ret 8` | Non-null `rider_target` calls `0x621c30(esi=unit, ebx=[target+0xc], [target])`. Null `rider_target` clears `unit+0x94`/`+0x98`; if `unit+0x5c != 0`, clears state `0x62` (`0x639db0`), fetches stat list (`0x6256b0`), and if non-null detaches (`0x6277e0`) and frees (`0x626cd0`) it; then clears `unit+0xc8 &= ~0x400`. |
| `0063a2b0` | Progressive state check | `__stdcall(unit)`, `ret 4` | Loads `[tables+0xdc]` into `ebx`, `unit` into `eax`, calls `0x63a130`, and returns its result unchanged. |
