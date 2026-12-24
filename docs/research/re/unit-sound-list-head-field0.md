# Unit sound-list head field0 getter (`FUN_004ca990`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004ca990` (48 bytes; cited in `docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004ca990` | `unit_sound_list_head_field0` | 48 bytes (`0x004ca990..0x004ca9bf`), `__fastcall` (`ECX` = unit), plain `RET`. Asserts with line `0xc63` and exits `-1` when `ECX` is null; otherwise loads `node = [ECX+0x78]` and returns `[node]` if non-null, else `0`. Verified by `tools/emu/unit_sound_list_head_field0.py --mutation-check` | not ported |

## `FUN_004ca990` (`unit_sound_list_head_field0`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004ca990..0x004ca9b2` | `test ecx, ecx`; null path asserts line `0xc63` via `0x408090` / `0x408a60` and calls `0x681e09(-1)` | null-unit guard |
| `0x004ca9b3..0x004ca9bf` | `eax = [ecx+0x78]`; return `[eax]` if non-null else `0` | read first dword of head sound node |

## Verification

```sh
cd tools/emu
.venv/bin/python unit_sound_list_head_field0.py --exe /path/to/game.exe --mutation-check
```
