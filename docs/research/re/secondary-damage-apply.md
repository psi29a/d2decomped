# FUN_005a2e00 — `secondary_damage_apply`

No direct callers (`XrefsTo` finds none); it fits the record-handler families of
the quest constructors around 0x58fa20 and 0x5985d0. ECX is an owner-ish pointer,
EDX a holder P; two stack arguments go unused; `ret 8`.

## Gates and effect (0x5a2e00..0x5a2ea4)

1. P non-null and `[P] == 3`, else silent exit.
2. `v16 = unit_stat_value(P, 0x16, 0)` — kMaxDamage per d2s_items.hpp's StatId —
   must answer above zero signed (`jle` exits). `v15` is read from stat 0x15
   (kMinDamage) alongside.
3. `X = FUN_00552fd0(owner, P)`; null or `[X+4] != 0x10f` exits before any further
   call.
4. With everything open: `w17 = unit_stat_value(X, 0x17, 0)`, `w18 = (X, 0x18, 0)`
   (kSecondaryMinDamage / kSecondaryMaxDamage), each shifted left 8 and reduced by
   0x100; the holder's v15/v16 get those deltas, negatives clamp to zero, and both
   words are written back with `FUN_00627260` (SetStat) as `(P, stat, value, 0)`.

## The oracle

`tools/emu/secondary_damage_apply.py` hooks the getter (returning from a per-
(unit, stat) table), the fetch and SetStat; it checks each call tuple in order —
which getters ran, the fetch's registers, the setters' clamped values. Mutants
`type_word_ignored`, `positive_gate_ignored`, `obj_field_ignored`, `no_clamp` and
`secondary_ids_swapped` are each caught at the default count and at `--count 1`.