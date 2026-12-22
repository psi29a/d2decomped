# COLLISION: Unit sound field +0x88 setter (`FUN_004caca0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004caca0` (51 bytes; cited in `docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004caca0` | `unit_sound_field_88_set` | 51 bytes (`0x004caca0..0x004cacd2`), custom `void(EAX=unit, val)`, `RET 4`. When `EAX == 0`, calls `assert_caller_address(0xd08)`, `FUN_00408a60(0x6cc837, caller, 0xd08)`, and `FUN_00681e09(-1)`. Otherwise stores `[EAX+0x88] = val`. Verified by `tools/emu/unit_sound_field_88_set.py --mutation-check` | not ported |

## `FUN_004caca0` (`unit_sound_field_88_set`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004caca0..0x004cacc5` | if `EAX == 0`: assert at line `0xd08` and `exit(-1)` | null-unit fatal assertion |
| `0x004cacc6..0x004cacd2` | `mov ecx, [ebp+8]; mov [eax+0x88], ecx; ret 4` | write dword to unit `+0x88` |

## Verification

```sh
cd tools/emu
.venv/bin/python unit_sound_field_88_set.py --exe /path/to/game.exe --mutation-check
```
