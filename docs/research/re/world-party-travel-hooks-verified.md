<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# World Party and Travel Hooks Verification

Verified 13 functions referenced by `components/game/world/party.cpp` and
`components/game/world/travel.cpp` directly against stock `game.exe` 1.14d via
`tools/emu/world_party_travel_hooks.py` (35 checks, 0 differ on 2026-12-27;
`--break` exits non-zero). Zero-MPQ replay in
`tests/game/test_world_party_travel_hooks.cpp` exercises 9 of 25 dumped rows
from `tests/world_party_travel_hooks_cases.inc` through real d2d `World`
methods (16 rows cover packet-subtype or hook-level guards verified directly in
the Python oracle), plus `World::leave_town` and `World::make_corpse` checks.

| Address | Size | Target role | Key ABI / behavior verified |
| --- | --- | --- | --- |
| `00535b10` | 59 | Has hostile player | `__fastcall(game, unit)`, `ret`; returns `0` for null game/unit or non-player, else calls `0x5538d0(game, 0x535af0, &ctx)` where `0x535af0` checks relation bit `8` (`0x55b300`) and sets boolean `1` |
| `00536580` | 189 | Free NPC vendor stock | `ebx=game`, `(npc_rec)`, `ret 4`; frees gamble nodes, stock inventory, and type-1 unit list, clears pointers |
| `005380d0` | 240 | Client room transition | `__fastcall(game, client)`, `ret`; leaves old room, handles unit bit 21, increments `+0x1b0`, fires level-change hooks |
| `00540100` | 117 | Create and prepend party | `ecx=game`, `ret`; allocates 12-byte node, assigns id via `0x5400b0`, prepends to `[ctrl+4]` |
| `00540180` | 156 | Disband party | `ebx=game`, `(party)`, `ret 4`; calls `0x5a5ff0` unhooked and `0x53df00` per member, frees member and party nodes |
| `00540320` | 310 | Add player to party | `__fastcall(game, dx=party_id)` + `(unit)`, `ret 4`; duplicate no-op, clears hostility both ways via `0x5a6080` unhooked |
| `0057f070` | 8 | Player death no-op | `__stdcall(a, b)`, `ret 8`; returns `1` |
| `0057f4f0` | 65 | Clear cursor item on corpse | `esi=player`, `ebx=item`, `ret`; notifies client, clears/marks/stores cursor item, updates unit |
| `0059d9d0` | 49 | Quest stairs warp walk | `ecx=ctx`, `ret`; walks room unit list and invokes `0x5550b0` on every type-5 warp tile |
| `005a5690` | 142 | Send S->C `0x5a` event `7` | `ecx=client`, `(arg1, type)`, `ret 8`; maps `type 0..12` to exact packet subtype byte at offset `+2` |
| `005a5ff0` | 12 | Broadcast leave buttons | `__fastcall(game, unit)`, `ret`; forwards `0x5538d0(game, 0x5a5cb0, unit)` |
| `005a6080` | 82 | Clear hostility one way | `__fastcall(game, unit_a)` + `(unit_b)`, `ret 4`; links relation via `0x55b140` and clears bit `8` via `0x55b260` |
| `006195a0` | 113 | Find destination warp tile | `__stdcall(room, warp_id, out_slot)`, `ret 0xc`; resolves dest room via `0x66ab00`, finds first type-5 unit matching `warp_id` |
