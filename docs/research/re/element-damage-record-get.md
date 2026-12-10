# FUN_005a90e0 — `element_damage_record_get`

The getter twin of `FUN_005a8fb0` (`element_damage_record_set`, see
[element-damage-record-set.md](element-damage-record-set.md)), a 161-byte reader with
no stored pointer (`XrefsTo` finds none). Stack arguments: `[ebp+8]` unused,
`[ebp+0xc]` the record to read from, `[ebp+0x10]` unused; EDX a holder. `ret 0xc`.

## The disassembly (0x5a90e0..0x5a917e)

| Address  | Instruction                                   | Role                                          |
|----------|-----------------------------------------------|-----------------------------------------------|
| 0x5a90e3 | `test edx,edx; jz`                             | null holder jumps to the xor-0 tail            |
| 0x5a90eb | `mov eax,[edx+4]; call FUN_0064b0c0`          | element byte of the record (missiles.md)      |
| 0x5a90f7 | `movzx eax,al; cmp eax,0xc; ja`               | low byte must be at most 0xc                   |
| 0x5a90fc | `jmp [eax*4 + 0x5a9184]`                      | 13-entry dispatch table                        |

The jump table (dumped through the emu-mapped image) mirrors the setter's field map:

| Element | Target    | Returns            |
|---------|-----------|--------------------|
| 0       | 0x5a9103  | `rec[+0x08]`       |
| 1       | 0x5a910d  | `rec[+0x10]`       |
| 2       | 0x5a9117  | `rec[+0x1C]`       |
| 3       | 0x5a9121  | `rec[+0x20]`       |
| 4       | 0x5a912b  | `rec[+0x24]` (cold)|
| 5       | 0x5a9135  | `rec[+0x28]` (poison)|
| 6..9    | 0x5a913f/49/53/5d | `rec[+0x38/+0x3c/+0x40/+0x44]` |
| 0xa     | 0x5a917b  | 0 (shared tail)    |
| 0xb     | 0x5a9167  | `rec[+0x14]`       |
| 0xc     | 0x5a9171  | `rec[+0x24]`       |

Unlike the setter, no length word is involved: element 0xc answers with the damage
field at +0x24, while the setter's zeroing rule touches its +0x34 length. Slot 0xa
and each index above 0xc (plus a null holder) reaches `xor eax,eax` at 0x5a917b, so
each of those paths answers exactly 0 and none reads a field or calls FUN_0064b0c0.

## The oracle

`tools/emu/element_damage_record_get.py` hooks FUN_0064b0c0 with a synthetic element,
fills the record with distinct signed values per field and checks the handle tuple
(`[edx+4]`, with the dword at `[edx+0]` left unread) plus the returned dword. Mutants `null_holder_calls_elem`,
`holder_offset_zero`, `mask_ignored`, `element_ten_active` and
`twelve_reads_length_field` are each caught at the default count and at `--count 1`.
The MOVZX on the element answer is pinned by the masked case: a hook answer of 0x109
reads `rec[+0x44]` while the raw value would exit silently.