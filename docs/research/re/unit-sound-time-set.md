# SOUND: Unit sound_time setter (`FUN_004cab60`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004cab60` (48 bytes; cited in
`docs/research/re/collision.md` and `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004cab60` | `unit_sound_time_set` | 48 bytes (`0x004cab60..0x004cab8f`), `EAX`-implicit unit pointer, 1 stack dword (`RET 4`): aborts via the standard assert trio with line `0xcc6` when `EAX == 0`, otherwise stores `[ebp+8]` at `[eax+0x7c]`. Verified by `tools/emu/unit_sound_time_set.py --mutation-check` | not ported |

## `FUN_004cab60` (`unit_sound_time_set`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004cab60..0x004cab66` | `push ebp; mov ebp, esp; test eax, eax; jne 0x4cab86` | validate non-null unit pointer in `EAX` |
| `0x004cab67..0x004cab85` | `push 0xcc6; call 0x408090; push eax; push 0x6cc837; call 0x408a60; add esp, 0xc; push -1; call 0x681e09` | fatal assert line `0xcc6` and exit `-1` |
| `0x004cab86..0x004cab8f` | `mov ecx, [ebp+8]; mov [eax+0x7c], ecx; pop ebp; ret 4` | write `sound_time` field at `+0x7c` |

## Verification

```sh
cd tools/emu
.venv/bin/python unit_sound_time_set.py --exe /path/to/game.exe --mutation-check
```
