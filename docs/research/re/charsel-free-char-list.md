# CharSel: free character list (`FUN_00437b90`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00437b90` (81 bytes; cited in
`docs/research/re/char-select.md` and `docs/research/re/frontend-mainmenus.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00437b90` | `charsel_free_char_list` | 81 bytes (`0x00437b90..0x00437be0`), `void(void)`. Walks the singly-linked list at `DAT_00779de8` (`next = [node+0xc]`), freeing `[node+4]` then `node` via `FUN_00412650` (`CharSel.cpp` lines `0x10c`/`0x10d`), zeroes `DAT_00779de8`, and tail-calls `FUN_00430a20`. Verified by `tools/emu/charsel_free_char_list.py --mutation-check` | not ported |

## `FUN_00437b90` (`charsel_free_char_list`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00437b90..0x00437bd0` | iterate `DAT_00779de8`, free `[esi+4]` and `esi` | free all list nodes and payloads |
| `0x00437bd1..0x00437be0` | `mov [0x779de8], 0; jmp 0x430a20` | clear head pointer and tail-call cleanup |

## Verification

```sh
cd tools/emu
.venv/bin/python charsel_free_char_list.py --exe /path/to/game.exe --mutation-check
```
