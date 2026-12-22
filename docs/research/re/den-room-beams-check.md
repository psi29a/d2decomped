# Den of Evil room beam trigger (`FUN_0046be60`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0046be60` (66 bytes; cited in `docs/research/re/quests.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0046be60` | `den_room_beams_check` | 66 bytes (`0x0046be60..0x0046bea1`), `__fastcall` (`ECX` = room pointer), plain `RET`. Asserts via `FUN_00408090`/`FUN_00408a60`/`FUN_00681e09(-1)` at line `0x344` if `ECX == 0`; otherwise queries `FUN_0061a1b0(room)` and, if level is `8` (Den of Evil) and `DAT_007a745c != 0`, calls `FUN_0046af70(room)`. Verified by `tools/emu/den_room_beams_check.py --mutation-check` | not ported |

## `FUN_0046be60` (`den_room_beams_check`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0046be60..0x0046be85` | `test esi, esi`; `jne 0x46be86`; `push 0x344`; `call 0x408090`; `call 0x408a60`; `call 0x681e09(-1)` | fatal null-room assertion at line `0x344` |
| `0x0046be86..0x0046be99` | `push esi`; `call 0x61a1b0`; `cmp eax, 8`; `jne`; `cmp [0x7a745c], 0`; `je` | check room level == 8 and global beams flag != 0 |
| `0x0046be9a..0x0046bea1` | `push esi`; `call 0x46af70`; `pop esi`; `ret` | spawn Den of Evil victory beams in the room |

## Verification

```sh
cd tools/emu
.venv/bin/python den_room_beams_check.py --exe /path/to/game.exe --mutation-check
```
