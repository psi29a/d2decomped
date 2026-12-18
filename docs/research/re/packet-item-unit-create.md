# Packet item-unit create `FUN_004c0ff0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x4c0ff0..0x4c0fb0` with Ghidra headless (Disasm, 2026-12-18).
Three callees already carry rows in names.tsv: `unit_create` `FUN_004661c0`,
`item_read_bitstream` `FUN_0062e430` and the saved-header forwarder
`FUN_0062e410`; `unit_remove_table_a` `FUN_00465ee0` appears in items.md. The
twin `FUN_004c0f20` is described in items.md ("Remaining UNIT/Item.cpp
routines") as the packet-data constructor, and units.md's "which units go
where" band maps the S→C 0x9d item packet onto this pair of constructors.
`XrefsTo 0x4c0ff0` found 17 call sites (measured 2026-12-18), within the item
packet handlers `FUN_004c3070`, `FUN_004c2340`, `FUN_004c2c80`, `FUN_004c2e90`,
`FUN_004c3380`, `FUN_004c35f0`, `FUN_004c3760`, `FUN_004c3980`, `FUN_004c4aa0`,
`FUN_004c4740`, `FUN_004c4990` and `FUN_004c4c70`. Callee cleanup counts were
re-measured the same date: the saved-header forwarder and unit_create ret 0x10,
item_read_bitstream ret 0x1c, the mask test `FUN_006287a0` ret 8,
`FUN_006280d0` ret 0xc, `FUN_006280a0` ret 0x10; the two release helpers
(`FUN_00465ee0`, `FUN_00478680`) take their inputs in registers only. The name
below is the one the tracing agent chose.

```sh
cd tools/emu
.venv/bin/python packet_item_unit_create.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004c0ff0` | `packet_item_unit_create` | EAX an optional parsed descriptor (null selects the saved-header path), EBX an object block (+2 a direction byte used as minus 13 throughout, +4 the unit id, +0xd a data-block pointer); stack (location word, gate word, stamp word; `ret 0xc`). Creates one item unit and answers its pointer, or 0 when the bitstream read fails. Callers of the band above | not compared: d2d builds these units inside its own packet handlers |

## The disassembly

```text
004c0ff0 PUSH EBP frame; SUB 0x1c; PUSH ESI / PUSH EDI   ; scratch at [EBP-0x1c], status word at [EBP-4]
004c0ff7 MOVZX ESI,[EBX+2] / SUB 0xd     ; the direction byte minus 13, as ESI below
004c0ffc MOV EDI,EAX          ; the parsed descriptor; null selects the header path
004c1005 LEA EAX,[EBP-0x1c] / PUSH x4 / CALL 0x62e410   ; saved_item_header_60 on &obj[0xd]; then EDI = the scratch slot
004c1017 MOVZX EDX,[EDI+8] / MOVZX EAX,[EBP+0xc] / MOVZX ECX,[EBP+8]
004c1023 PUSH EDX / PUSH 4 / PUSH EAX / PUSH ECX / MOV ECX,[EBX+4] / CALL 0x4661c0   ; unit_create; answer kept at [EBP+0xc]
004c1035 PUSH &status / PUSH 0x60 / PUSH x2 / PUSH ESI / PUSH &[EBX+0xd] / PUSH unit / CALL 0x62e430   ; item_read_bitstream; status written to [EBP-4]
004c104a CMP dword [EBP-4],0 / JZ +27    ; a non-zero status removes and answers 0:
004c1050 MOV ECX,[EBX+4] / MOV EDX,4 / CALL 0x465ee0 / XOR EAX,EAX / RET 0xc   ; unit_remove_table_a on the id, type 4
004c1067 MOV EDX,[EDI+0xc] / PUSH 2 / PUSH EDX / CALL 0x6287a0 / TEST EAX   ; the descriptor flag word against 2; even a clear bit still runs this test
004c1079 PUSH x3 / PUSH unit / CALL 0x6280d0     ; flags the new unit when that bit is set
004c1083 CMP dword [EBP+0x10],0 / JZ end         ; only a non-zero stamp word reaches the requirement check
004c1089 PUSH 0x6dab78 / PUSH 0xfe / PUSH 0x10 / PUSH unit / CALL 0x6280a0 / TEST EAX
004c109f MOV EDX,[EBX+4] / MOV CL,0x37 / CALL 0x478680   ; a zero answer releases the id through the packer
004c10aa MOV EAX,ESI / RET 0xc          ; either way the answer is the new unit pointer (0 on the failure path)
```

## What it does

The function is the item-unit constructor of the saved-item packet band: it
turns a packet data block into one unit and hands the pointer to its caller, or
drops the unit back when parsing fails. With no parsed descriptor supplied it
first runs the saved-header forwarder on the object's +0xd field so the same
descriptor reads (+0 an id word, +8 a byte, +0xc a flag word) work on either
input; the direction byte at +2 loses 13 and travels as ESI into the reads.
unit_create takes the location word (truncated to 16 bits by MOVZX), the gate
word (likewise truncated), the constant 4 and the descriptor byte, with the id
in ECX. item_read_bitstream then reads the unit from the block and leaves a
status word; the failure path removes the id from table A through
unit_remove_table_a and answers 0. On a clean read the descriptor's flag bit 1
gates a three-word call that flags the new unit, and only when the stamp
word is non-zero does the requirement check run — a zero answer there releases
the id through the packer with CL 0x37 while a non-zero answer keeps it. The
return value is the new unit pointer on both clean paths and 0 only on the
status-word failure.

## Oracle

`tools/emu/packet_item_unit_create.py` replaces the eight callees and records
their words plus the register inputs each call site leaves behind; the
saved-header stand-in writes scripted descriptor words into the stack slot, so
the null-descriptor path exercises the same reads, and the bitstream stand-in
writes the scripted status word that selects the removal path. Six fixed cases
cover the null-descriptor flow with a release, a flag-bit-set case with a
non-zero requirement answer, the status-word failure, a clear flag bit, a zero
stamp word after the flags call and a null descriptor with a non-zero
requirement answer; random cases re-roll the direction byte (including values
below 13 that wrap), the descriptor choice, the stack words and each scripted
answer. Nine planted defects — `null_desc_header_dropped`,
`direction_offset_wrong`, `type_word_wrong`, `status_check_inverted`,
`flag_bit_wrong`, `requirement_goes_first`, `stamp_gate_ignored`,
`release_answer_inverted` and `release_id_lost` — each diverge on a fixed case
(the self-check proves it) and are caught at the default count and at
`--count 1`.

Two facts only the first run could confirm: the call sites push the address of
the +0xd field rather than the block pointer stored there, and the two stack
words enter unit_create through MOVZX word loads that truncate them to 16 bits.