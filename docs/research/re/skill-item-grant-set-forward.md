# The skill_item_grant_set tail jump, `FUN_00647530`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x647530 0x647540`, `Disasm 0x647320 0x647515` and `XrefsTo
0x647530` on 2026-12-22. The oracle is
`tools/emu/skill_item_grant_set_forward.py`; it runs game.exe's own code with
the jump target hooked:

```sh
cd tools/emu && .venv/bin/python skill_item_grant_set_forward.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00647530` | `skill_item_grant_set_forward` | Nine-byte tail jump: `PUSH EBP` / `MOV EBP,ESP` / `POP EBP` cancel, then `JMP 0x647320` with the caller's stack untouched; seven `cc` up to 0x647540 | no counterpart of the jump: the port has the two callers' own code (not compared) |

## The nine bytes

```
PUSH EBP                       ; 55
MOV EBP,ESP                    ; 8b ec
POP EBP                        ; 5d
JMP 0x00647320                 ; e9 e7 fd ff ff
```

The frame cancels: `EBP` is pushed and read back, so the jump reaches
`0x647320` — `skill_item_grant_set`, per its names.tsv row — with `ESP` where
this function took it. That function takes six stack words, `(unit, owner,
skill, level, value, remove)`, and each of its five exits is `RET 0x18` (at
0x647419, 0x647449, 0x6474cd, 0x64750a and 0x647514), so the six words go to it
and come back popped by the callee. The thunk itself writes nothing but the
saved `EBP` at `[entry ESP-4]`, and returns whatever the target answers in
`EAX`.

## Callers

XrefsTo on 2026-12-22 lists four call sites over two callers, both ported:
`d2d_skills_item_grants_skill` (`FUN_0055b800`, ItemMode.cpp item skills) at
0x55bd4c and 0x55bd65, and `d2d_player_stat_change_hook` (`FUN_004609f0`) at
0x460b37 and 0x460b4e. The names.tsv row of skill_item_grant_set already records
the same two as its callers ("Reached through the jump at 0x647534").

## The oracle

The oracle hooks the target the way `add_stat_thunk.py` hooks its own: the event
records the `ESP` the jump left (zero below the thunk's entry `ESP`, the frame
having cancelled), the return word it carried and the six argument words, with
the seven registers as they stand there; then the model predicts the target's
answer back through the bare tail jump — no other register changes, the saved
`EBP` stays where the frame leaves it, the stack windows hold the words the
caller pushed, and a heap sentinel goes untouched. The fixed cases put the six
argument words over the sixty-four combinations of 0 and 1, then two sign-edge
cases.

`--mutation-check` plants one defect at a time in the model: the jump
(`tail_jump_not_taken`, `ebp_is_frame_pointer`), the words (`argument_order_swapped`,
`argument_is_zero`, `argument_slot_off_by_four`), the answer (`eax_is_zero`,
`eax_is_first_argument`), the registers and `ESP` (`ebp_not_restored`,
`esi_not_kept`, `ecx_is_first_argument`, `edx_is_zero`, `ebx_is_zero`,
`edi_is_zero`, `esp_off_by_four`, `esp_off_by_sixteen`), the stack words
(`saved_ebp_word_missing`, `return_word_missing`, `argument_word_clobbered`) and
the heap sentinel (`heap_written`). Each mutation is caught at the default count
and at `--count 1` (2026-12-22, 19 mutations).