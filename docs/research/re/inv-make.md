# The inventory record maker (`FUN_0063abd0`) — game.exe 1.14d

`FUN_0063abd0(pool, owner)` — stdcall, two stack words, `ret 8` — makes an
inventory record. inventory.md:15 documents the record it builds (0x40 bytes,
`+0` magic `0x1020304` every entry point checks, `+4` the pool, `+8` the owner
unit) and :200 lists this function among "make, empty and free the record";
this note records the exact trace and its oracle.

## The call sites

Seventeen xrefs (`XrefsTo 0063abd0`, measured 2026-12-27): `FUN_00541990`,
`FUN_00562660`, `FUN_00573b20`, `FUN_00466360`, `FUN_004ae8d0`, `FUN_00460bf0`,
`FUN_004aedd0`, `FUN_00533c70`, `FUN_0056aa50`, `FUN_00536070`, `FUN_005348c0`,
`FUN_00536d10`, `FUN_00537230`, `FUN_00578790`, `FUN_0054ced0`, `FUN_00573cb0`
and `FUN_004c1910`. The client player set-up `FUN_00460bf0` passes `(0, unit)`
only when the unit's `+0x60` is null (unit-player-trace.md:27), and the monster
init block does the same (client-monster-init.md:18).

## The function

```
0063abd0  PUSH EBP / MOV EBP,ESP / PUSH EBX
0063abd4  MOV EBX,[EBP + 0x8]              ; pool
0063abd7  TEST EBX,EBX / PUSH ESI / PUSH EDI
0063abdb  MOV EDI,[EBP + 0xc]              ; owner
0063abde  JNZ 0x0063abe7                   ; a pool: used as it stands
0063abe0  TEST EDI,EDI / JZ 0x0063abe7     ; both zero: the pool stays zero
0063abe4  MOV EBX,[EDI + 0x8]              ; else the owner's +8 is the pool
0063abe7  PUSH 0x0 / PUSH 0x22d            ; the allocation's line and flag word
0063abee  PUSH 0x6ea918                    ; ".\INVENTORY\Inventory.cpp" (game-strings.tsv:3152)
0063abf3  MOV EDX,0x40                     ; the record's bytes
0063abf8  MOV ECX,EBX
0063abfa  CALL 0x0040b430                  ; alloc_checked(pool in ECX, size in EDX)
0063abff  MOV ESI,EAX
0063ac01  TEST ESI,ESI / JNZ 0x0063ac0c
0063ac05  POP EDI / POP ESI / POP EBX / POP EBP / RET 0x8   ; null: answer 0
0063ac0c  PUSH 0x40 / PUSH 0x0 / PUSH ESI
0063ac11  CALL 0x00681ef0                  ; the CRT memset zeroes the record; caller pops
0063ac16  ADD ESP,0xc
0063ac19  TEST EDI,EDI
0063ac1b  MOV dword ptr [ESI],0x1020304    ; the magic (inventory.md)
0063ac21  MOV dword ptr [ESI + 0x4],EBX    ; the pool it used
0063ac24  MOV dword ptr [ESI + 0x8],EDI    ; the owner
0063ac27  JZ 0x0063ac32                    ; no owner: nothing links
0063ac29  MOV dword ptr [EDI + 0x60],ESI   ; the owner's inventory word
0063ac2c  MOV EDI,[EDI + 0xc]              ; the owner's unit id
0063ac2f  MOV dword ptr [ESI + 0x24],EDI   ; copied to record +0x24 (corpse-take-permission.md:18)
0063ac32  POP EDI / MOV EAX,ESI / POP ESI / POP EBX / POP EBP / RET 0x8
```

A null answer from the allocator returns 0 with nothing else run; the record's
`+0x24` holds the owner's unit id. EBX / ESI / EDI are restored on both paths.

## Oracle

`tools/emu/inv_make.py` runs `FUN_0063abd0` as game.exe wrote it; only the
checked allocator is hooked and the CRT memset at `FUN_00681ef0` runs for real.
Every case plants sentinel-filled record and owner blocks (the owner's pool and
id words at +8 and +0xc, its link word at +0x60), then compares the answer in
EAX, the allocation log (pool, size, file, line, flag), the whole 0x40-byte
record and its untouched tail, every byte of the owner block, and the restored
registers. Fixed cases cover an owner-only make, a pool-only make, both words
zero, both words set, and the allocator answering null; random cases re-roll
them. `--mutation-check` plants six defects in the model
(`the_pool_fallback_is_not_taken`, `the_owner_link_is_skipped`,
`the_magic_word_changes`, `the_alloc_line_moves`,
`the_failed_alloc_is_not_checked`, `the_owner_id_offset_moves`). Verified
2026-12-27: 300 cases at the default count, and `--mutation-check` at the
default count and at `--count 1` on seeds 777 and 4242, every mutant caught by
a fixed case. No MPQs are read.