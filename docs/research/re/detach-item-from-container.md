# Take one item out of its container: the stored walk, then the cursor slot

`FUN_00557f50` (region 0x557f50..0x557f96, 71 bytes) takes the item to remove in EBX and the container unit's
inventory head (`[unit+0x60]`) in EDI. It removes that item from the inventory or from the cursor, and returns no
value (both exits are bare `ret` after the two frame pushes).

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x557f50` | `detach_item_from_container` | EBX the item, EDI the inventory head. Walks the stored items (`FUN_0063b2c0` first node, `FUN_0063dfd0` a node's item, `FUN_0063dfa0` the next); on a match calls `FUN_0063ad90(inv, item)` — out of the grid — and stops. Without a match it reads the cursor slot at inv +0x20 (`FUN_0063c1e0`) and, when that holds the item, calls `d2d_inv_set_cursor_item(inv, 0)`. One caller site: the tail call from `FUN_00557fa0` at 0x557fab (measured 2026-12-09) | none located; see "How it is reached" below |

## The disassembly

```asm
00557f50  push esi
00557f51  push edi                  ; both pushed words double as the first callee's argument (inv in EDI)
00557f52  call FUN_0063b2c0         ; node = inv[+0xc], the inventory's first stored item
00557f57  mov  esi,eax / test, jz cursor_check
00557f60  push esi                  ; the node
00557f61  call FUN_0063dfd0         ; item = the node's carried item
00557f66  cmp  eax,ebx / je grid_path
00557f6a  push esi
00557f6b  call FUN_0063dfa0         ; the next node (read before the body runs again)
00557f70  mov  esi,eax / jnz loop
00557f76  cursor_check: push edi    ; inv, still in EDI through the callee-saved registers
00557f77  call FUN_0063c1e0         ; cursor = inv[+0x20]
00557f7c  test eax,eax / jz done    ; nothing on the cursor: leave it alone
00557f80  cmp  eax,ebx / jne done   ; the cursor holds another item
00557f84  push 0x0                  ; d2d_inv_set_cursor_item(inv, NULL): detach the cursor slot
00557f86  push edi
00557f87  call d2d_inv_set_cursor_item (0x63c180)
00557f8c  pop esi / ret
00557f8e  grid_path: push ebx       ; the item it found
00557f8f  push edi                  ; inv
00557f90  call FUN_0063ad90         ; out of the grid (itemmode.md: "the stored item to the cursor" refusal path)
00557f95  pop esi / ret
```

## What belongs to it

The three inventory walkers are the family collision.md documents around `[unit+0x60]`: `FUN_0063b2c0` returns the
first node (the struct's word at +0xc after its 0x1020304 magic check), `FUN_0063dfd0` turns a node into the item it
carries, `FUN_0063dfa0` takes the next. `FUN_0063c1e0` reads the same struct's +0x20 word, which
`d2d_inv_set_cursor_item` writes as its cursor slot (its asm at 0x63c1cb stores into inv +0x20). `FUN_0063ad90` is the
helper itemmode.md cites for moving a stored item out of a grid; it only proceeds while the item's type word is 4 and
then calls `d2d_inv_remove_item`. None of these callees needed tracing for this item: their bodies are read above only
as far as the argument shapes and return cleanup (`ret 4` / `ret 8`).

## How it is reached

`FUN_00557fa0` (0x557fa0..0x557fad) is the tail-call wrapper: EBX from its stack argument becomes the item, EDI from
`[EDX+0x60]` becomes the inventory. XrefsTo of that wrapper finds two data references, both passing its address as a
callback (measured 2026-12-09): `FUN_00557fd0`, the pair driver collision.md:4273 documents (it runs
`FUN_005538d0` over the container slots and then destroys), and `d2d_ground_items_expire` (`FUN_00558b90`, items-
lifecycle.md) which reaches it for type-4 ground units whose expiry frame has passed. The driver sets EDX to the
container unit right before the indirect call (asm 0x55390c..0x553914), which is how the wrapper reads `[EDX+0x60]`.
So what this code removes in play: an item taken out of a container when it expires on the ground.

## d2d

No counterpart found: the expiry sweep in d2decomped handles its own items; the pair driver at collision.md:4273 is
documented but not ported here as a callback pair.

## Oracle notes

- `tools/emu/detach_item_from_container.py` hooks the six callees with scripted per-case values (the first node, the
  items of each node, the chain of nexts, the cursor slot), so the words of each call are recorded and compared: which
  walks run, when a match stops them, whether the cursor slot is read and cleared. The function itself writes no
  memory; a watched block confirms it, and ESP lands back on the caller's start after the bare rets. Cases put a match
  at each depth of a chain, with nodes still after the matched one, an empty inventory with the cursor holding the item
  or not, and a walk in which the target does not appear. Six mutants cover a dropped grid call, a cursor check run after a match, walking on
  past a match, stepping on the item instead of the node, clearing the cursor without its test, and matching on any
  item; the run catches them at the default count and at `--count 1`.

```sh
cd tools/emu
.venv/bin/python detach_item_from_container.py --exe /path/to/game.exe --mutation-check
```

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_00557ff0` | walk of an inventory's item list to unlink one, or find one by pointer; the free is FUN_00555600. d2d erases from or searches std::vector<d2s::Item> | holds game state in C++ containers that free themselves (no pool to allocate from or free to) |
