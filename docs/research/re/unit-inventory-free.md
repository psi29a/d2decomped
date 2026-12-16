# A unit's inventory is detached item by item in `FUN_00555ae0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x555ae0..0x555c72` with `objdump -d`, 2026-12-15.

```text
00555ae6 TEST EDX,EDX                   ; a null unit asserts line 0x9d6
00555b13 MOV ESI,[EDX+0x60]             ; the inventory; none means done
00555b23 CALL FUN_0063b2c0              ; first node of the list
00555b33 CALL FUN_0063dfa0              ; each pass asks for the successor first
00555b3c CALL FUN_0063dfd0              ; then the node's item (null: line 0x9e9)
00555b4b CMP DWORD PTR [ESI],0x4 / JNE  ; only type-4 items get the middle block
00555b60 CALL FUN_0055c730              ; unequip-stats pass (unit, item, 0, 1)
00555b66 CALL FUN_0063e020              ; the node's grid type
00555b75 CALL FUN_0063c110 / 0x63be30   ; grid 3: body location, then the move
00555b8b CALL FUN_0062ff70              ; otherwise: is a charm active?
00555bad CALL FUN_00621050              ; page byte and an info word for the stub
00555c22 CALL FUN_0063bcf0             ; ".\UNIT\SUnit.cpp" line 0xa03, eight words
00555c2f CALL FUN_0063ad90              ; detach from the inventory (refusal: 0xa07)
00555c41 CALL FUN_00555600              ; freed through the server-unit free, type < 6
00555c55 CALL FUN_0063c1e0              ; the cursor item follows the same rule
```

Four hundred and three bytes (0x555ae0..0x555c72 inclusive), ECX a game, EDX a unit, plain RET. collision.md batch 29
traced this teardown alongside `FUN_00555770`; the three failure paths (null unit at line
`0x9d6`, null item at `0x9e9`, refused detach at `0xa07`) each runs the assert triad. `FUN_00681e09`
does not return, so the real function does not reach the inventory-head reload from these paths. The
oracle's `EXIT_THUNK` hook returns instead, after it sets EDX to an empty scratch unit, so the run ends
at the epilogue.

The middle block runs only for type-4 items: the unequip pass, then a grid-type test on the node.
Grid 3 sends the item through `FUN_0063c110` + `FUN_0063be30`; any other grid asks the active-charm
test `FUN_0062ff70`, and when a charm is live the page (`FUN_00628250`) and the info word
(`FUN_00621050`) feed two position switches over the item's path — types 2, 4 and 5 read the raw
words at `path+0xc` / `path+0x10`, other types go through the path helpers — before the debug stub
`FUN_0063bcf0` receives file, line 0xa03, the inventory, both positions, the info word and the page.
One quirk rides along: the page byte lands in `[ebp-0xc]` and EBX reloads an entire word from that
slot, so its high bytes are stack contents no frame write touches; the oracle poisons them once per
run to keep both sides equal. Detaching succeeds, and items with a type below 6 go out through
`FUN_00555600`; after the list ends, the cursor item (`FUN_0063c1e0`) gets the same treatment.

```sh
cd tools/emu
.venv/bin/python unit_inventory_free.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00555ae0` | `unit_inventory_free` | ECX a game, EDX a unit. Walks the inventory at `unit+0x60` node by node; type-4 items get the unequip pass plus either the grid-3 body move or the charm build into `FUN_0063bcf0`. Each item is detached through `FUN_0063ad90` and freed via `FUN_00555600` when its type is below 6; the cursor item ends the same way. In game.exe the triads at lines `0x9d6`, `0x9e9` and `0xa07` end the run (FUN_00681e09 does not return); only the oracle's EXIT_THUNK returns and continues into a fresh walk with an empty EDX target. Callers via `grep -nE '^00555ae0' build/gaps/functions.tsv` (three rows, run 2026-12-15; in `.\UNIT\SUnit.cpp`) | no counterpart found in the tree; d2d owns its memory |

## What belongs to it

`FUN_00555770` (same batch) walks the whole unit list through this kind of teardown before clearing
the list head at `game+0x1b20`, and `FUN_00555600` doubles as the server-unit free for the items it
releases. The node helpers (`0063b2c0`, `0063dfa0`, `0063dfd0`) each open on a `0x1020304` magic check,
and `inv_item_body_loc` (`0063c110`) supplies the location word the grid-3 branch moves with.