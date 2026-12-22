# D2Win: clear account list entries (`FUN_00507850`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00507850` (73 bytes; cited in `docs/research/re/frontier-ring.md` and `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00507850` | `account_list_clear_entries` | 73 bytes (0x00507850..0x00507898), __fastcall void(ECX=widget), RET. Asserts [widget]==0xc (line 0x5d), then walks linked list from [widget+0x40] via [node+0x34], freeing each node via FUN_0040b3c0(ECX=node, EDX=0x6dd070, 0x63, 0). Verified by tools/emu/account_list_clear_entries.py --mutation-check | not ported |

## `FUN_00507850` (`account_list_clear_entries`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00507850..0x00507870` | `if ([ecx] != 0xc) assert(0x5d)` | require D2WinAccountList widget kind 0xc |
| `0x00507871..0x00507877` | `ecx = [ecx + 0x40]; if (!ecx) ret` | load entry list head |
| `0x00507878..0x00507898` | `while (ecx) { next=[ecx+0x34]; FUN_0040b3c0(ecx, 0x6dd070, 0x63, 0); ecx=next; }` | free each node after saving next pointer |

## Verification

```sh
cd tools/emu
.venv/bin/python account_list_clear_entries.py --exe /path/to/game.exe --mutation-check
```
