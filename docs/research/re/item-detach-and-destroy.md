# Item: Detach and destroy helper (`FUN_004c0ec0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004c0ec0` (83 bytes; cited in
`docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004c0ec0` | `item_detach_and_destroy` | 83 bytes (`0x004c0ec0..0x004c0f12`), fastcall `ECX` owner, `EDX` item, stack `force_detach`, `destroy` (`RET 8`): returns early if item is null; if `[item] == 0` calls `FUN_0063bef0([item+0x60])`; calls `FUN_006280a0(owner, 0x100, 0x96, ".\\UNIT\\Item.cpp")`; if that returns 0 or `force_detach != 0` calls `FUN_006277f0(item, owner)`; if `destroy != 0` calls `FUN_006275b0(item)`. Verified by `tools/emu/item_detach_and_destroy.py --mutation-check` | not ported |

## `FUN_004c0ec0` (`item_detach_and_destroy`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004c0ec0..0x004c0ecb` | `test esi, esi; je 0x4c0f0d` | return early when item pointer is null |
| `0x004c0ecd..0x004c0eda` | `cmp [esi], 0; jne; call 0x63bef0([esi+0x60])` | player-type pre-detach hook |
| `0x004c0edb..0x004c0eef` | `call 0x6280a0(edi, 0x100, 0x96, 0x6dab78)` | query item ownership/state |
| `0x004c0ef0..0x004c0f00` | `if (eax == 0 || [ebp+8] != 0) call 0x6277f0(esi, edi)` | detach item from owner |
| `0x004c0f01..0x004c0f12` | `if ([ebp+0xc] != 0) call 0x6275b0(esi); ret 8` | optionally destroy item |

## Verification

```sh
cd tools/emu
.venv/bin/python item_detach_and_destroy.py --exe /path/to/game.exe --mutation-check
```
