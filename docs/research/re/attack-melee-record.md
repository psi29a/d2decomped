# The plain attack's melee record: FUN_0056f115

`FUN_0056f115` is the branch of Attack's do-function that runs when its unit wields no bow or
crossbow. It builds a hit record in the caller's own reserved bytes, puts it through the driver's
hit helpers and then either hands the pair to `skill_target_flag` or resolves the blow itself.

## Where it starts from

The block has no prologue: `XrefsTo 0x56f115` (measured 2026-12-23) lists one site into it, the
conditional jump at `0x56f0af` in `FUN_0056f070`, taken when
`FUN_0064f460` answers 0. So EBP is that caller's frame pointer, its second stack argument is read
from `[EBP + 0xc]`, and the `SUB ESP,0x70` at 0x56f073 leaves the 0x70 bytes this block uses as its
record buffer at `[EBP - 0x70]`. ESI and EDI come from the same prologue: ESI is the unit that was
in EDX — the one whose flags took `OR [ESI + 0xc4], 0x40` at 0x56f080 — and EDI the one that was in
ECX. d2d calls the caller the plain attack (`components/rules/combat/skills.hpp:124`, `kAttack`).

## Disassembly (0x56f115..0x56f1ea, measured 2026-12-23)

```asm
0056f115  PUSH EBX                       ; the caller's frame stays up: no PUSH EBP here
0056f116  PUSH ESI
0056f117  PUSH EDI
0056f118  CALL 0x00553540                ; no argument word pushed
0056f11d  MOV EBX,EAX                   ; the hit pointer, in EBX from here on
0056f11f  TEST EBX,EBX
0056f121  JNZ 0x0056f12c
0056f123  POP EBX / POP EDI / POP ESI   ; a null answer returns at once, EAX still that zero
0056f126  MOV ESP,EBP
0056f128  POP EBP
0056f129  RET 0x8
0056f12c  PUSH 0x70                     ; the record buffer's size
0056f12e  LEA EDX,[EBP + -0x70]
0056f131  PUSH 0x0
0056f133  PUSH EDX
0056f134  CALL 0x00681ef0                ; memset, plain RET: ADD ESP,0xc drops the three words
0056f139  ADD ESP,0xc
0056f13c  PUSH 0x0
0056f13e  PUSH 0x0
0056f140  PUSH 0x145                     ; a stat id
0056f145  PUSH ESI
0056f146  CALL 0x00625480                ; RET 0xc: it pops three of those four words
0056f14b  PUSH EAX                       ; the stat answer ...
0056f14c  PUSH EBX                       ; ... and the hit pointer
0056f14d  MOV EDX,ESI
0056f14f  MOV ECX,EDI
0056f151  CALL 0x0057ec10                ; RET 0xc: one word more than the site pushes
0056f156  OR dword ptr [EBP + -0x70],0x2 ; the record's first word gains bit 1
0056f15a  LEA EDX,[EBP + -0x70]
0056f15d  MOV ECX,ESI
0056f15f  MOV word ptr [EBP + -0x6c],AX  ; that call's answer, at the record's +4
0056f163  CALL 0x005d3ac0                ; charges before, ECX the unit in ESI, EDX the buffer
0056f168  PUSH 0x80
0056f16d  PUSH 0x0
0056f16f  LEA EAX,[EBP + -0x70]
0056f172  PUSH EAX
0056f173  PUSH EBX
0056f174  MOV EDX,ESI
0056f176  MOV ECX,EDI
0056f178  CALL 0x0057b7d0                ; RET 0x10: the roll, (hit, buffer, 0, 0x80)
0056f17d  LEA EDX,[EBP + -0x70]
0056f180  MOV ECX,ESI
0056f182  CALL 0x005d3ba0                ; charges after
0056f187  PUSH 0x80
0056f18c  LEA ECX,[EBP + -0x70]
0056f18f  PUSH ECX
0056f190  PUSH EBX
0056f191  MOV EDX,ESI
0056f193  MOV ECX,EDI
0056f195  CALL 0x0057dbf0                ; RET 0xc: the record is applied, (hit, buffer, 0x80)
0056f19a  PUSH 0x26
0056f19c  PUSH ESI
0056f19d  CALL 0x0063a7b0                ; RET 8: a state test on the unit, id 0x26
0056f1a2  TEST EAX,EAX
0056f1a4  JZ 0x0056f1bc
0056f1a6  MOV EDX,dword ptr [EBP + 0xc]  ; the caller's second stack argument
0056f1a9  PUSH EDX
0056f1aa  MOV EDX,ESI
0056f1ac  MOV ECX,EDI
0056f1ae  CALL 0x0056c2d0                ; skill_target_flag; its answer is this block's EAX
0056f1b3  POP EBX / POP EDI / POP ESI
0056f1b6  MOV ESP,EBP
0056f1b8  POP EBP
0056f1b9  RET 0x8
0056f1bc  MOV EDX,EBX                    ; the record read: ECX the unit, EDX the hit pointer
0056f1be  MOV ECX,ESI
0056f1c0  CALL 0x0057d690                ; plain RET; its answer only gates the next call
0056f1c5  TEST EAX,EAX
0056f1c7  JZ 0x0056f1d3
0056f1c9  PUSH EAX
0056f1ca  MOV EDX,ESI
0056f1cc  MOV ECX,EDI
0056f1ce  CALL 0x005d5220                ; RET 4: the record's finisher is released
0056f1d3  PUSH 0x0
0056f1d5  PUSH EBX                       ; the hit pointer again, not the record's answer
0056f1d6  MOV EDX,ESI
0056f1d8  MOV ECX,EDI
0056f1da  CALL 0x0057d4f0                ; RET 8: resolve it, with 0 whatever the read answered
0056f1df  POP EBX / POP EDI
0056f1e1  MOV EAX,0x1
0056f1e6  POP ESI
0056f1e7  MOV ESP,EBP
0056f1e9  POP EBP
0056f1ea  RET 0x8
```

## What that says

- Two exits give back a value: the getter's own answer when it is null (so 0), and 1 on the resolve
  path. The `skill_target_flag` path hands back that callee's answer, unchanged.
- Each exit rebuilds ESP from EBP, so the words each callee pops — and the two places where a
  callee pops a number of words different from what its site pushes — cannot upset the caller.
- `FUN_00553540` gets its arguments without a single push: it reads `[EBP + 0x8]` and `[EBP + 0xc]` of
  its own frame, which are this block's pushed EDI and ESI, and its `RET 8` pops them. The same
  trick is inside `skill_target_flag` (`0x56c2e1`).
- The record read at 0x56f1c0 decides only whether the finisher is released; the resolve call takes
  EBX, the getter's answer, either way, with a zero second word.
- The buffer is written in two places and nowhere else by this block: bit 1 of its first dword
  (0x56f156) and the low half of `FUN_0057ec10`'s answer at its +4 (0x56f15f). The two charge
  helpers `FUN_005d3ac0` and `FUN_005d3ba0` receive it through EDX; `FUN_0057b7d0` and
  `FUN_0057dbf0` instead receive it on the stack (their call sites set EDX to ESI). What each
  does with it is outside this claim (not traced).

## Callees

- `FUN_00553540` — the target derivation; `RET 8`, its two words read from the caller's pushed
  registers (`0x553540..0x553566`, measured 2026-12-23).
- `FUN_00681ef0` — memset, plain RET (`0x681f69`).
- `FUN_00625480` — the stats-list read of names.tsv, `RET 0xc` at `0x6254dd`, reading `[EBP + 0x8]`
  to `[EBP + 0x10]`.
- `FUN_0057ec10`, `FUN_0057b7d0`, `FUN_0057dbf0`, `FUN_0057d4f0`, `FUN_0057d690` — the combat hit
  helpers, combat.md "The record"; their return words are `RET 0xc`, `RET 0x10`, `RET 0xc`,
  `RET 8` and a plain RET.
- `FUN_005d3ac0` / `FUN_005d3ba0` — the charges' damage pair (skills.md), both ending in a plain
  RET (`0x5d3b92`, `0x5d3ca1`) with ECX the unit and EDX the buffer.
- `FUN_0063a7b0(unit, id)` — a state test, `RET 8`; combat.md reads it as the `meleeonly` set for
  id 0x26.
- `FUN_0056c2d0` (`skill_target_flag`, 55 bytes, `ECX` game, `EDX` unit, one unused stack word,
  `RET 4`): sets bit `0x40` on `unit + 0xc4` when `unit != NULL`, calls
  `FUN_00553540(game, unit)` (`RET 8`), returns 0 when that answers null, otherwise calls
  `FUN_0057d4f0(ECX=game, EDX=unit, target, 0)` (`RET 8`) and returns 1. Verified by
  `cd tools/emu && uv run python skill_target_flag.py --exe /path/to/game.exe --mutation-check`
  (5 cases covering null/non-null unit and null/non-null target, catching all 8 bytecode mutations).
- `FUN_005d5220` — frontier-ring.md and function-ids.md.

## Callers

One site into the block, the conditional jump at `0x56f0af` of `FUN_0056f070` (`XrefsTo`, measured
2026-12-23); `game-calls.tsv` lists that boundary and the eleven calls above it.

## Oracle

`tools/emu/attack_melee_record.py` runs the block under unicorn with a frame of its own: EBP points
at a scripted word holding the caller's saved frame pointer, then the return magic and two stack
words, and `[EBP - 0x70]` is a cleared buffer inside the same allocation. ESI and EDI are the case's
two units. Each callee is hooked with the case's answers; the memset hook zeroes for real so the
buffer's words afterwards are predictable. A case diffs the whole call log — name, arguments, answer
— against a model, plus those buffer bytes, EAX at the exit and EBP coming back as the saved
pointer. Six fixed cases cover the null target, both ways out and a record that is not there; the
rest come from a seeded generator. The mutation check plants these model faults:
`target_null_gate_ignored`, `buffer_not_cleared`, `buffer_clear_size_wrong`,
`stat_id_is_the_state_test`, `build_arguments_swapped`, `buffer_bit_not_set`,
`buffer_word_not_written`, `charges_before_skipped`, `roll_hit_limit_zero`,
`apply_hit_arguments_swapped`, `state_test_id_zeroed`, `target_flag_branch_inverted`,
`record_read_arguments_swapped`, `finish_release_needs_no_record`,
`resolve_hit_second_argument_one`. Each is caught at the default count and at `--count 1`.

```sh
cd tools/emu && .venv/bin/python attack_melee_record.py --exe /path/to/game.exe --mutation-check
cd tools/emu && .venv/bin/python attack_melee_record.py --exe /path/to/game.exe --seed 7 --count 600
```