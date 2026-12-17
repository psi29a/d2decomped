# Counting the Cube's items: FUN_00564fd0

`FUN_00564fd0` (name `inv_cube_item_count`) takes the player's inventory
head in EAX — `[unit+0x60]` — and returns how many stored inventory items
sit on page 3, the Horadric Cube's storage page.

## Disassembly (0x564fd0..0x565007, measured 2026-12-16)

```asm
00564fd0  PUSH EBX
00564fd1  PUSH ESI
00564fd2  PUSH EAX                  ; the inventory head, as the caller's argument
00564fd3  XOR EBX,EBX               ; count = 0
00564fd5  CALL FUN_0063b2c0         ; node = the first stored item (ret 4)
00564fda  MOV ESI,EAX
00564fdc  TEST ESI,ESI
00564fde  JZ 0x565003               ; empty inventory: the count stays 0
00564fe0  PUSH EDI
loop:
00564fe1  PUSH ESI
00564fe2  CALL FUN_0063dfd0         ; item = the node's carried item (ret 4)
00564fe7  PUSH ESI
00564fe8  MOV EDI,EAX
00564fea  CALL FUN_0063dfa0         ; the next node (ret 4)
00564fef  PUSH EDI
00564ff0  MOV ESI,EAX
00564ff2  CALL FUN_00628250         ; AL = the item's page (ret 4)
00564ff7  CMP AL,0x3
00564ff9  JNZ 0x564ffe
00564ffb  ADD EBX,0x1               ; a page-3 item
00564ffe  TEST ESI,ESI
00565000  JNZ loop
00565002  POP EDI
00565003  POP ESI
00565004  MOV EAX,EBX
00565006  POP EBX
00565007  RET
```

Each of the four walkers takes one stack word and cleans it up, so the three
pushed words of the prologue and the per-iteration pushes balance across the
loop; the count comes back in EAX.

## The walk family

`FUN_0063b2c0` returns the first node of the inventory list (the struct's
word at +0xc after its 0x1020304 magic check), `FUN_0063dfd0` turns a node
into the item it carries and `FUN_0063dfa0` takes the next node — the family
collision.md and detach-item-from-container.md document around `[unit+0x60]`.
`FUN_00628250` answers an item's page; page 3 is the Cube
(`inv_has_cube_item` 00566e20, the boolean form) and page 2 the stash
(`trade_items_takeable` 005672d0).

## Callers

XrefsTo for the entry found one unconditional call, 0x56660c in
d2d_cube_cube_recipe (`FUN_005665f0`, the cubemain recipe search; cube.md):
the caller loads `[ESI+0x60]` into EAX at 0x566606 and compares the count
against the row's numinputs field (cube.md: "numinputs == the items in the
Cube"). Measured 2026-12-16.

## Oracle

`tools/emu/inv_cube_item_count.py` runs the entry under unicorn with the four
walkers hooked (each nstack 1): each case builds a made-up inventory — an inv
pointer plus one node and one item pointer per page — and compares the
returned count, the call trace (first, then per node item/next/page), the kept
EDX/EBX/ESI/EDI sentinels, EIP and the stack pointer. Fixed cases cover the
empty inventory, one item on page 3, one item elsewhere and mixed page lists.
The mutation check plants seven model faults (`page_wrong`,
`counts_every_item`, `empty_returns_one`, `first_item_skipped`,
`last_item_skipped`, `count_off_by_one`, `page_on_next_item`); each is caught
at the default count and at `--count 1` (measured 2026-12-16).