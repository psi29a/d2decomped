# The cutscene-mode clearing tail jump, `FUN_004f9050`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x4f9050 0x4f9070`, `Disasm 0x4f5d60 0x4f5d92` and `XrefsTo
0x4f9050` on 2026-12-22. The oracle is
`tools/emu/renderer_cutscene_mode_forward.py`; it runs game.exe's own code with
the jump target hooked:

```sh
cd tools/emu && .venv/bin/python renderer_cutscene_mode_forward.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004f9050` | `renderer_cutscene_mode_forward` | Fifteen bytes: stores zero into DAT_007d55b8 (the cutscene mode word) and tail-jumps to renderer_cutscene_mode (`0x4f5d60`) with the caller's stack untouched; one `cc` up to 0x4f905f | no counterpart of the thunk: the port has the cinematic caller's own code (not compared) |

## The fifteen bytes

```
MOV dword ptr [0x007d55b8],0x0   ; c7 05 b8 55 7d 00 00 00 00 00
JMP 0x004f5d60                   ; e9 01 cd ff ff
```

then one `cc`. `0x4f5d60` is renderer_cutscene_mode, per its names.tsv row: it
reads the renderer interface pointer at `[0x7c8cc0]` — fatal through
FUN_00408090 when null — then `MOV EAX,[EAX+0x34]; JMP EAX`, a virtual call into
the interface (Disasm 0x4f5d60..0x4f5d92 on 2026-12-22). DAT_007d55b8 is the mode
renderer_mode_apply (`FUN_004f9060`, renderer-mode-apply.md) stores; this thunk
clears it to zero before handing over, so the interface sees mode 0 when asked
for the cutscene mode.

## Callers

XrefsTo on 2026-12-22 lists four sites: 0x431888 in `d2d_cinematic_play`
(`FUN_00431870`, names.tsv — its row reads "with video on (FUN_004f9050)"),
0x435272 in `FUN_00435230`, and 0x483103 plus 0x483241 in `FUN_00482ef0`; the
last three callers carry no names.tsv row.

## The oracle

The oracle hooks renderer_cutscene_mode the way `add_stat_thunk.py` hooks its
targets: the event records the `ESP` offset at target entry (zero — the tail
jump leaves it no frame), the return word it carries and DAT_007d55b8 as it
stands there (zero, since the store ran first), with the seven registers; then
the model predicts the store, the untouched stack above the entry `ESP`, the
target's answer back through the bare jump, the other registers preserved and a
heap sentinel untouched. The fixed cases put the slot's old value on 0, 1, the
unsigned max, 2 and the sign edge with distinct incoming registers; random cases
add colliding values.

`--mutation-check` plants one defect at a time in the model: the jump
(`tail_jump_not_taken`, `target_esp_off_by_four`), the store (`mode_store_skipped`,
`mode_store_is_one`), the words it would carry (`carried_word_is_zero`), the
registers (`eax_clobbered_at_target`, `eax_is_zero`, `esi_not_kept`,
`edi_is_zero`, `edx_is_zero`, `ebx_is_zero`, `ebp_is_zero_final`), what the slot
holds afterwards (`final_slot_keeps_old_value`) and the stack and heap words
(`entry_word_missing`, `esp_off_by_four`, `heap_written`). Each mutation is caught
at the default count and at `--count 1` (2026-12-22, 16 mutations).