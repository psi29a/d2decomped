# Store-panel buy record set (FUN_00487e20)

`FUN_00487e20` (name `store_tab_buy_set`) writes the field set of the "buy"
record in the static store-panel table at `DAT_0x7bc9e0`. It takes the tab
index in EAX and returns the record offset — the scaled index, with the table
base folded into the addressing mode of the stores — in EAX.

## Disassembly (0x487e20..0x487e56, measured 2026-12-16)

```
00487e20  LEA EAX,[EAX + EAX*0x4]        ; EAX = idx*5
00487e23  ADD EAX,EAX                    ; idx*10
00487e25  ADD EAX,EAX                    ; idx*20 (0x14-byte record)
00487e27  MOV ECX,0x2
00487e2c  MOV word ptr [EAX + 0x7bc9e8],0xd07   ; +0x08 glyph
00487e35  MOV dword ptr [EAX + 0x7bc9ea],ECX    ; +0x0a = 2
00487e3b  MOV dword ptr [EAX + 0x7bc9f0],0x3    ; +0x10 = 3
00487e45  MOV word ptr [EAX + 0x7bc9ee],CX      ; +0x0e = 2
00487e4c  MOV dword ptr [EAX + 0x7bc9e0],0x1    ; +0x00 = 1
00487e56  RET
```

## Record layout

One 20-byte record per tab index, at `0x7bc9e0 + idx*20`:

| Offset | Width | Value | Reading |
|---|---|---|---|
| +0x00 | dword | 1 | record active |
| +0x04 | dword | — | untouched (residue) |
| +0x08 | word | 0xd07 | glyph of the buy tab |
| +0x0a | dword | 2 | state |
| +0x0e | word | 2 | select count |
| +0x10 | dword | 3 | last |

## Callers

XrefsTo for the entry came back with three unconditional calls, the three
sitting in the panel opener `FUN_00487ed0`: 0x487f17, 0x487fd5 and 0x488006
(measured 2026-12-16). Each site XORs EAX first, so the index starts at 0 there.

Siblings in the same table: `FUN_00487e60` writes the sell record set (the
same shape with 0xd08 at +8, 3 at +0xa, 4 at +0xe and 4 at +0x10), and
`FUN_00487ea0` (`store_tab_reset`) clears the table. The four slot headers
the reset and select paths use sit at +4 of the first four records
(0x7bc9e4, 0x7bc9f8, 0x7bca0c, 0x7bca20).

## Oracle

`tools/emu/store_tab_buy_set.py` runs the entry under unicorn: each case
writes 0x5a across the 160 bytes of the table, calls the entry with the index
in EAX, and compares the table image with the model — the five field stores in
the picked slot, 0x5a elsewhere — plus the returned offset, ECX as 2, the
kept EDX/EBX/ESI/EDI sentinels and the stack pointer. Fixed cases run the
indices 0..7. The mutation check plants seven model faults (`index_not_scaled`,
`stride_wrong`, `active_not_set`, `glyph_off_by_one`,
`state_and_select_swapped`, `select_not_set`, `last_not_set`); each is caught
at the default count and at `--count 1` (measured 2026-12-16).