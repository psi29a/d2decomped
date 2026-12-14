# The room-theme furniture engine — game.exe 1.14d

`FUN_00552200` (0x552200..0x5523b6, 439 bytes) places furniture for a room theme. It takes the theme
choice in EAX plus three stack dwords (`ret 0xc`): the caller object, the unit the furniture is placed
for, and a span record whose four dwords at `+0`/`+4`/`+8`/`+0xc` bound the area. The two wrappers
`FUN_005523c0` (`furniture_theme_select0`, choice 0) and `FUN_005523e0` (choice 1) are its only
callers: `XrefsTo 0x552200` on 2026-12-13 lists 0x5523cb and 0x5523ee. furniture-theme-select0.md
describes the choice-0 wrapper and the room-theme table that reaches it.

The choice is a signed index: `CMP ESI,[0x731eb0]` / `JGE` returns at once when it reaches the count
(2 in the stock image). Past the gate the seed object at `[[caller]+0x10f0]` steps once — the
multiplier at 0x552229 is `0x6ac690c5`, the product's low dword gains the seed's high dword with the
carry counted by `ADC EDX,EBX`, and the new low bit is the parity. The record for
`DAT_0x731ea0[parity + choice*2]` goes through `FUN_00640e90` (`d2d_objects_row`); the image holds
0x68..0x6b there, objects.txt ids 104..107, the two ArmorStand rows and the two WeaponRack rows.

The row's `+0xd0` and `+0xd4` are the margin along x and y, and the parity picks the walk:

| parity | walks | start | step | limit | other axis |
|---|---|---|---|---|---|
| 0 | x | `span[0] + margin_x` | `2 * margin_x` | `span[2] - margin_x + span[0]` | y stays at `span[1] + 1` |
| 1 | y | `span[1] + margin_y` | `2 * margin_y` | `span[3] - margin_y + span[1]` | x stays at `span[0] + 1` |

Each spot goes to `FUN_00550220` (the fits check documented at components/game/objgroups.cpp:277)
with EAX the span record, ESI a pointer to the two position dwords, EDI the margin along x and the
two stack dwords the callee pops (`ret 8`). The two walks hand it different registers: the x walk
passes ECX the unit and EDX the margin along y, the y walk passes ECX the row and EDX the unit. A 1
answer calls `FUN_00555230`, the object maker items.md and monsters.md describe, with ECX 2, EDX the
table entry for this choice's half (`DAT_0x731ea0[choice*2]` on the x walk,
`DAT_0x731ea0[parity + choice*2]` on the y walk) and seven stack dwords: position x, position y, the
caller object, the unit, 1, 0, 0. A 1 answer with a null unit reaches the internal error path
(runtime-support.md "The internal-error path") with line 0xb12 on the x walk and 0xb25 on the y walk;
`FUN_00408090` runs first, then `FUN_00408a60` with 0x6cc837, then `FUN_00681e09(-1)`.

The function is void. The epilogue restores EBX, ESI and EDI and answers with `ret 0xc` over its
three stack dwords, so the caller sees no result; `furniture_theme_select0` replaces it with 1.

| Address | Name | Evidence |
|---|---|---|
| `FUN_00552200` | `furniture_theme_engine` | 439 bytes at 0x552200..0x5523b6 (objdump listing read 2026-12-13). Choice in EAX plus three stack dwords (`ret 0xc`): a signed gate against `DAT_0x731eb0` (2), then the seed object at `[[caller]+0x10f0]` stepped by `0x6ac690c5` with the carry from adding its high dword, the new low bit as parity, `FUN_00640e90` on `DAT_0x731ea0[parity + choice*2]` (ids 104..107 in the image). The row's `+0xd0`/`+0xd4` margins drive one of two walks, each spot tested by `FUN_00550220` and, on a 1 answer with a unit, built by `FUN_00555230` with ECX 2 and seven stack dwords. A 1 answer with a null unit takes the internal error path at line 0xb12 (x walk) or 0xb25 (y walk). Void: no answer of its own. Callers `FUN_005523c0` at 0x5523cb and `FUN_005523e0` at 0x5523ee (`XrefsTo`, 2026-12-13). Run: `cd tools/emu && .venv/bin/python furniture_theme_engine.py --exe <game.exe> --mutation-check` (2026-12-13) |
