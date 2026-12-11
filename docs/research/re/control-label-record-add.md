# Kind-7 control label record — game.exe 1.14d

`FUN_00506ec0` (0x506ec0..0x506ff9, `RET 0x14`) adds a label record to a
control whose kind dword is 7. ECX the control, EDX a wide string, and five
stack words: the id, a byte flag, a value, the link mode (0 links at the tail,
anything else at the head) and a selector that also points the control's
`+0x68` at the new record. It saves the current font, allocates a 0x224-byte
record through `FUN_0040b380`, copies the string into it after a
`FUN_00526800` length gate at 0x100, asks `FUN_00502520` to split the string
into two numbers, and stores the record's field block:

| Record | Content |
|---|---|
| `+0x200` | the splitter's first answer plus 8, also the new `+0x60` span when larger |
| `+0x204` | the id stack word |
| `+0x208`, `+0x20c`, `+0x210`, `+0x214` | zero |
| `+0x218` | the byte flag, one byte |
| `+0x21c` | the value stack word |
| `+0x220` | the list link |

It then links the record into the list at `[control+0x64]`, bumps the count at
`+0x50`, restores font 1, and on a set selector stores the record at `+0x68`
and `count - 1` at `+0x54`. The only CRT contact is the kind gate at the top
(`PUSH 0xa1`, the assert trio, `CALL 0x681e09` at 0x506eec); the length gate
repeats the same fatal tail at line 0xa6. Both are traps in the oracle, which
asserts the arm is not entered with a kind-7 control and a short string.
d2d has no counterpart.

| Address | Name | Evidence |
|---|---|---|
| `FUN_00506ec0` | `control_label_record_add` | ECX the control, EDX the wide string, five stack words (`[ebp+8]` id, `[ebp+0xc]` byte flag, `[ebp+0x10]` value, `[ebp+0x14]` link mode, `[ebp+0x18]` selector), `ret 0x14`. `[control]` must be 7 (else `CALL 0x681e09`, line 0xa1); `FUN_00502ef0` saves `[control+0x40]`'s font, `FUN_0040b380` allocates 0x224 bytes, `FUN_00526800` must answer below 0x100 (line 0xa6), `FUN_005267e0` copies the string, `FUN_00502520` writes the pair. The record's `+0x200` is the pair's first word plus 8 (and raises `[control+0x60]`), `+0x204` the id, `+0x208..+0x214` zero, `+0x218` the byte flag, `+0x21c` the value, `+0x220` the link. Mode 0 walks `[control+0x64]` to the last `+0x220` and links there; any other mode makes the record the head. `[control+0x50]` is bumped, `FUN_00502ef0` runs again with ECX 1, and a set selector stores the record at `[control+0x68]` and `count - 1` at `[control+0x54]`. The 314 bytes come from the PE image at 0x506ec0..0x506ff9 (read 2026-12-11). Run: `tools/emu/control_label_record_add.py --mutation-check` (2026-12-11) |
