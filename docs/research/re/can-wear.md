# FUN_004c10e0 — `can_wear`

The can-wear check equipment_check gates its passes with (equipment-check.md
"Shape" 1 and 2): fastcall ECX the unit, EDX the item. It answers a nonzero
record handle when the requirements pass and 0 when they do not; net-packets.md
ids 0x47/0x48 describe the packet side ("checked against its requirements
(`FUN_004c10e0`), item flag 0x4000 set or cleared"). tools/emu/equipment_check.py
hooks it as "can_wear" (line 292 there), so the name follows that oracle. XrefsTo
on 2026-12-17 lists one caller function, equipment_check FUN_004c1350, at three
sites (/tmp/t531_xref.txt).

The four callees have no names.tsv rows and are cited by address, as
src-slot-panel.md does for two of them: `0x62eaf0` takes (item, unit, 0, 0, 0, 0)
on the stack and pops six words — it gates on the item's type word 4, looks the
item up through FUN_006335f0 and answers a record handle or 0; `0x62e740` is the
item's signed class word (a table at 0x744304 indexed through FUN_0062b400, with
the type-4 gate of its own); `0x63bde0(inventory, slot)` is the inventory slot's
item (drops.md and weapon-switch.md call it that way); `0x629bb0(item, row)` is
the item's ItemTypes test.

## The disassembly (0x4c10e0..0x4c1158)

| Address   | Instruction                          | Reading                                                |
|-----------|--------------------------------------|--------------------------------------------------------|
| 0x4c10e7  | `PUSH 0` ×4, `PUSH ESI`, `PUSH EDI`  | the lookup runs with (item, unit, four zero out words)  |
| 0x4c10fc  | `JZ`                                 | a null record answer leaves EAX at 0 — the item fails   |
| 0x4c1103  | `PUSH EDI; CALL 0x62e740`            | the class word; zero answers the record handle itself — no restriction |
| 0x4c110d  | `[ESI+0x60]`, slot 4                 | `0x63bde0(inventory, 4)`: the first lookup, regardless of the queried item's location |
| 0x4c111c  | `JNZ`                                | another item sits there; only when slot 4 contains the queried item is slot 5 read — slots 4 and 5 are the two hands' body cells (weapon-switch.md:205) |
| 0x4c112a  | `JZ`                                 | an empty slot answers 0 without reading the class again |
| 0x4c112c  | second `CALL 0x62e740`, `CALL 0x629bb0` | the class word read a second time, then the ItemTypes test on (slot item, class) |
| 0x4c1145  | tails                                | the record handle on a pass, `XOR EAX,EAX` on a failure; EBX/ESI/EDI pop back as sent while the saved ECX slot goes with `MOV ESP,EBP`; plain RET |

So a class-restricted item is checked against slot 4 first (whatever occupies it, regardless of the queried item's location), and slot 5 only when slot 4 holds the queried item itself; an unrestricted one passes with its record.

## The oracle

`tools/emu/can_wear.py` plants the unit (its +0x60 inventory pointer) and the
item; the four callees are hooked — the lookup answers a planted record handle or
0, `0x62e740` answers the scripted class word for the item on both of its calls,
`0x63bde0` answers per (inventory, slot) and `0x629bb0` answers the planted test
result. Six fixed cases cover a null lookup answer, the class word zero, a
passing test on another item's slot, a failing test through the slot-5
substitution, an empty slot 5 behind the substitution and an empty slot 4; random
padding brings the total to 60. The comparison is the ordered log — with the
lookup's two arguments and the test's (slot item, class) pair — the answer EAX,
ESP after the plain RET and EBX/ESI/EDI restored as sent. Six planted defects —
the null lookup answering 1, a zero class word walking on instead of answering
the record, the slot-5 substitution skipped, the test run with the wrong item
word, the second class read missing from the log and the failing test still
answering the record — each diverges on a fixed case; caught at the default count
and at `--count 1`. No counterpart in d2d: this check is not ported (deviations.md
line 18 names the player's `can_wear`).