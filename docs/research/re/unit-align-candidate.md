# FUN_005dca20 — `unit_align_candidate`

A gated alignment question about a candidate unit, with no recorded call site
(XrefsTo came back empty, measured 2026-12-10; the TODO lists zero callers). The
unit arrives in ESI rather than on the stack; two dwords at [ebp+8] and [ebp+0xc]
(the frame cleans 0x8 bytes) become the ECX and EDX of the second callee.

## The disassembly (0x5dca20..0x5dca66)

| Address  | Instruction                                  | Role                                          |
|----------|----------------------------------------------|-----------------------------------------------|
| 0x5dca28 | `MOV EAX,[ESI]`, two signed compares         | the mode dword must be 0 or 1                 |
| 0x5dca35 | `CALL FUN_005541b0(ECX=unit)`                | the death test (combat.md); nonzero exits     |
| 0x5dca3e | `MOV EAX,[ESI+0xc4]` / `SHR 2` / `AND 1`     | bit 2 of that dword must be set               |
| 0x5dca4c | `MOV ECX/EDX,[ebp+8]/[ebp+0xc]`, `PUSH ESI`  | the frame args plus the unit as stack arg     |
| 0x5dca53 | `CALL FUN_00554200`                          | the alignment relation (area_damage_walk.md)   |

Both exit shapes reset ESP from EBP, so the pushed scratch registers are discarded
with them; the second callee's EAX rides out untouched on the pass path. The mode
dword gate matches the same unit-struct shape as `unit_below_bound` (FUN_005dc8e0):
first dword 0 or 1 here, exactly 1 there.

## The oracle

`tools/emu/unit_align_candidate.py` hooks FUN_005541b0 (plain RET, unit in ECX) and
FUN_00554200 (one-dword stack cleanup — the convention tools/emu/boss_aura_stack.py
and aura_filter.py already use) with synthetic answers around each gate. It records
the death-test and align calls with their arguments and checks the returned dword;
null units run without a fault because the function tests before it dereferences.
Mutants `mode_range_wide`, `dead_check_open`, `flag_bit_wrong` and `align_args_swapped`
are each caught at the default count and at `--count 1`.

The unit record's field meanings remain unverified against data tables; bit 2 of the
+0xc4 dword matches no named struct yet.