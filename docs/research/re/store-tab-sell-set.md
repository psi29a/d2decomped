# The store panel's sell tab record, `FUN_00487e60`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x487e60 0x487e97` on 2026-12-14.  The oracle is
`tools/emu/store_tab_sell_set.py`; it runs game.exe's own code against the
game's own table, with no files and no MPQs:

```sh
cd tools/emu && .venv/bin/python store_tab_sell_set.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00487e60` | `store_tab_sell_set` | EAX a tab index: writes the sell button's five fields into that tab's 20-byte record in the table at `0x7bc9e0` and answers the byte offset | `apps/d2d/panels/store.hpp` opens the panel; the record itself is not ported |

## `FUN_00487e60` (`store_tab_sell_set`)

55 bytes:

```
00487e60  LEA EAX,[EAX + EAX*0x4]        ; EAX = 5 * index
00487e63  ADD EAX,EAX                    ; 10 * index
00487e65  ADD EAX,EAX                    ; 20 * index, the record stride
00487e67  MOV ECX,0x4
00487e6c  MOV word ptr [EAX + 0x7bc9e8],0xd08
00487e75  MOV dword ptr [EAX + 0x7bc9ea],0x3
00487e7f  MOV dword ptr [EAX + 0x7bc9f0],ECX
00487e85  MOV word ptr [EAX + 0x7bc9ee],CX
00487e8c  MOV dword ptr [EAX + 0x7bc9e0],0x1
00487e96  RET
```

The index reaches the table by `index * 20`, so each tab has a 20-byte record.
Five fields are written and nothing is read; the bytes at +4..+7 of the record
keep whatever was there.  Offsets are relative to the record's start
(`0x7bc9e0 + 20 * index`):

| Offset | Width | Value | What the docs say about it |
|---|---|---|---|
| +0x0 | dword | 1 | the record's first field, 1 for both button records |
| +0x8 | word | `0xd08` | the string the button shows: [store.md](store.md):129-130 gives 0xd07 for buy and 0xd08 for sell |
| +0xa | dword | 3 | [menu.md](menu.md):77 calls `0x7bc9ea` the store-state table that `FUN_00488b00` and `FUN_00488f10` copy from |
| +0xe | word | 4 | the id `FUN_00488e10` (`tabs_select_by_id`) compares against its argument, [frontier-ring.md](frontier-ring.md):234 |
| +0x10 | dword | 4 | 3 for the buy record, 4 for this one |

`ECX` holds the constant 4 that fills the +0xe word and the +0x10 dword.  No
other register is written, and the `RET` carries no immediate; `EAX` still holds
the offset when the function returns.

## The two siblings

`0x00487e20` (55 bytes) is the buy record: the same shape with `0xd07` at +8, 2
at +0xa, 2 at +0xe and 3 at +0x10.  `0x00487ea0` (`store_tab_reset`,
names.tsv:1019) writes the same five offsets with 0 at +8, 1 at +0xa, 0 at +0xe
and 1 at +0x10, and 0 at +0.  The three scale the index by 20 and the three read
nothing.

The caller is `FUN_00487ed0`, the panel opener (XrefsTo, 2026-12-14: three call
sites at `0x487f1e`, `0x487fdc` and `0x48800d`, each in `FUN_00487ed0`).  At
each site the opener does `XOR EAX,EAX; CALL 0x487e20` and then `MOV EAX,EBX`
(`EBX` set to 1 at `0x487ef0`); `CALL 0x487e60`, so tab 0 gets the buy record
and tab 1 the sell record.  The table has four slots in use: the dwords
`0x7bc9e4`, `0x7bc9f8`, `0x7bca0c` and `0x7bca20` — the +4 field of slots 0 to
3 — are the ones `tabs_select_by_id` writes and `FUN_00487d40` clears after a
refused transaction ([store.md](store.md):310).

## The oracle

`tools/emu/store_tab_sell_set.py` fills the 160 bytes of the table at `0x7bc9e0`
with `0x5a`, calls the function for a tab index and compares the whole table
with the model, so a write that lands in the wrong slot or on the wrong field
shows even when the value is right.  It also checks `EAX` (the offset the
function leaves), `ECX` (the constant 4), and that `EDX`, `EBX`, `ESI` and `EDI`
come back as they went in.

The eight fixed cases are the indices 0 to 7, which covers the four slots the
docs name and four beyond, and the random cases draw an index in that range.
Seven mutants are planted in the model: `index_not_scaled`, `stride_ten`,
`active_not_set`, `glyph_off_by_one`, `state_and_select_swapped`,
`select_not_set` and `last_not_set`.  The run prints
`ok: 32 cases for FUN_00487e60 store_tab_sell_set`, one
`caught FUN_00487e60.<claim>` line per mutant and `mutants ok`; `--count 1`
gives the eight fixed cases with the same seven mutants.