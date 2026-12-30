<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Setup Hooks Verification

Verified 9 functions referenced by `components/game/fight/setup.cpp` directly
against stock `game.exe` 1.14d via `tools/emu/setup_hooks.py` (41 checks, 0
differ on 2026-12-27; `--break` exits non-zero). Zero-MPQ replay in
`tests/game/test_setup_hooks.cpp` exercises 12 of 28 dumped rows from
`tests/setup_hooks_cases.inc` through real d2d `Fight` methods (16 rows cover
hook-level or boundary checks verified directly in the Python oracle), plus
one built-in sequence-1 timing check and one `Fight::player_joins` game-seed
advancement check.

| Address | Size | Target role | Key ABI / behavior verified |
| --- | --- | --- | --- |
| `004b9e10` | 116 | Sound audible range check | `ecx=unit`, `ret`; calls `0x4e4160` unhooked for `dx^2 + (2*dy)^2 <= 490000.0` |
| `004c6660` | 22 | Client skill start trampoline | `__fastcall(unit, a)` + `(b, c)`, `ret 8`; forwards `0x4c6140(ecx=unit, eax=a, c, b)` |
| `004ca030` | 47 | Open Wounds `cltactivefunc 85` | `ecx=unit`, `ret 4`; when `tick > [0x7c78b0]`, advances gate by 5 and calls `0x4af890(unit, 1, 0)` |
| `004cb890` | 180 | Monster S1..S4 skill sound | `eax=unit`, `ebx=mode`, `ret`; gates on type `1`, row, mode `8..11`, sound `!= 0`, and `0xa84` 25-tick throttle |
| `004f0160` | 132 | Baal Taunt `cltstfunc 46` | `__fastcall(unit, skill_id)` + `(lvl)`, `ret 4`; gates on `cltmissilea` (`0x4f21b0`) and plays `prgsound` unplaced (`edx=0`) |
| `00532520` | 83 | Legacy save player init | `esi=unit`, `edi=client`, `(game)`, `ret 4`; runs exact init sequence and zeroes `pdata+0x50..0x5c` |
| `005337f0` | 85 | Save item list dispatcher | `__stdcall(a, ver, b, c, d)`, `ret 0x14`; `0x47` -> `0x533350`, `0x48..0x60` -> `0x5335e0`, else returns `1` |
| `00580610` | 212 | Player HP regen tick | `esi=unit`, `ret`; clamps at `max_life` (dropping state `0x64`), floors at `256`, syncs stat `0x160` when delta `> 4` |
| `00663410` | 161 | Sequence step event scanner | `__stdcall(seq, cur, prev, om, of, od, oe)`, `ret 0x1c`; zero callees, scans `(prev>>8)+1..cur>>8` for last non-zero event |

## Fidelity Fix

- `components/game/fight/setup.cpp` (`Fight::monster_sounds`, `cltstfunc 46` /
  `004f0160`): Baal Taunt previously played `prg_sound` on the monster unit
  without checking `cltmissilea`. It now gates on
  `game_data->missiles.contains(skill->clt_missile_abc[0])` and cues with
  `key = 0` (`edx = 0` to `0x4b9a00`, no unit handle; matching
  `inferno_client_start` — `play_cues` still positions `unit == 0` cues at
  monster coordinates until `Cues::Cue` adds an unplaced flag).
