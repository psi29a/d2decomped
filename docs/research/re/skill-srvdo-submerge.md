# Server skill srvdo 94 Submerge (`FUN_005cc1f0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005cc1f0` (48 bytes; cited in `docs/research/re/skill-functions.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005cc1f0` | `skill_srvdo_submerge` | 48 bytes (`0x005cc1f0..0x005cc21f`), `__fastcall` (`EDX` = unit, 2 unused stack args), `RET 8`, one callee (`FUN_00621810`). Server counterpart of `FUN_004e0c60`: calls `FUN_00621810(unit, &frame, &total)`, unconditionally clears `byte [unit+0x4e] = 0`, zeroes `dword [unit+0x3c]` when signed `frame <= 0`, and returns `1`. Verified by `tools/emu/skill_srvdo_submerge.py --mutation-check` | not ported |

## `FUN_005cc1f0` (`skill_srvdo_submerge`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005cc1f0..0x005cc206` | `FUN_00621810(EDX, &frame, &total)` | query unit animation frame |
| `0x005cc207..0x005cc21f` | `byte [esi+0x4e] = 0`; if `frame <= 0` then `dword [esi+0x3c] = 0`; return `1` (`RET 8`) | clear flag byte and reset +0x3c on non-positive frame |

## Verification

```sh
cd tools/emu
.venv/bin/python skill_srvdo_submerge.py --exe /path/to/game.exe --mutation-check
```
