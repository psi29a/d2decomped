<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Death and Item-Cast Hooks Verification

Verified 11 functions referenced by `components/game/fight/deaths.cpp` and
`components/game/fight/item_casts.cpp` directly against stock `game.exe` 1.14d
via `tools/emu/deaths_item_hooks.py` (40 checks, 0 differ on 2026-12-27;
`--break` exits non-zero). Zero-MPQ replay in
`tests/game/test_deaths_item_hooks.cpp` exercises 13 of 30 dumped rows from
`tests/deaths_item_hooks_cases.inc` through real d2d `Fight` methods (17 rows
cover hook-level or null-pointer guards verified directly in the Python oracle).

| Address | Size | Target role | Key ABI / behavior verified |
| --- | --- | --- | --- |
| `0046b680` | 129 | Blood Raven client death FX | `ecx=unit`, `ret`; spawns `0x11c` (`0x64a710` tag `50` if non-null), `0x128`, `0x125` with `flags=0`, `level=1` |
| `0046b9a0` | 170 | Mephisto client death FX | `ecx=unit`, `ret`; spawns `0x12b` (`0x64a710`/`0x64a760` tags `75`/`75` if non-null), `0x166`, `0x132` with `flags=0`, `level=1` |
| `0046ba50` | 58 | Andariel client death FX | `ecx=unit`, `ret`; spawns `0x133` with `flags=0`, `owner=src=unit`, `level=1` |
| `004ad510` | 212 | MonUMod client death hook | `__fastcall(unit, umod)` + `(arg1)`, `ret 4`; `umod=0x12,arg1=0` early skip, `0x2a` nova `0x5a`, `out_mode==4` branches `0xa` cloud `0x9b` and `0x12` nova `0xc2` |
| `004f2720` | 109 | `cltdofunc 7` (Dragon Tail) | `__fastcall(unit, skill_id)` + `(lvl)`, `ret 4`; checks target, skill bounds, client missile id, calls `0x4c5470`, sets `[unit+0xc4] \|= 0x40` |
| `005404f0` | 28 | Party alive counter | `__fastcall(_, unit)` + `(count_ptr)`, `ret 4`; increments `*count_ptr` when `unit != 0` and `0x5541b0(unit) == 0` |
| `005ca260` | 246 | `ItemEffect 151` (Chain Lightning) | `__fastcall(game, unit)` + `(skill_id, lvl)`, `ret 8`; validates skill & `srvmissilea`, sets `0x40`, evaluates `calc1`, computes target delta or `(0, 0)`, calls `0x56ecb0` and tags `+0x28` |
| `005fd9c0` | 80 | Item proc corpse retarget | `__fastcall(game, unit)` + `(a1, a2, out_type, out_id)`, `ret 0x10`; calls `0x553540`/`0x56e390`/`0x620c10`, writes `[picked]`/`[picked+0xc]` when `out_type != 0` |
| `005fda10` | 100 | Item proc last-striker fallback | `__fastcall(game, unit)` + `(u1, u2, out_type, out_id)`, `ret 0x10`; on null `0x553540`, calls `0x553010`/`0x620c10`, writes `(owner ? type,id : 6,-1)`, always returns `1` |
| `005fdd60` | 165 | Item proc cast at `(x, y)` | `__fastcall(caster, skill_id)` + `(lvl, x, y, flag)`, `ret 0x10`; checks null caster, null game, state `0x36`, `0x5fda80`, selects resolved `(out_x, out_y)` when `out_x != 0`, calls `0x571840` |
| `0063a320` | 28 | Corpse hide mask check | `__stdcall(unit)`, `ret 4`; loads `[tables+0xd4]` into `ebx`, `unit` into `eax`, tail-calls check via `0x63a130` |

## Fidelity Notes

- `components/game/fight/deaths.cpp` (`Fight::quest_death`) spawns
  `mephistodeathcontrol` once via `005dfdb0`'s server-driven path with default
  `clt_count = {0, 0}` and adds `mephistoholedelay` and `mephistodonotdraw` from
  `kSights`. The client-side hook `0046b9a0` additionally sets both `+0x28` and
  `+0x2c` to `75` (`0x4b`) on its client control missile.
- All other replayed behaviors match stock `game.exe` 1.14d: Blood Raven's
  `brdeathcontrol` receives `clt_count[0] == 50`, Dragon Tail lays its client
  sight missile, party alive counting excludes dead units, shatter deaths hide
  the corpse (`corpse_used`), and `Fight::item_cast` enforces corpse proximity
  (`ItemTarget 3`), last-striker fallback (`ItemTarget 4`), missile launch delta
  (`ItemEffect 151`), and the `uninterruptable` (`0x36`) gate.
