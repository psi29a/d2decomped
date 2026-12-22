# Unit sound flag byte setter (`FUN_004caaa0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004caaa0` (48 bytes; cited in `docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004caaa0` | `unit_set_sound_flag_byte` | 48 bytes (`0x004caaa0..0x004caacf`), custom convention (`EAX` = unit, 1 stack arg), `RET 4`. Asserts with line `0xc9a` and exits `-1` when `EAX` is null; otherwise stores the low byte of the stack argument at `[EAX+0x70]`. Verified by `tools/emu/unit_set_sound_flag_byte.py --mutation-check` | not ported |

## `FUN_004caaa0` (`unit_set_sound_flag_byte`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004caaa0..0x004caac5` | `test eax, eax`; null path asserts line `0xc9a` via `0x408090` / `0x408a60` and calls `0x681e09(-1)` | null-unit guard |
| `0x004caac6..0x004caacf` | `mov cl, [ebp+8]`; `mov [eax+0x70], cl`; `ret 4` | write byte at `unit+0x70` |

## Verification

```sh
cd tools/emu
.venv/bin/python unit_set_sound_flag_byte.py --exe /path/to/game.exe --mutation-check
```
