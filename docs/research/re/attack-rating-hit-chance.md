# FUN_005a88e0 — `attack_rating_hit_chance`

A 42-byte adapter with no stored pointer (`XrefsTo` finds none; it is reached only
through a computed or table-driven reference). Stack arguments: `[ebp+8]` attacker,
`[ebp+0xc]` target; ECX an extra unit.

## The disassembly (0x5a88e0..0x5a8907)

| Address  | Instruction                                  | Role                                     |
|----------|----------------------------------------------|------------------------------------------|
| 0x5a88e5 | `test ecx,ecx; jz`                           | null unit skips the read                  |
| 0x5a88ed | `call FUN_00625480(unit, 0x13, 0)`           | kToHit rating (d2s_items.hpp StatId 19)   |
| 0x5a88fb | `call d2d_combat_hit_chance(att, tgt, r, 1)`  | the To-hit core of combat.md              |
| 0x5a8900 | `neg eax; sbb eax,eax; neg eax`              | any non-zero becomes exactly 1            |

The rating unit (incoming ECX) and the rolled attacker (stack arg 1) are different
values by design, so callers can roll for one unit while pricing another's kToHit.

## The oracle

`tools/emu/attack_rating_hit_chance.py` hooks the stat getter and FUN_0057d9b0 with
a synthetic rating and roll answer; it checks which calls happen and each tuple,
plus the strict boolean return. Mutants `null_unit_reads_stat`,
`stat_from_stack_attacker`, `rating_not_passed`, `last_stack_arg_zero` and
`roll_result_not_normalized` are each caught at the default count and at
`--count 1`.