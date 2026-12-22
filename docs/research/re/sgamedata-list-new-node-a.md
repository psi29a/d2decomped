# GAME: TSExplicitList<SGAMEDATA> tail node allocator (instantiation A) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00450420` (170 bytes; cited in `net-join.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00450420` | `sgamedata_list_new_node_a` | 170 bytes (`0x00450420..0x004504c9`), stdcall `RET 0xc`, one callee (`FUN_00413020`). Allocates `extra + 0x1df4` bytes with tag `".?AUSGAMEDATA@@"` (`0x70f56c`), line `-2`, and `flags \| 8`. When non-null, zeroes dwords `node+4..+0x10` and selects `link = node + [list]`; otherwise selects `sentinel = list + 4`. Unlinks `link` if `[link] != 0`, inserts `link` at the tail before `sentinel`, stores `[sentinel+4] = node`, and returns `node`. Verified by `tools/emu/sgamedata_list_new_node_a.py --mutation-check` | not ported |

## `FUN_00450420` (`sgamedata_list_new_node_a`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00450420..0x00450448` | `OR EAX,8` / `ADD ECX,0x1df4` / `CALL 0x413020` | allocate `SGAMEDATA` node with Storm tag `0x70f56c` |
| `0x00450449..0x00450465` | zero `[EAX+4..+0x10]`, `ECX = EAX + [EBX]` or `LEA ECX,[EBX+4]` | initialize node header and choose `TSLink` address |
| `0x00450466..0x0045048e` | conditional unlink of `ECX` when `[ECX] != 0` | detach link from prior ring if already linked |
| `0x0045048f..0x004504c9` | insert `ECX` before `list+4`, update `[list+8] = EAX`, `RET 0xc` | append node at list tail and return `node` |

## Verification

```sh
cd tools/emu
.venv/bin/python sgamedata_list_new_node_a.py --exe /path/to/game.exe --mutation-check
```
