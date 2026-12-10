# FUN_005a8fb0 — `element_damage_record_set`

A 238-byte setter with no stored pointer (`XrefsTo` finds none). Stack arguments:
`[ebp+8]` unused, `[ebp+0xc]` the record to write into (the 0x70-byte layout
missiles.md documents for the damage fill), `[ebp+0x10]` the value; EDX a holder.
`ret 0xc` pops the frame of three.

## The disassembly (0x5a8fb0..0x5a909b)

| Address  | Instruction                                   | Role                                        |
|----------|-----------------------------------------------|---------------------------------------------|
| 0x5a8fb6 | `cmp edx,edx; jz`                              | null holder exits before any read or call    |
| 0x5a8fbe | `mov edx,[edx+4]; call FUN_0064b0c0`          | element byte of the record (missiles.md)     |
| 0x5a8fca | `movzx eax,al; cmp eax,0xc; ja`               | low byte must be at most 0xc                 |
| 0x5a8fd3 | `jmp [eax*4 + 0x5a90a0]`                      | 13-entry dispatch table                       |

The jump table (dumped through the emu-mapped image) is:

| Element | Target    | Field written            | Length field zeroed when value <= 0 (signed) |
|---------|-----------|--------------------------|-----------------------------------------------|
| 0       | 0x5a8fda  | `[rec+0x08]`             | -                                             |
| 1       | 0x5a8fe8  | `[rec+0x10]`             | -                                             |
| 2       | 0x5a8ff6  | `[rec+0x1c]`             | -                                             |
| 3       | 0x5a9004  | `[rec+0x20]`             | -                                             |
| 4       | 0x5a9012  | `[rec+0x24]` (cold)      | `+0x30`                                       |
| 5       | 0x5a9027  | `[rec+0x28]` (poison)    | `+0x2c`                                       |
| 6..9    | 0x5a903c/4a/58/66 | `+0x38/+0x3c/+0x40/+0x44` | -                                      |
| 0xa     | 0x5a9099  | silent exit              | -                                             |
| 0xb     | 0x5a9074  | `[rec+0x14]`             | `+0x18`                                       |
| 0xc     | 0x5a9089  | `[rec+0x24]`             | `+0x34`                                       |

The four paired elements match missiles.md's "Server damage functions" table:
each writes its damage field unconditionally, and zeroes its length word only when
the value, read signed (`cmp eax,0; jg` skips), is not positive. Element 0xc shares cold's
+0x24 damage field but moves the length to +0x34. Slot 0xa and indices above 0xc
reach the shared exit at 0x5a9099 without writing.

## The oracle

`tools/emu/element_damage_record_set.py` hooks FUN_0064b0c0 with a synthetic element
and checks the handle tuple (`[edx+4]`, with the dword at `[edx+0]` left unread) plus the whole 0x70-byte record
diff against sentinel-filled expectations, so untouched fields and silent paths are
both pinned. Mutants `null_holder_calls_elem`, `holder_offset_zero`,
`pair_always_zeroed`, `pair_cond_inverted`, `cold_pair_offset_wrong`,
`element_ten_active`, `value_from_first_slot` and `mask_ignored` are each caught at
the default count and at `--count 1`. The element byte is taken with MOVZX, so a
hook answer of 0x109 behaves as element 9.