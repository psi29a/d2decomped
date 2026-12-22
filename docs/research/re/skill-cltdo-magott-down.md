# Client skill cltdo 47 MagottDown (`FUN_004e0c60`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004e0c60` (48 bytes; cited in `docs/research/re/skill-functions.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004e0c60` | `skill_cltdo_magott_down` | 48 bytes (`0x004e0c60..0x004e0c8f`), `__thiscall` (`ECX` = unit, 1 unused stack arg), `RET 4`, one callee (`FUN_00621810`). Calls `FUN_00621810(unit, &frame, &total)`, unconditionally clears `byte [unit+0x4e] = 0`, zeroes `dword [unit+0x3c]` when signed `frame <= 0`, and returns `1`. Verified by `tools/emu/skill_cltdo_magott_down.py --mutation-check` | not ported |

## `FUN_004e0c60` (`skill_cltdo_magott_down`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004e0c60..0x004e0c76` | `FUN_00621810(ECX, &frame, &total)` | query unit animation frame |
| `0x004e0c77..0x004e0c8f` | `byte [esi+0x4e] = 0`; if `frame <= 0` then `dword [esi+0x3c] = 0`; return `1` (`RET 4`) | clear flag byte and reset +0x3c on non-positive frame |

## Verification

```sh
cd tools/emu
.venv/bin/python skill_cltdo_magott_down.py --exe /path/to/game.exe --mutation-check
```
