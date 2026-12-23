# CHATDLG: Free ChatDlg linked list (`FUN_0043f800`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0043f800` (54 bytes in gaps table;
`0x0043f800..0x0043f838` including `RET`; cited in
`docs/research/re/chatdlg.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0043f800` | `chatdlg_list_free_all` | 57 bytes (`0x0043f800..0x0043f838`), no-arg plain `RET`: walks singly-linked list starting at `DAT_0077bdb4` via `[node+0x204]`, freeing each node with `FUN_0040b3c0(ecx=node, edx=".\Src\ChatDlg.cpp", 0x1c01, 0)`, then sets `DAT_0077bdb4 = 0`. Verified by `tools/emu/chatdlg_list_free_all.py --mutation-check` | not ported |

## `FUN_0043f800` (`chatdlg_list_free_all`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0043f800..0x0043f80c` | `mov ecx, [0x77bdb4]; test ecx, ecx; je 0x43f82e; push esi; jmp 0x43f810` | skip loop if list is empty |
| `0x0043f810..0x0043f82d` | `mov esi, [ecx+0x204]; call 0x40b3c0(ecx, 0x6d5460, 0x1c01, 0); ecx = esi; loop` | save next pointer before freeing each node |
| `0x0043f82e..0x0043f838` | `mov dword [0x77bdb4], 0; ret` | clear list head and return |

## Verification

```sh
cd tools/emu
.venv/bin/python chatdlg_list_free_all.py --exe /path/to/game.exe --mutation-check
```
