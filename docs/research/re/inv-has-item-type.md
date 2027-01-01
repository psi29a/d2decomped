# The inventory type scan (`FUN_005825b0`) — game.exe 1.14d

`FUN_005825b0` (`0x5825b0..0x58260a`, 91 bytes, custom regcall: EAX a
unit, EDI an item type code, plain `RET`) answers whether any item in the
unit's inventory is of that type. It is cited in objects.md (the
`objects_mode_small.py` group) and listed with the obelisk functions in
stubs.md; this note records its own trace and its oracle.

## The call site

One xref (`XrefsTo 005825b0`, measured 2026-12-26): `FUN_00582610` at
`0x58268f`, the OperateFn 17 handler of the obelisk (objects 80 and 90).
The call site loads EAX with `[ESI + 8]`, the operator unit, and sets
`EDI = 0x14` before the call; a nonzero answer takes the obelisk's
"the operator carries one" branch (`0x5826ae`), zero falls to
`FUN_00553380`. The obelisk objects sit in no object group, no row of
the preset table `0x748ad8` and no DS1 that LvlPrest or LvlSub names
(stubs.md), so the handler — and with it this scan — is unreachable in
stock play.

## The function

```
005825b0  MOV EAX,dword ptr [EAX + 0x60] ; the inventory head
005825b3  TEST EAX,EAX
005825b5  JNZ 0x005825d6
005825b7  PUSH 0x6d3                     ; ObjMode.cpp line
005825bc  CALL 0x00408090                ; the line's diagnostic value -> EAX
005825c1  PUSH EAX
005825c2  PUSH 0x6cc837                  ; the string, then "Diablo 2.EXE"
005825c7  CALL 0x00408a60                ; fatal error halt
005825cc  ADD ESP,0xc
005825cf  PUSH -0x1
005825d1  CALL 0x00681e09                ; exit(-1)
005825d6  PUSH ESI
005825d7  PUSH EAX                       ; the inventory head
005825d8  CALL 0x0063b2c0                ; first entry
005825dd  MOV ESI,EAX
005825df  TEST ESI,ESI
005825e1  JZ 0x00582600
005825e3  PUSH ESI
005825e4  CALL 0x0063dfd0                ; the entry's carried item
005825e9  PUSH EDI                       ; the type code
005825ea  PUSH EAX
005825eb  CALL 0x00629bb0                ; (item, type) -> nonzero when of that type
005825f0  TEST EAX,EAX
005825f2  JNZ 0x00582604                 ; answer 1
005825f4  PUSH ESI
005825f5  CALL 0x0063dfa0                ; the next entry
005825fa  MOV ESI,EAX
005825fc  TEST ESI,ESI
005825fe  JNZ 0x005825e3
00582600  XOR EAX,EAX                    ; answer 0
00582602  POP ESI
00582603  RET
00582604  MOV EAX,0x1
00582609  POP ESI
0058260a  RET
```

The unit's `+0x60` word is the inventory head, the same walk as
`unit_inventory_has_item` (`FUN_00464d20`, collision.md batch 23): first
entry from `FUN_0063b2c0`, carried item from `FUN_0063dfd0`, next entry
from `FUN_0063dfa0`. The difference is the test: instead of comparing the
carried item with EDI by identity, it asks `FUN_00629bb0(item, EDI)` —
the type/class test used across the codebase (equipment-check.md) — and
stops at the first item that passes with answer 1. An exhausted inventory
answers 0. A null head is fatal: line `0x6d3` through `FUN_00408090`,
then `FUN_00408a60` with the string at `0x6cc837` and the line hook's
answer pushed to it, then `FUN_00681e09(-1)`. Stock exit does not return;
under hooks that answer, the code falls through into the walk with the
exit hook's answer in EAX, which becomes the first-getter's argument.
The function reads one word of the unit, writes nothing, and preserves
ESI, EDI, EBX and ECX.

## Oracle

`tools/emu/inv_has_item_type.py` runs `FUN_005825b0` as game.exe wrote
it; the three inventory callees, the type test (`ret 8`) and the
diagnostic trio are hooked with the nstacks the call sites use. Each run
plants a sentinel-filled unit block whose `+0x5c` and `+0x60` words carry
two different inventories, so a read at the wrong offset walks the twin,
and compares the ordered call log, the answer in EAX, the saved
registers, the stack pointer and the whole unit block byte for byte.
Fixed cases cover the fatal null-inventory path including its
fall-through, the empty inventory, a match on the first of two entries, a
twin whose answer differs and a full miss walk; random cases re-roll the
chains and the type code. `--mutation-check` plants eight defects in the
model (`the_null_inventory_still_walks`, `the_container_offset_moves`,
`the_match_answer_is_zero`, `the_match_does_not_end_the_walk`,
`the_type_check_uses_the_entry`, `the_exhausted_answer_is_one`,
`the_first_getter_reads_the_unit`, `the_fatal_exit_code_moves`).
Verified 2026-12-26: 300 cases at the default count, and
`--mutation-check` at the default count and at `--count 1` on seeds 777
and 4242, every mutant caught by a fixed case. No MPQs are read.