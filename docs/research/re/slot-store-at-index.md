# FUN_00507a10 — `slot_store_at_index`

One stack argument and no callers: the dword at `[ebp+8]` points to a record pointer R,
and XrefsTo for the entry came back empty (measured 2026-12-10). The function picks one
node of R's chain by a computed index and stores it at R+0x44 — the slot
`unlink_keyed_node` clears when it removes a node.

## The disassembly (0x507a10..0x507ae8)

| Address  | Instruction                            | Role                                        |
|----------|----------------------------------------|---------------------------------------------|
| 0x507a16 | `MOV ESI,[EAX]`                        | R = the pointer at the argument             |
| 0x507a19 | `CMP [ESI],0xc`                        | record marker; a miss pushes id 0x10d and takes the abort path below |
| 0x507a40 / 0x507a4c | `TEST [0x6ce270]` / `[0x6ce268]`, `& [ESI+8]` | two mask globals ANDed against the record's +8 field; either zero returns 0 with the slot untouched |
| 0x507a59 | `MOV EDI,[ESI+0x40]`                   | chain head; null also returns 0             |
| 0x507a6b..0x507a7d | `[R+0x18]-[R+0x10] + [0x7d55a8] + 4`, `IMUL 0x66666667` | first word; the high half is what follows |
| 0x507a85 / 0x507a9b | `[0x7d55a4]-[R+0xc]`, `IMUL 0x88888889` | second word times the signed constant; `ADD EDX,ECX` folds the raw operand into the high half before `SAR EDX,6` and the same +1 correction |
| 0x507a88..0x507a93 | `SAR EDX,3` then `+1` when bit 31 set, `EBX = 3×` | rounding-style correction on the first half's high word, then EBX = 3×Q1 |
| 0x507aa9 | `LEA EDX,[EAX+EBX*2]`                  | target index T = Q2 + 2×EBX                 |
| 0x507ab0..0x507abd | count walk, node link at +0x34        | stop when the counter meets T               |
| 0x507ac8 / 0x507acd | `MOV [ESI+0x44],EAX`; return 1       | found node stored, or NULL when the chain ran out first — either way one |

Two details worth pinning down. The multiply operands are signed: `IMUL ECX`
sign-extends both words, and the +1 corrections after each `SAR` turn a negative half
toward zero. And the walk stores whatever it stands on when the counter hits T; when the
link runs out before that it falls through storing NULL, still answering one. The abort
path (`PUSH 0x10d`, `CALL FUN_00408090`, the printer call at `FUN_00408a60`, then
`CALL FUN_00681e09`) is the fatal trio seen in other records of this batch.

## The oracle

`tools/emu/slot_store_at_index.py` hooks only the abort path — `FUN_00408090` to record
the pushed id, the printer inert, `FUN_00681e09` raising — because the body is arithmetic
plus the walk. Each case writes the mask globals and a record with a poisoned +0x44 slot,
re-rolls its first field until the computed index lands where the mode wants (inside the
chain, past its end, or exactly on the last node), then checks the stored node against an
index recomputed in Python from the same words, plus the return dword and that early-outs
leave the slot poisoned. A wrong-marker case must raise 0x10d. Mutants
`null_store_keeps_last`, `index_off_by_one`, `slot_untouched` and `gate_returns_one` plant
a last-node fallback instead of the NULL store, a walk one node short, a skipped store and
a gate that answers one; each is caught at the default count and at `--count 1`.