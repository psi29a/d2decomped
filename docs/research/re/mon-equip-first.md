# SKILLS: a class's first MonEquip row (`FUN_005d30a0`) — game.exe 1.14d

`FUN_005d30a0` (`0x5d30a0..0x5d30e3`, 68 bytes, fastcall ECX a MonStats
index, plain `RET`) is called once, from `FUN_005d6b60` at `0x5d6b8d`:

```
005d30a0  TEST ECX, ECX
005d30a2  JL 0x005d30c2                       ; negative index: 0
005d30a4  MOV EDX, [0x00744304]               ; the data tables
005d30aa  CMP ECX, dword ptr [EDX + 0xa80]    ; the MonStats count
005d30b0  JGE 0x005d30c2                      ; at or above it: 0
005d30b2  IMUL ECX, ECX, 0x1a8
005d30b8  ADD ECX, dword ptr [EDX + 0xa78]    ; the MonStats row
005d30be  TEST ECX, ECX
005d30c0  JNZ 0x005d30c5                      ; a null row pointer: 0
005d30c5  MOVZX EAX, word ptr [ECX + 0x2a]    ; the first MonEquip row
005d30c9  TEST AX, AX
005d30cc  JL 0x005d30c2                       ; negative: 0
005d30ce  MOV EDX, dword ptr [EDX + 0xbe0]    ; the MonEquip base
005d30d4  MOVSX EAX, AX                       ; sign-extended
005d30d7  LEA ECX, [EAX*8]
005d30de  SUB ECX, EAX                        ; first * 7
005d30e0  LEA EAX, [EDX + ECX*4]              ; base + first * 0x1c
005d30e3  RET
```

The bounds are signed on both sides. The null test is on the computed
row pointer (`base + index * 0x1a8`), not on the base itself. The first
index is a signed word at `row + 0x2a`, and the answer is the MonEquip
row at `[[0x744304] + 0xbe0] + first * 0x1c` (rows are 0x1c bytes).

## Oracle

`tools/emu/mon_equip_first.py` runs the function as game.exe wrote it;
it touches no callee, so nothing is hooked. The data-tables pointer at
`0x744304`, its count and table bases, and the MonStats rows come from
the case. Fixed cases cover the negative and upper bounds, a null row,
a negative first index, and first indices 0, 1 and 0x7fff.
`--mutation-check` plants four defects in the model (`bound_inclusive`,
`negative_index_accepted`, `null_row_accepted`, `index_as_byte`).
Verified 2026-12-25: 200 cases at the default count, and
`--mutation-check` at the default count and at `--count 1` on seeds 777
and 4242, each mutant caught. No MPQs are read.

`mon_equip.py` and `unit_seed_init.py` only mentioned `FUN_005d30a0`;
this oracle runs it for real.
