# FUN_005540d0 — `sparkly_chest_flag_get`

The getter of the sparkly-chest flag, one of the three accessors collision.md
documents as batch 29 (the necromancer-pet pair plus this). ECX a unit; no stack
word. Its two callers per XrefsTo of 2026-12-17 are FUN_00585f60 at 0x586024 —
the chest opening of drops.md "open_container", where the flag picks the forced
quality roll — and FUN_005433f0 at 0x543473; collision.md also lists the necro-pet
clear/summon site 0056d869 among its call sites.

## The disassembly (0x5540d0..0x5540f8)

| Address  | Instruction                       | Role                                              |
|----------|-----------------------------------|---------------------------------------------------|
| 0x5540d0 | `test ecx,ecx; jnz`               | a real unit skips the error path                  |
| 0x5540d4 | `push 0xa50; call FUN_00408090`   | the assert helper hands back its caller address   |
| 0x5540de | `push eax; push 0x6cc837; call FUN_00408a60` | the diagnostic: the empty string and that address |
| 0x5540ec | `push -1; call FUN_00681e09`      | `exit(-1)`, a fatal tail                         |
| 0x5540f3 | `mov al,[ecx+0x78]`               | the flag byte, into AL only — the upper EAX bits survive |
| 0x5540f6 | `ret`                             | bare ret                                         |

The null-unit assert is line `0xa50` with the empty string at `DAT_006cc837`;
the sibling getter `FUN_00554070` uses line `0xa3c` and the setter
`FUN_005540a0` (`unit+0x78 = DL`, right before this) line `0xa32`, per
collision.md — tools/emu/necro_pet_id_set.py already records that tail for the
setter. EAX answers with the byte at `unit+0x78`; only AL is written, so an
incoming EAX's upper bits come back untouched.

## The oracle

`tools/emu/sparkly_chest_flag_get.py` builds a pattern-filled fake unit (no zero
byte anywhere), hooks the diagnostic and the exit and stops the run there on the
fatal path, then compares which path happened, the diagnostic's text/site/line
tuple, the exit code, EAX including its incoming upper half, ESP, EIP at
RET_MAGIC and the whole unit block afterwards. Four fixed cases pin a flagged
unit, the null unit, an unflagged one and 0xFF; random flags fill out to
`--count`. The five mutants (`byte_read_from_plus_0x74`,
`word_read_at_plus_0x78`, `eax_upper_cleared`, `fatal_line_is_sibling`,
`gate_exits_also_for_units`) are each caught at the default count and at
`--count 1` (run of 2026-12-17).

```
cd tools/emu && .venv/bin/python sparkly_chest_flag_get.py --exe /path/to/game.exe --mutation-check
```