# Client cast sight functions verified against game.exe 1.14d

Checks for issue #1271 covering client-side cast sight helpers in
`components/game/fight/client_casts.cpp`. Entries in the table below are in
address order.

| Address | Function | Oracle | Test | Notes |
|---|---|---|---|---|
| `004f2790` | Mind Blast ring (`cltdo 8`) | `tools/emu/client_casts.py` | `tests/game/test_client_casts.cpp` | Bounds-checks skill id, checks `cltmissilea >= 0` and `cltmissileb >= 0`, spawns `cltmissilea` with flags `1`, sets submissile `cltmissileb` and count `aurarange`. |
| `004f3530` | Curse ring (`cltdo 30`) | `tools/emu/client_casts.py` | `tests/game/test_client_casts.cpp` | Bounds-checks skill id and `cltmissilea`, spawns `0xbf` (`cursecenter`) with flags `1`, sets submissile `cltmissilea` and count `max(aurarange - 3, 2)`. |
| `004f3810` | Teeth / Bone Spear start (`cltst 19`) | `tools/emu/client_casts.py` | `tests/game/test_client_casts.cpp` | Bounds-checks skill id and `cltmissilec` (`+0xee`) before calling `004f3680`. |
| `004f3870` | Corpse skill start | `tools/emu/client_casts.py` | `tests/game/test_client_casts.cpp` | Checks skill info (`00620250`), target (`004648f0`), and usable corpse (`00645510`), then saves corpse `(x, y)` via `00644560`/`006445a0`. |
| `004f38d0` | Raise corpse (`cltdo 31`) | `tools/emu/client_casts.py` | `tests/game/test_client_casts.cpp` | Bounds-checks skill id and missile from `004f21b0`, spawns flags `0x2001` at saved corpse spot, and clears saved `(x, y)`. |
| `004f3c80` | Corpse Explosion wrapper (`cltdo 32`) | `tools/emu/client_casts.py` | `tests/game/test_client_casts.cpp` | Loads saved corpse `(x, y, class)` and forwards to `004f3a60` when `00620250` returns non-null. |
| `004f3ce0` | Poison Explosion (`cltdo 33`) | `tools/emu/client_casts.py` | `tests/game/test_client_casts.cpp` | Bounds-checks skill id, `cltmissilea`, and `corpse.type < [tables+0xa80]`; spawns `cltmissilea` flags `0x2001` and optional `cltmissilec` (level `2`). |
| `004f3e50` | Poison Explosion wrapper (`cltdo 33`) | `tools/emu/client_casts.py` | `tests/game/test_client_casts.cpp` | Loads saved corpse `(x, y, class)` and forwards to `004f3ce0` when `00620250` returns non-null. |
| `004f4000` | Revive start (`cltst 24`) | `tools/emu/client_casts.py` | `tests/game/test_client_casts.cpp` | Bounds-checks skill id, checks monster target and `00451fe0` (`MonStats2` lookup), selects `cltmissileb` (size 1), `cltmissilec` (size 3), or `cltmissilea` (else), bounds-checks missile id, and spawns flags `0x2000`. |

## Fixes found

- `Fight::revive_sight` (`004f4000` -> `00451fe0`) and `Fight::corpse_sights` (`cltdo 32`: `004f3c80` -> `004f3a60` -> `00451fe0`, bounds check at `0x451fea`) previously checked `corpse.type < 0` without checking `std::size_t(corpse.type) >= game_data->monsters.types.size()`.
- `Fight::corpse_sights` (`cltdo 32`) previously dereferenced `*level` without checking `!level`.

## How to re-check

```sh
uv --directory tools/emu run --offline python client_casts.py
uv --directory tools/emu run --offline python client_casts.py --break
diff -u tests/client_casts_cases.inc <(uv --directory tools/emu run --offline python client_casts.py --dump)
cmake --build build -j 6 --target test_client_casts
ctest --test-dir build -R '^test_client_casts$' --output-on-failure
```
