# FUN_00650ca0 — `grid_entry_relocate_validated`

A relocation question with zero recorded callers (XrefsTo for the entry came back
empty, measured 2026-12-10). It takes five stack dwords, RET 0x14: arg1 a record o,
arg2 a pointer whose first dword must be 0 or 1, arg3 compared later against [o+0x1c],
and args 4/5 two more coordinates. Arg1 carries word fields at +2/+6 (coordinates), an
owner pointer at +0x1c, flags at +0x34 and three room records at +0x48/+0x4c/+0x50.

## The disassembly (0x650ca0..0x650d60)

| Address  | Instruction                                | Role                                            |
|----------|--------------------------------------------|-------------------------------------------------|
| 0x650ca3 | `MOV EAX,[EBP+0xc]` chain                   | arg2 null or first word outside {0,1} → assert 0x50d |
| 0x650cfe | `CALL FUN_0064ef10`                         | grid occupancy check on o: ECX=[o+0x1c], EDX the zero-extended word at +2, seven dwords of stack below |
| 0x650d05 | nonzero → pops and XOR                      | an occupied entry ends the run with zero; no other callee runs |
| 0x650d15 | `OR [ESI+0x34],1`                           | bit 0 of +0x34 when [o+0x1c] differs from arg3   |
| 0x650d34 | `CALL FUN_0064fb90`                         | the dynamic-pair setter chat.md documents, given ((arg4<<16)+0x8000, (arg5<<16)+0x8000) with arg3 on the stack |
| 0x650d3f | `CALL FUN_00463740`                         | does arg3's room accept the spot from args 5/4; zero → assert 0x524 |
| 0x650d52 | `CALL FUN_006507b0`                         | end the record on its own spot (missiles.md), then one comes back |

Two details worth pinning down. The occupancy helper's stack layout puts word[o+6] as
its first stack dword and arg3, args 4/5 above the three room records — the caller loads
each field just before pushing it, so EDX arrives carrying the zero-extended word at +2
as an eighth value in a register. And the guard checks only arg2: arg3 is dereferenced
nowhere and compared, not validated.

## The oracle

`tools/emu/grid_entry_relocate_validated.py` hooks the four callees with their real stack
cleanups (7, 3, 1 and 0 dwords), each recording its call tuple — registers plus stack
dwords — and answering from a per-case table; the assert path is watched by hooking
FUN_00408090 to note the id, FUN_00408a60 inert and FUN_00681e09 raising. Checks are the
return dword, the tuples in order, the +0x34 bit read back from memory and, on the early
path, that nothing else ran and no byte of the record moved. Mutants `early_return_zero`,
`flag_or_dropped`, `relocate_skipped` and `always_one` plant a follow-through past an
occupied entry, a dropped flag bit, a skipped dynamic-pair call and a forced one; each is
caught at the default count and at `--count 1`. Guard cases cover the null pointer and an
out-of-range first word (both must raise 0x50d) and a rejected subtile (must raise 0x524).

The record's field meanings stay descriptive; the wiring above is what pins them down.