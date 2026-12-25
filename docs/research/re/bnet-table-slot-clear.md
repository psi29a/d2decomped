# The battle.net table slot clear, `FUN_00520c00`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x520c00 0x520c16` and `XrefsTo 0x520c00` on 2026-12-22. The oracle is
`tools/emu/bnet_table_slot_clear.py`; it runs game.exe's own code with no hooks:

```sh
cd tools/emu && .venv/bin/python bnet_table_slot_clear.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00520c00` | `bnet_table_slot_clear` | No stack word: CL is the slot number, scaled by four and stored with zero into one dword of `DAT_0x882128` and the same index of `DAT_0x8822a8` | no counterpart found in d2d (not compared) |

## The twenty-two bytes

```
MOVZX EAX,CL               ; 0f b6 c1      the slot number, zero-extended
ADD EAX,EAX                ; 03 c0         x2
ADD EAX,EAX                ; 03 c0         x4: a dword offset
XOR ECX,ECX                ; 33 c9         the value to store
MOV [EAX+0x882128],ECX     ; 89 88 28 21 88 00   that slot of the first table
MOV [EAX+0x8822a8],ECX     ; 89 88 a8 22 88 00   the same index of the second table
RET                        ; c3
```

Both tables are dword arrays indexed by CL, which is how their other members read them:
`bnet_table_882128` (`FUN_00520bf0`, names.tsv) returns `[CL*4 + 0x882128]`,
`bnet_table_8822a8` (`FUN_00520c20`, names.tsv) returns `[CL*4 + 0x8822a8]`, and the
setter at 0x520c30 writes `[CL*4 + 0x8822a8]` from EDX. src-logon-word-dispatch.md:90
calls this function "the clear half of the reply arrays" and its table above records the
two indices the senders pass — 0x31 on the CHANGEPASSWORD branch and 0x56 on the other;
srp-sha.md:150 mentions the same clearing before a hash round.

## Who clears what

| Site | Function | What it does around the call |
|---|---|---|
| 0x51ac71, 0x51b2e5, 0x51b4f9, 0x51b7de, 0x51b918 | `d2d_bnet_get_channel_list`, `d2d_bnet_get_game_list`, `d2d_bnet_logon_realm`, `d2d_bnet_write_user_data`, `d2d_bnet_request_user_data` (names.tsv) | One unconditional call each before the reply is read; bnclient.md:189 groups them as clearing the two tables, sending, then waiting |
| 0x51c372, 0x51c38c | `FUN_0051c350`, `logon_word_send_pick`'s frame (src-logon-word-dispatch.md:22) | The word-1 branch clears through it with CL = 0x56 before `FUN_005221f0` |
| twelve further sites | the bnet logon and realm senders | `XrefsTo 0x520c00` on 2026-12-22 lists twenty call instructions, some of them inside frames Ghidra has not split |

## The oracle

`tools/emu/bnet_table_slot_clear.py` runs the real stores and reads back a twenty-byte
window placed eight bytes before each target dword, filled with a pattern that is not
zero, so both the cleared slot and its neighbours are compared. Fixed cases use the two
documented indices plus two small ones; random cases draw the rest from `--seed`. The
run also compares EAX (the scaled index the function leaves behind), ECX (which it
zeros), the return word and ESP against the model. Eleven mutations are caught at the
default count and at `--count 1`: the slot four bytes over, one byte high, a single byte
cleared instead of a dword, one table left alone, the second store repeating the first
table's address, a non-zero value stored, the index reported unscaled, ECX assumed to
keep the caller's byte, the return word missing and ESP off by four after the `RET`.
