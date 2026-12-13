# FUN_004fd5d0 — `widget_entry_hit_dispatch`

A screen-control method on the kind-2 and kind-13 widgets that char-create-table.md
describes: `FUN_004fd6c0` and `FUN_004fd770` both store it at +0x24 of the control they
allocate, and XrefsTo for the entry turns up only those two data references — dispatch runs
through the control's method table, so no direct call site exists.

## The disassembly (0x4fd5d0..0x4fd6b9)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x4fd5d7 | `MOV ESI,[EBP+8]` / `MOV EAX,[ESI]` | one stack argument P; the widget W sits at [P] |
| 0x4fd5dc | `CMP dword ptr [EAX],2` + abort trio | word 0 of W must be 2, else id 0x159 through NOTED_AT/PRINT_FATAL/EXIT_HERE |
| 0x4fd603 / 0x4fd60f | `TEST [0x6ce270],ECX` / `TEST [0x6ce268],ECX` on ECX = [W+8] | the two gadwBitMasks globals; either zero result answers 0 straight away |
| 0x4fd61b / 0x4fd62f | `SUB EDX,[EAX+0x10]`, `ADD EDX,[0x7d55a8]`, `SUB EDI,[EAX+0xc]` | the point: X = ([W+0x18]-[W+0x10]) + DAT_007D55A8, Y = DAT_007D55A4 - [W+0xc] |
| 0x4fd632 / 0x4fd63e | `MOV EAX,[EAX+0x48]`, `CMP [EAX+0x10],ECX` | entry array at [W+0x48]; a null head or a null first callback skips the walk |
| 0x4fd645 / 0x4fd662 | four signed comparisons | Y >= [e], X >= [e+4]-[e+0xc], Y < [e]+[e+8], X < [e+4] over stride-0x14 entries |
| 0x4fd67c / 0x4fd684 | `MOV EAX,[EAX+0x34]`, `CALL EAX` | the fallback: [W+0x34] — param_6 of FUN_004fd6c0 — called with P when set, else 0 |
| 0x4fd698 | `MOV ECX,[EAX+ECX*0x4+0x10]` + `CALL ECX` | the hit entry's callback, called with P; its answer is returned |

## The oracle

`tools/emu/widget_entry_hit_dispatch.py` builds its own globals, widget and entry array per
case so the coordinate arithmetic runs for real; callbacks live in fresh stub slots that
record the pushed pointer and answer a per-case sentinel — unique answers per entry index pin
which rectangle's callback ran. Modes cover the wrong marker (0x159 on the abort path), a
mask-gate miss, a solved single-entry hit inside a zero-hit array, a zero-hit array with
the fallback set, a zero-hit array with a null fallback and the no-walk shapes (null head,
null first callback). Mutants `gate_returns_one`, `hit_missed`, `fallback_skipped` and
`first_entry_skipped` plant a gate answering one, a hit read as a miss, a fallback the model expects to skip calling and a walk starting at entry 1; each is caught at the default count and at
`--count 1`.

Harness note: the callback stubs register directly in `machine.slots`, so each handler must
return the `(value, nstack)` tuple shape `_stub` expects — a bare value raises "gave no arg
count".