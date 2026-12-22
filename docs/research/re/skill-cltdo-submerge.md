# Client skill cltdo 52 Submerge (`FUN_004e12f0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004e12f0` (48 bytes; cited in `docs/research/re/skill-functions.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004e12f0` | `skill_cltdo_submerge` | 48 bytes (`0x004e12f0..0x004e131f`), `__thiscall` (`ECX` = unit, 1 unused stack arg), `RET 4`, one callee (`FUN_00621810`). Calls `FUN_00621810(unit, &frame, &total)`, unconditionally clears `byte [unit+0x4e] = 0`, zeroes `dword [unit+0x3c]` when signed `frame <= 0`, and returns `1`. Verified by `tools/emu/skill_cltdo_submerge.py --mutation-check` | not ported |

## `FUN_004e12f0` (`skill_cltdo_submerge`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004e12f0..0x004e1306` | `FUN_00621810(ECX, &frame, &total)` | query unit animation frame |
| `0x004e1307..0x004e131f` | `byte [esi+0x4e] = 0`; if `frame <= 0` then `dword [esi+0x3c] = 0`; return `1` (`RET 4`) | clear flag byte and reset +0x3c on non-positive frame |

## Verification

```sh
cd tools/emu
.venv/bin/python skill_cltdo_submerge.py --exe /path/to/game.exe --mutation-check
```
