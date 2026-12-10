# FUN_005bf060 — `item_stat_carry_to_unit`

A frame function with one meaningful stack argument at [ebp+8] (source object A), the
destination unit in EDX and 0x14 bytes of stack arguments cleaned on return. XrefsTo
for the entry came back empty (measured 2026-12-10): no recorded call site and no data
reference, so which structure A is comes from its callees — FUN_00629da0 below requires
a word 4 at +0, a class that repo docs elsewhere treat as an item.

## The disassembly (0x5bf060..0x5b1b0f)

| Address  | Instruction                                 | Role                                        |
|----------|---------------------------------------------|----------------------------------------------|
| 0x5bf06c | `CALL FUN_00629da0(A)`                      | the code getter: `[[A+0x14]+0x28]`          |
| 0x5bf075 | `JL 0x5bf0a8`                                | a negative code returns 0                    |
| 0x5bf07c | `CMP ESI,[tables+0xbd4]` / `JGE 0x5bf0a8`   | the same bound unit_stat_value uses         |
| 0x5bf089 | `CALL FUN_00625480(A, 0x47, 0)`             | stat 0x47 of A through the ItemStatCost rows |
| 0x5bf090 | `JZ 0x5bf0a8`                                | a zero stat value returns 0                  |
| 0x5bf097 | `CALL FUN_006272b0(unit, code, value, 0)`   | adds the value to the unit's list           |
| 0x5bf0a5 | `RET 0x14` on both exits                     | 1 for a carried stat, 0 otherwise            |

The tables pointer comes from the global at 0x744304 and +0xbd4 holds its row count —
the bound unit_stat_value documents at char-panel.md and its own disassembly repeats.
FUN_006272b0 gates on a non-zero third argument (which this caller guarantees, since a
zero stat value exits earlier) and forwards to FUN_00627030, the stat list add that
drops.md documents; with layer 0 the entry key is the code and the delta is A's stat
0x47 value.

## The oracle

`tools/emu/item_stat_carry_to_unit.py` stages its own tables pointer at the global
0x744304 with a chosen row count, hooks the three callees with their real stack
cleanups (RET 4, RET 0xc, RET 0x10) and checks each call tuple plus the return against
the model above. Mutants `neg_id_gate_open`, `count_gate_inclusive`,
`zero_stat_sets_anyway`, `stat_id_wrong`, `layer_wrong` and `set_tuple_swapped` are
each caught at the default count and at `--count 1`. The bound cases cover a negative
code, a code exactly at the row count and codes inside it; a case generator picks each.