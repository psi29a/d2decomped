# Quest flags 96-byte copy (`FUN_0065c560`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0065c560` (64 bytes; cited in `docs/research/re/names.tsv`, `docs/research/re/player-frontier.md`, and `tools/emu/quest_packets.py`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0065c560` | `quest_flags_copy_96` | 64 bytes (`0x0065c560..0x0065c59f`), `__stdcall` `(src_holder, dst, size, unused)` (`ret 0x10`). Asserts `word [ebp+0x10] == 0x60` (else logs internal error line `0x84` via `FUN_00408090` / `FUN_00408a60` and exits with `-1` via `FUN_00681e09`), dereferences `esi = *[src_holder]`, and copies `0x18` dwords (96 bytes) to `dst` via `rep movsd`. Verified by `tools/emu/quest_flags_copy_96.py --mutation-check` | not ported |

## `FUN_0065c560` (`quest_flags_copy_96`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0065c560..0x0065c569` | `cmp word ptr [ebp+0x10], 0x60; je 0x65c589` | require low 16 bits of third argument to equal `0x60` |
| `0x0065c56a..0x0065c588` | `FUN_00408090(0x84)`; `FUN_00408a60(0x6cc837, eax, 0x84)`; `FUN_00681e09(-1)` | fatal internal error on size mismatch |
| `0x0065c589..0x0065c59f` | `esi = *src_holder`; `edi = dst`; `ecx = 0x18`; `rep movsd`; `ret 0x10` | copy 96 quest flag bytes to destination |

## Verification

```sh
cd tools/emu
.venv/bin/python quest_flags_copy_96.py --exe /path/to/game.exe --mutation-check
```
