# The hover scan over the hire screen's box table `FUN_0048ba50`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x48ba50..0x48bbd2` with `objdump -d` and Ghidra headless (`Disasm 0x48ba50 0x48bbd5`), 2026-12-13.

```text
0048ba53 PUSH ECX / PUSH 0x0 / CALL FUN_00463dd0        ; the client player, DAT_0x7a6a70
0048ba5b MOV EDX,0x7 / MOV ECX,EAX / CALL FUN_00478f20  ; the pet-list node of type 7
0048ba67 CMP EAX,-0x1 / JNZ 0x48ba81                    ; no node -> the error line at 0x48ba6c
0048ba81 MOV EDX,0x1 / MOV ECX,EAX / CALL FUN_00463990  ; the unit that node names
0048ba8d TEST EAX,EAX / MOV [EBP-4],EAX / JZ 0x48ba6c   ; no unit -> the same error line
0048ba94 MOV EAX,[EBP+8] / MOV DWORD [EAX+0x18],0x0
0048ba9e MOV EAX,[0x71146c] / CDQ / SUB EAX,EDX / SAR ESI,1   ; half the screen width
0048baa4 MOV EBX,[0x711470] / ADD EBX,-0x31                  ; the height less 49
0048bab6 CALL FUN_00468730 / MOV EDI,EAX                     ; the cursor x
0048babd CALL FUN_00468740                                   ; the cursor y
0048bac2..0048badc  four signed tests, any of them leaving at 0x48bbcc
0048bae2 CMP DWORD [0x7bcea0],0 / JZ 0x48bb22
0048baeb..0048bb14  the panel box, four PUSHes and CALL FUN_0048a790
0048bb1d MOV [0x7bcea0],EAX                                  ; a miss clears it
0048bb22 MOV ECX,[EBP-4] / MOV EBX,[ECX+0x60] / TEST EBX,EBX / JZ 0x48bbcc
0048bb30 CALL FUN_00487990                                   ; the hover reset
0048bb35 CALL FUN_00463dd0 / MOV EDX,[EAX+0x60] / PUSH EDX / CALL FUN_0063c1e0
0048bb43 TEST EAX,EAX / JNZ 0x48bbcc                         ; an item in hand ends the scan
0048bb4d MOV ESI,0x7bcd38                                    ; the box table
0048bb52 MOV EAX,[ESI] / TEST EAX,EAX / JLE 0x48bbbe
0048bb58..0048bb65  four PUSHes and CALL FUN_0048a790
0048bb70 CALL FUN_0063bde0                                   ; the item of that slot
0048bb7b CMP ECX,[0x7bcbf8] / MOV DWORD [0x7bcbe8],1 / JZ 0x48bbbe
0048bb8d..0048bbb8  the centre, the top, the bottom and the two hovered-item dwords
0048bbbe ADD ESI,0x14 / ADD EDI,1 / CMP ESI,0x7bce14 / JL 0x48bb52
```

Three hundred and eighty-nine bytes, `RET 0x4`. ECX arrives holding an object and the prologue pushes
it beside a zero, and neither is read again: the object is dropped and the one stack argument is used
only to clear its `+0x18`. `XrefsTo 0x48ba50` finds no reference, so the routine is reached through a
pointer or a table the scan does not cover (measured 2026-12-13).

The unit comes in two steps. `FUN_00478f20(player, 7, 0)` walks the pet list at `DAT_0x7bb5bc` for the
entry whose `+0x4` is 7, whose `+0xc` is the player's `+0xc` and whose `+0x20` is 0, and returns its
`+0x8`; ui-hireables-frontier.md and cursor-units.md both read PetType 7 as the mercenary.
`FUN_00463990(id, 1)` is `client_unit_find`, the bucket chain at `0x7a5e70 + (1 << 9)`. A `-1` from the
first step and a null from the second both fall into `FUN_00455f20(0x24, 2, 0)`, the internal-error
line the stash and cube handlers call with their own codes.

The scan then keeps to the left of the screen and above the control panel: `0 <= x <= (W - sign(W)) >> 1`
and `0 <= y <= H - 0x31`, with `W` and `H` at `DAT_0x71146c` and `DAT_0x711470`. With `DAT_0x7bcea0`
set — `FUN_0048b7c0` stores the resolved unit there — the cursor is tested against
`{[DAT_0x7a2858] + 0x110 .. + 0x130} x {[DAT_0x7a285c] + H - 0x5f .. - 0x3f}` through
`cursor_in_rect` (`FUN_0048a790`, unnamed-frontier.md) and the flag is cleared on a miss.

`FUN_00487990` then leaves the six dwords `0x721e3c..0x721e50` at `-1` and `DAT_0x7bcbe4`,
`DAT_0x7bcbe8`, `DAT_0x7bcbf4` and `DAT_0x7bcbf8` at 0, and `FUN_0063c1e0` on the player's own `+0x60`
ends the scan while the cursor holds an item. The walk covers the eleven records at `DAT_007bcd38`,
stride `0x14`, `{left, right, top, bottom, unused}`; `FUN_0048b3f0`, `FUN_0048b540` and `FUN_0048b7c0`
read the same table. A record whose left edge is not positive is skipped, the rest go to
`cursor_in_rect(left, top, right, bottom)`, and a hit takes the slot item through `FUN_0063bde0`.
`DAT_0x7bcbe8` is set to 1 for each hit that holds an item; a second hit on the item already at
`DAT_0x7bcbf8` stops there, and a new one writes the box centre to `DAT_0x721e3c` and
`DAT_0x721e44` with the top and bottom at `DAT_0x721e40` and `DAT_0x721e48`. The centre is the
signed sum `left + right` divided by 2 truncating toward zero (`CLTD` at `0x48bb98`, `SUB` at
`0x48bb99`, `SAR` at `0x48bb9e`, i.e. `(left + right - sign) >> 1` where `sign` is -1 for a
negative sum and 0 otherwise). The walk has no break, so the records after a hit still run.

```sh
cd tools/emu
.venv/bin/python hire_box_hover_scan.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0048ba50` | `hire_box_hover_scan` | thiscall shape, `RET 0x4`, ECX dropped and the stack argument's `+0x18` cleared. Resolves the client player's pet-list node of type 7 and the unit it names, keeping to `0 <= x <= half(W)` and `0 <= y <= H - 0x31`, clearing `DAT_0x7bcea0` when the cursor leaves the panel box, resetting the hover globals through `FUN_00487990`, stopping while the cursor holds an item, then walking the eleven records at `DAT_007bcd38` to set `DAT_0x7bcbf4` / `DAT_0x7bcbf8` and the highlight `DAT_0x721e3c..0x721e48`. `XrefsTo`: no reference (measured 2026-12-13) | `HirelingPanel::draw` in `apps/d2d/panels/hireling.cpp` keeps `hover` and `hover_box` over `scene.merc_layout.slots`; the `DAT_0x7bcea0` clearing and the `DAT_0x721e3c..0x721e48` highlight have no counterpart there |

## What belongs to it

`FUN_0048a790` (`cursor_in_rect`) is called from here twice, at `0x48bb14` and at `0x48bb65`, and
unnamed-frontier.md lists it as having this routine as its only caller. `FUN_00487990` is the reset the
stash, cube and NPC-dialog handlers call, and char-panel.md describes the same
`DAT_0x7bcbf4` / `DAT_0x7bcbf8` pair and the `DAT_0x721e3c..0x721e48` highlight for the player's own
inventory table at `DAT_0x7bcc58`, which `FUN_004873a0` walks with the same `{left, right, top, bottom}`
shape and the same stride. `DAT_0x7a2858` and `DAT_0x7a285c` are the control-panel anchors the
`in_rect_pair_7a2858` pair also uses.

`hire_click_gate` (`FUN_0048b680`, hire-click-gate.md) is the sibling with the same prologue, the same
two lookups, the same `FUN_00455f20(0x24, 2, 0)` arm, the same region test and the same panel box, and
it writes `DAT_0x7bcea0` to 1 on a box hit where this routine clears it on a miss. menu.md groups UI id
0x24 with the hire screen. `FUN_0048b7c0` stores the resolved unit at `DAT_0x7bcea0` too.

EAX is whatever the last write left, and the oracle checks it: the error return on the two bail-outs,
the cursor y on a bounds miss, the cursor item on a held item, the box bottom on a store, the left edge
of the last record when the walk ends on a skipped one, and the last helper's return otherwise.