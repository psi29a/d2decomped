# CHATDLG: Set ladder search parameters (`FUN_00443d10`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00443d10` (49 bytes; cited in
`docs/research/re/chatdlg.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00443d10` | `ladder_search_params_set` | 49 bytes (`0x00443d10..0x00443d40`), `EAX` NUL-terminated name pointer, 2 stack dwords (`RET 8`): copies the C-string from `EAX` into `DAT_00798cd4` (including NUL) and stores `[ebp+8]` at `DAT_00798ce4` and `[ebp+0xc]` at `DAT_00798ce8`. Verified by `tools/emu/ladder_search_params_set.py --mutation-check` | not ported |

## `FUN_00443d10` (`ladder_search_params_set`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00443d10..0x00443d2b` | `strcpy(0x798cd4, eax)` inline byte loop | copy ladder search character name |
| `0x00443d2c..0x00443d40` | `mov [0x798ce4], [ebp+8]; mov [0x798ce8], [ebp+0xc]; pop ebp; ret 8` | store the two ladder search flags |

## Verification

```sh
cd tools/emu
.venv/bin/python ladder_search_params_set.py --exe /path/to/game.exe --mutation-check
```
