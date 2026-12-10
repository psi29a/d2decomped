# FUN_005a94c0 — `los_within_range`

A 104-byte probe with no stored pointer (`XrefsTo` finds none). The offset arrives in
registers at entry - ECX the x component, EAX the y component - EDX a room-like
pointer (the same null-check shape FUN_004cc800 uses before its own collision test),
and three stack slots: `[ebp+8]` a squared-distance limit, `[ebp+0xc]` the start
point's x, `[ebp+0x10]` its y. `ret 0xc`.

## The disassembly (0x5a94c0..0x5a9525)

| Address  | Instruction                                    | Role                                          |
|----------|------------------------------------------------|-----------------------------------------------|
| 0x5a94c6 | `test edx,edx; jnz`                             | null room returns 0 before any read or call    |
| 0x5a94dd | `imul edi,ecx; imul ebx,eax; add edi,ebx`      | ecx*ecx + eax*eax, 32-bit wrap                 |
| 0x5a94e5 | `cmp edi,[ebp+8]; jle`                          | the sum must be at most the limit (signed)     |
| 0x5a94f5 | locals `{[ebp-0x10],[ebp-0xc]}` / `{[ebp-8],[ebp-4]}` | the two endpoint pairs               |
| 0x5a9513 | `call FUN_0064e260`                             | room line walk, mask 4                         |
| 0x5a9518 | `neg eax; sbb eax,eax; add eax,1`               | clear (walk answer 0) becomes exactly 1        |

The two pushed local pairs wire the walk as (room, &(x, y), &(x+ecx, y+eax), 4):
the start point from the stack slots and the end point one offset away. FUN_0064e260
is the room line walk documented in monster-ai.md ("Line of sight") - it answers 0
when the line stays clear and 1 when a collision word matches the mask or the line steps outside the room set - so this probe's answer is the inverted booleanisation, matching
the `iVar1 == 0` shape of FUN_00645910 (verified against components/game/ai.cpp).

## The oracle

`tools/emu/los_within_range.py` hooks FUN_0064e260 with a synthetic answer and checks
the four-argument tuple - both endpoint pairs, in order, plus mask 4 - and the
returned dword; EAX must be supplied through `regs=` because emu.call clears it. The
fixed cases pin the gate boundary (sum equal to the limit still calls), a 32-bit
wrap sum, the null-room path making no call, and both walk answers. Mutants
`null_room_proceeds`, `range_gate_strict_less`, `limit_from_second_arg`,
`pair_order_swapped`, `point_endpoints_ignored`, `dy_offset_ignored`, `mask_wrong`
and `polarity_inverted` are each caught at the default count and at `--count 1`.
A role swap of dx and dy is undetectable by construction: the gate compares sums of
squares, which the swap leaves unchanged.