# The panel cell handler picks a unit under the cursor `FUN_004889d0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x4889d0..0x488afc`, 2026-12-13.

```text
004889d3 MOV EAX,[0x007bcbf0]                       ; the panel-mode global
004889da..004889ee  gate: body for mode 0,1,2,3,4; JNZ 0x488af7 for any other
004889f9 MOVZX EBX,WORD PTR [ESI + 0xe]             ; y, from the record
004889fe MOVZX EDI,WORD PTR [ESI + 0xc]             ; x, from the record
00488a02 MOV [0x007bca4c],EDI / MOV [0x007bcbd8],EBX
00488a0e CALL FUN_004680a0                          ; client_cursor_item()
   nonzero and x,y inside box A -> 00488af4 POP; RET  ; that pointer stays in EAX
00488a3b CMP [0x007bcbf0],0x0 / JZ 0x488aee         ; mode 0 skips straight to the box table
00488a4b CALL FUN_004b3230                          ; store open? 0 -> 0x488aee
00488a60 ECX = record, EDX = 1 / CALL FUN_00463990  ; client_unit_find(1) -> 0 goes to 0x488aee
00488a73 ECX = [unit + 0x60], box A retested       ; a miss goes to 0x488aee
00488a90 [ESI + 0x18] = 1 / [ESI + 0x1c] = 0
00488a9e..00488abc  the grid rectangle 0x7bcb5c..0x7bcb68; a miss goes to 0x488aee
00488abe MOVZX EDX,BYTE PTR [0x007bcc04]           ; the page byte
00488ac5 PUSH EDX / PUSH EBX(y) / PUSH EDI(x) / PUSH 0 / PUSH ECX / PUSH EAX(unit)
00488acc MOV EAX,0x7bcb58 / CALL FUN_00487000      ; item under the cursor
00488ad6 XOR EAX,EAX / [ESI + 0x18] = 1 / [ESI + 0x1c] = 0 / [0x00721e38] = 0
00488aee PUSH ESI / CALL FUN_004873a0              ; each failure lands here
```

Two hundred and ninety-nine bytes, one stack argument (`ret 0x4`). Two rectangle pairs share the run: box A
(`0x7bcbb0..0x7bcbbc`) is tested twice — once against the cursor item and once, inclusively, against the
found unit — and the grid rectangle (`0x7bcb5c..0x7bcb68`) is only reached after box A answers. In both pairs
the lower bounds reject with `jl` and the upper ones with `jg`, so a point on any of the four edges is in.
The bounds live in globals, so a test writes them itself.

```sh
cd tools/emu
.venv/bin/python panel_cell_unit_pick.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004889d0` | `panel_cell_unit_pick` | One stack argument (ret 0x4), a message record. The body runs only when `DAT_007bcbf0` is one of 0..4. It reads the words at `+0xc` and `+0xe` as x and y, stores them in `DAT_007bca4c` and `DAT_007bcbd8`, and returns the pointer from `client_cursor_item()` when that is nonzero and x,y sit inside box A (`0x7bcbb0..0x7bcbbc`). Otherwise mode 0 goes straight to `FUN_004873a0(record)`; for modes 1..4 it needs a nonzero `FUN_004b3230` (store open) and a nonzero `client_unit_find(1)`, retests box A with the unit, sets `record[0x18] = 1` / `record[0x1c] = 0`, and on a hit inside the grid rectangle (`0x7bcb5c..0x7bcb68`) calls `FUN_00487000` with the layout at `0x7bcb58` and the six arguments above, then clears `record[0x18]`/`record[0x1c]` and `DAT_00721e38`. Each failure path calls `FUN_004873a0(record)`. XrefsTo: no direct call site (measured 2026-12-13) | no counterpart found in the tree |

## What belongs to it

`DAT_007bcbf0` is the panel-mode global item-names.md tracks, and this handler's gate (0..4) sits next to
`FUN_00488910`'s (1,2,3,4,9) — the two are neighbours in the same switch family, see
panel-mode-state-reset.md. `DAT_007bca4c` and `DAT_007bcbd8` are the coordinate words trade-screen-region-pick.md
and cube-screen-region-pick.md write before their own tests, so a reader of those globals sees whichever panel
handled the message last.

`FUN_004b3230` is the store-open test store.md documents, and `FUN_00463990` is `client_unit_find` (names.tsv:
ECX id, EDX type) — here called with `EDX = 1`, which net-packets.md reads as the object type. `FUN_00487000` is
the item-under-cursor routine of d2common-items.md, whose stack list is unit, inventory, cursor item, mouse x,
y, page; the layout in `EAX` is the grid at `0x7bcb58`. `FUN_004873a0` is the box-table walk char-panel.md
describes, and `DAT_00721e38` is the white-name hover flag item-names.md clears on the same paths.

## Oracle

`tools/emu/panel_cell_unit_pick.py` hooks `FUN_004680a0`, `FUN_004b3230`, `FUN_00463990`, `FUN_004873a0` and
`FUN_00487000`, recording the arguments each receives (the box-table call gets the record's own delta, the
unit-find call the record in ECX and type 1, the item-under-cursor call the layout delta plus the six stack
dwords), then reads back the two coordinate words, `DAT_00721e38` and a 64-byte window around the record's
`+0xc`..`+0x1c` fields, which is where the x, y, `+0x18` and `+0x1c` writes show up.

Both rectangles are written into their globals before each call. Box A covers 100..600 by 300..800 and the grid
rectangle 500..600 by 700..800, so the grid sits in box A's upper-right corner and the second test is reachable:
x = 500, y = 700 is the grid's own corner, x = 499 and y = 699 fall out. Box A's corner (100, 300) reaches the
second test through the cursor-item path. Twenty fixed cases cover the gate at mode 0, a mode outside 0..4, the
cursor item inside and outside box A, the store test closed, a missing unit, the page byte at `0x7bcc04`, and
the points one below or above each bound.

Eighteen mutants are planted — the gate widened, the gate dropping mode 0, the cursor-item early return
removed, each of the four edge rules flipped on box A and on the grid rectangle, the store and unit-find tests
dropped, the box-table call dropped, the page word read as zero, the record passed as the cursor item, the
layout argument shifted, `record[0x1c]` left alone, the hover flag left alone, the two coordinate words swapped
and the epilogue's stack cleanup dropped. Each is caught at `--count 1` as well as on the default run.
