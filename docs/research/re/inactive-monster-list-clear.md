# Collision: inactive monster list teardown (`FUN_00541cd0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00541cd0` (75 bytes; cited in
`docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00541cd0` | `inactive_monster_list_clear` | 75 bytes (`0x00541cd0..0x00541d1a`), custom `void(EAX=node, EBX=game)`, `RET`. Walks the singly linked list starting at `[node+0x0c]` (next link `[rec+0x58]`). For each record calls `FUN_0058f350(game, [rec+0x20])` to free every node in the minion chain rooted at `[rec+0x20]` (`ai-control.md:59-61`), calls `FUN_00666130([game+0x1c], [rec+0x24])` when `[rec+0x24] != 0`, and frees the record via `FUN_0040b480([game+0x1c], rec, 0x006e0bc8, 0x8c, 0)`. When the list is nonempty, `node+0xc` is left pointing to the freed first record (`collision.md:5269-5272`), so the node is not an empty reusable list. The oracle `tools/emu/inactive_monster_list_clear.py --mutation-check` verifies the hooked call order and arguments, but does not read `node+0x0c` after the call to assert that stale value. | not ported |

## `FUN_00541cd0` (`inactive_monster_list_clear`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00541cd0..0x00541cd7` | `esi = [eax+0xc]; if !esi: ret` | early return on empty list |
| `0x00541ce0..0x00541cfd` | `FUN_0058f350(ebx, [edi+0x20])`; optional `FUN_00666130([ebx+0x1c], [edi+0x24])` | free every node in the minion chain rooted at `[edi+0x20]` (pool at `[ebx+0x1c]`, in list order); optionally free the auxiliary block `[edi+0x24]` |
| `0x00541cfe..0x00541d1a` | `FUN_0040b480([ebx+0x1c], edi, 0x6e0bc8, 0x8c, 0)`; loop via `+0x58` | free record to pool and advance |

## Verification

```sh
cd tools/emu
.venv/bin/python inactive_monster_list_clear.py --exe /path/to/game.exe --mutation-check
```
