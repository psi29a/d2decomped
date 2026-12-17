# FUN_004fa420 — `popup_record_mask`

Stdcall, `RET 0x8`, two stack words: a record pointer and a flag. Measured 2026-12-14
over `0x4fa420..0x4fa443`: with a nonzero flag the function ORs a mask into the dword
at `record + 8`, and with a zero flag it ANDs a second mask into the same dword. The
two masks are the startup words `DAT_006ce274` and `DAT_006ce2f4`, so the field's bit 3
ends up set or cleared. frontend-mainmenus.md:33 reads this as "sets or clears its `+8`
bit 3", and chatdlg.md:320 lists it as the call that sets that bit on four chat entries.

## The disassembly

| Address | Instruction | Role |
|---------|-------------|------|
| 0x4fa420..0x4fa42a | `PUSH EBP` / `MOV EBP,ESP` / `CMP dword ptr [EBP + 0xc],0x0` / `MOV EAX,[EBP + 0x8]` / `JZ 0x004fa439` | the flag (second stack word) against zero, the record pointer in EAX |
| 0x4fa42c..0x4fa438 | `MOV ECX,[0x006ce274]` / `OR dword ptr [EAX + 0x8],ECX` / `POP EBP` / `RET 0x8` | the enable path: a nonzero flag ORs the mask into the field |
| 0x4fa439..0x4fa443 | `MOV EDX,[0x006ce2f4]` / `AND dword ptr [EAX + 0x8],EDX` / `POP EBP` / `RET 0x8` | the disable path: a zero flag ANDs the second mask into the field |

`EAX` at return is whatever the epilogue leaves, which is the record pointer on both
paths; nothing else in the record moves.

## The two masks

`DumpBytes 0x6ce274 0x6ce2f8 0x4` (2026-12-14) gives the word at `0x6ce274` the value 8
and the word at `0x6ce2f4` the value `0xfffffff7`, with a ladder in between: `0x8`,
`0x10`, `0x20` … `0x80000000`, then `0xfffffffe`, `0xfffffffd`, `0xfffffffb`. So the
enable mask is bit 3 alone and the disable mask is its complement, exactly the pair the
two docs above describe. `XrefsTo 0x6ce2f4` (2026-12-14) returns a single reader, this
function; `XrefsTo 0x6ce274` returns 51 reads, combat.md:1044 among them.

## The callers

`XrefsTo 0x4fa420` (2026-12-14) finds 82 calls in 20 functions, in the character
screen, the connecting screen and the chat/ladder handlers. names.tsv names one of
them: `popup_line_setup` (`FUN_00430520`, src-frontier.md:25) enables the four popup
records 0xcd..0xd0 with the flag 1. chatdlg.md:320 describes `FUN_0043ea70`, which sets
the bit on four entries after adding their lines.

## The oracle

`tools/emu/popup_record_mask.py` plants its own pair of masks for each case, writes a
random starting value into `record + 8` and calls the real function. It compares the
resulting field with the model and checks the rest of the record block, so a stray
write shows up as a byte that moved outside `+8`. The mutants `zero_flag_enables`,
`flag_tested_as_byte`, `masks_swapped`, `or_on_the_disable_path`,
`and_on_the_enable_path`, `field_cleared` and `mask_constant` bend the test, the masks
or the pair of paths; the run catches them at the default count and at `--count 1`.

```sh
cd tools/emu
.venv/bin/python popup_record_mask.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004fa420` | `popup_record_mask` | Stdcall `ret 8` (record, flag): a nonzero flag ORs the word at `DAT_006ce274` into `record + 8`, a zero flag ANDs the word at `DAT_006ce2f4` into it, so the field's bit 3 is set or cleared. The masks are startup words 8 and `0xfffffff7`, the last two of the bit ladder at `0x6ce274`; the disable mask has this function as its only reader. 82 calls in 20 functions, `popup_line_setup` among them. No counterpart found in the tree |