# Pet-list per-client notification callback (`FUN_00574410`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00574410` (49 bytes; cited in `docs/research/re/pet-ai.md`, `tools/emu/pet_list_flush.py`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00574410` | `pet_list_notify_client` | 49 bytes (`0x00574410..0x00574440`), custom convention (`EDX` = client context, stack `block`), `RET 4`, two callees (`FUN_005531c0`, `scmd_pet_list_7a`). Resolves client via `FUN_005531c0(ECX=EDX, EDX=0x006e15d8, 0x43)`, then calls `scmd_pet_list_7a(ECX=client, DL=0, [blk+0xc], [blk+0], [blk+4], u16 [blk+8])` and returns `EAX`. Verified by `tools/emu/pet_list_notify_client.py --mutation-check` | not ported |

## `FUN_00574410` (`pet_list_notify_client`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00574410..0x00574433` | push `u16 [blk+8]`, `[blk+4]`, `[blk+0]`, `[blk+0xc]`; call `FUN_005531c0(EDX, 0x6e15d8, 0x43)` | stage packet args and resolve client |
| `0x00574434..0x00574440` | `xor dl, dl; mov ecx, eax; call scmd_pet_list_7a; ret 4` | dispatch 0x7a pet-list packet |

## Verification

```sh
cd tools/emu
.venv/bin/python pet_list_notify_client.py --exe /path/to/game.exe --mutation-check
```
