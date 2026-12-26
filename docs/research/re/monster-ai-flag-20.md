# Monster AI flag bit 0x20 — game.exe 1.14d

`FUN_005dd250` (`0x5dd250..0x5dd278`, 40 bytes, fastcall ECX unit, EDX flag,
plain `RET`) sets or clears bit 0x20 of the word at AI-control block +8. Its
only caller is the teleport MonUMod init `FUN_005a1600`, at `0x5a163e`
(monsters.md 26 teleport).

```
005dd250  TEST ECX,ECX                   ; unit?
005dd252  JZ 0x005dd265                   ; no: EAX = 0
005dd254  CMP dword ptr [ECX], 0x1        ; monster unit (type 1)?
005dd257  JNZ 0x005dd265                  ; no: EAX = 0
005dd259  MOV ECX, dword ptr [ECX + 0x14] ; data block
005dd25c  TEST ECX,ECX
005dd25e  JZ 0x005dd265                   ; no data: EAX = 0
005dd260  MOV EAX, dword ptr [ECX + 0x28] ; AI-control block
005dd263  JMP 0x005dd267                   ; resolved: keep EAX
005dd265  XOR EAX,EAX                     ; failed resolve: EAX = 0
005dd267  TEST EDX,EDX
005dd269  JZ 0x005dd271
005dd26b  OR word ptr [EAX + 8], 0x20
005dd270  RET
005dd271  AND word ptr [EAX + 8], 0xffdf  ; clears only bit 0x20
005dd277  RET
```

EDX non-zero sets the bit, EDX zero clears it; every other bit of the word
is preserved. There is no check on EAX itself, so a failed resolve writes
the word at address 8 and faults at `0x5dd26b` (set) or `0x5dd271` (clear).

## Oracle

`tools/emu/monster_ai_flag_20.py` runs the function as game.exe wrote it,
with no hooks. A valid case allocates a unit, a data block and an AI block,
plus a decoy block pointed at by `data + 0x2c`, so a wrong AI offset shows
in the wrong block; the AI block starts as `0xa5` bytes with only the word
at +8 set, and afterwards every byte of both blocks is compared against a
model. Invalid cases (null unit, type other than 1, null data, null AI
pointer) expect the fault at address 8. Fixed cases cover the set and
clear paths, the bit already set or clear, other bits preserved, EDX
values 0, 1 and other non-zero values, and each resolve failure.
`--mutation-check` plants eight defects in the model (`type_gate_dropped`,
`data_gate_dropped`, `ai_offset_wrong`, `flag_value_wrong`,
`clear_mask_wrong`, `edx_gate_inverted`, `null_unit_safe`, `word_wide`).
Verified 2026-12-25: 200 cases at the default count, and `--mutation-check`
at the default count and at `--count 1` on seeds 777 and 4242, each mutant
caught. No MPQs are read.

`umod_stats.py` only hooked this function as a structural stub; this oracle
runs it.
