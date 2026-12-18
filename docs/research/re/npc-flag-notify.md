# FUN_005762c0 — `npc_flag_notify`

The debug file string the function loads at 0x6e15f0 reads `.\UNIT\SUnitNPC.CPP`,
and XrefsTo on 2026-12-17 finds four call sites: twice in `FUN_00579510`, the
handler that names.tsv credits to `scmd_npc_sell` (row 0054bb20, C→S 0x33 with
npc, item, mode and price), once in `FUN_005368f0`, and once from its own
sibling below at `0x576330`. The flag setter it drives is `FUN_006280d0`:
items.md:77 reads it as setting or clearing the mask bits of an entry in the
item flags word (`unit +0x18`), "for the 0/non-0 third argument", and
equipment-check.md uses the same call with flag 0x4000.

## The disassembly (0x5762c0..0x57631a)

| Address   | Instruction                          | Reading                                              |
|-----------|--------------------------------------|------------------------------------------------------|
| 0x5762c0  | prologue; `MOV ESI,EDX` / `MOV EDI,ECX` | ECX a unit (its +0x60 word holds an inventory pointer, as collision.md:4137 has it for units), EDX the object to flag; three stack words, cleaned by `RET 0xc`, only the second read |
| 0x5762c5  | pushes `1`, then `ESI`, `0x10`, `1` — `CALL 0x006280d0` | flag setter with object EDX, mask word 0x10 and the set third argument; runs before any gate |
| 0x5762d3  | `CMP [EBP+0xc],0` / `JZ 0x576315`     | a zero second stack word goes to the epilogue with only that call done |
| 0x5762dd  | `OR [ESI+0xc8],4`                     | when the object is non-null its +0xc8 word gains bit 4 |
| 0x5762e4  | `PUSH 0xe9` / `MOV EDX,0x6e15f0` / `CALL 0x0055f590` | the SUnitNpc type check on the object (it tests `[object] == 4`, then follows +0x60); a non-zero answer runs `CALL 0x006280d0` again at 0x5762fe with mask word 1 |
| 0x576303  | `PUSH 1` / `PUSH EDI` / `CALL 0x00621000` | the unit notifier, (unit, 1) on the stack |
| 0x57630b  | `MOV EAX,[EDI+0x60]` / pushes         | `CALL 0x0063cc70` — `inv_changed_add`, first argument the unit's +0x60 word, second the object; its result is the function's EAX |
| 0x576315  | `POP`s / `RET 0xc`                    | ESI and EDI restored on both paths (the zero-gate exit skips the `PUSH ESI`) |

Net behaviour: flag object-EDX through the item-flag setter, set bit 4 of its
+0xc8 word when gated on, ask the SUnitNpc type check about it (setting one more
flag bit on a positive answer), notify unit-ECX and finish with an inventory
change entry for the pair.

## The oracle

`tools/emu/npc_flag_notify.py` hooks the four callees — `FUN_006280d0` (three
stack words), `FUN_0055f590` (one), `FUN_00621000` (two) and `FUN_0063cc70`
(two) — logging each tagged call with its arguments, and scripts fake units in
an arena whose +0x60 word carries a chosen inventory value. For each case it
compares the call log with a Python model, the +0xc8 word afterwards, the
returned EAX (the last stub's answer along the taken path), the post-call ESP
after `RET 0xc` and the incoming ESI/EDI sentinels; random padding brings the
total to the requested `--count` (at least the fixed set's size). Six planted
defects — a dropped
gate, a missing OR bit, an ignored check answer, a zeroed notify flag word,
reversed inv_changed_add arguments and a wrong set mask — each diverge on a
fixed case and are caught at the default count and at `--count 1`. Checks
game.exe only; d2d has no counterpart yet.