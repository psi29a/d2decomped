# Unit sound field +0x74 setter (`FUN_004cab00`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004cab00` (48 bytes; cited in `docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004cab00` | `unit_set_sound_field74` | 48 bytes (`0x004cab00..0x004cab2f`), custom convention (`EAX` = unit, 1 stack arg), `RET 4`. Asserts with line `0xcb0` and exits `-1` when `EAX` is null; otherwise stores the 32-bit stack argument at `[EAX+0x74]`. Verified by `tools/emu/unit_set_sound_field74.py --mutation-check` | not ported |

## `FUN_004cab00` (`unit_set_sound_field74`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004cab00..0x004cab25` | `test eax, eax`; null path asserts line `0xcb0` via `0x408090` / `0x408a60` and calls `0x681e09(-1)` | null-unit guard |
| `0x004cab26..0x004cab2f` | `mov ecx, [ebp+8]`; `mov [eax+0x74], ecx`; `ret 4` | write dword at `unit+0x74` |

## Verification

```sh
cd tools/emu
.venv/bin/python unit_set_sound_field74.py --exe /path/to/game.exe --mutation-check
```
