# UNIT: client unit hash-table teardown pass — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004659c0` (213 bytes real span
`0x004659c0..0x00465a94`, one ported caller `FUN_0044c890` per
`client-leave-game-teardown.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004659c0` | `client_units_free_all` | 213 bytes (`0x004659c0..0x00465a94`), plain `RET`, one callee (`FUN_00465870`). Walks the six unit types in the `.rdata` order at `0x006d6abc..0x006d6ad3` (`1, 0, 2, 3, 4, 5`), first across the `6 x 128` bucket table at `0x007a5e70` and then across the `6 x 128` bucket table at `0x007a5270`. For each non-null chain head in `ESI`, saves `next = *(uint32_t*)(ESI + 0xe4)`, calls `FUN_00465870` (unit in `ESI`), stores `next` back to the bucket head, and repeats until null. Verified by `tools/emu/client_units_free_all.py --mutation-check` | not ported |

## `FUN_004659c0` (`client_units_free_all`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004659c0..0x004659cf` | prologue / `MOV EAX,0x6d6abc` / `MOV [EBP-4],EAX` | initialize pass 1 type-order cursor |
| `0x004659d0..0x00465a2d` | outer loop over `0x6d6abc..0x6d6ad4`, inner loop `0..0x7f` over `0x7a5e70`, chain drain via `FUN_00465870` | free and clear first unit hash table |
| `0x00465a2e..0x00465a8d` | reset cursor to `0x6d6abc`, repeat over `0x7a5270` | free and clear second unit hash table |
| `0x00465a8e..0x00465a94` | `POP EDI` / `POP ESI` / `POP EBX` / `MOV ESP,EBP` / `POP EBP` / `RET` | restore callee-saved registers and return |

## Verification

```sh
cd tools/emu
.venv/bin/python client_units_free_all.py --exe /path/to/game.exe --mutation-check
```
