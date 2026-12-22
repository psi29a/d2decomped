# GAME: TSExplicitList<SGAMEDATA> tail node allocator (instantiation B) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00451000` (170 bytes; cited in `net-join.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00451000` | `sgamedata_list_new_node_b` | 170 bytes (`0x00451000..0x004510a9`), stdcall `RET 0xc`, one callee (`FUN_00413020`). Identical template instantiation to `FUN_00450420`: allocates `extra + 0x1df4` bytes with tag `".?AUSGAMEDATA@@"` (`0x70f56c`), line `-2`, and `flags \| 8`, zeroes `node+4..+0x10` when non-null, unlinks the selected `TSLink` if linked, inserts it at the tail before `list+4`, stores `[list+8] = node`, and returns `node`. Verified by `tools/emu/sgamedata_list_new_node_b.py --mutation-check` | not ported |

## `FUN_00451000` (`sgamedata_list_new_node_b`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00451000..0x00451028` | `OR EAX,8` / `ADD ECX,0x1df4` / `CALL 0x413020` | allocate `SGAMEDATA` node with Storm tag `0x70f56c` |
| `0x00451029..0x00451045` | zero `[EAX+4..+0x10]`, `ECX = EAX + [EBX]` or `LEA ECX,[EBX+4]` | initialize node header and choose `TSLink` address |
| `0x00451046..0x0045106e` | conditional unlink of `ECX` when `[ECX] != 0` | detach link from prior ring if already linked |
| `0x0045106f..0x004510a9` | insert `ECX` before `list+4`, update `[list+8] = EAX`, `RET 0xc` | append node at list tail and return `node` |

## Verification

```sh
cd tools/emu
.venv/bin/python sgamedata_list_new_node_b.py --exe /path/to/game.exe --mutation-check
```
