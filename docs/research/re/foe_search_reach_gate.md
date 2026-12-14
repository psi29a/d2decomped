# FUN_005dde50 — `foe_search_reach_gate`

Fastcall (ECX the game, EDX the monster) with four stack words, `RET 0x10`. Measured
2026-12-14 over `0x5dde50..0x5dde77`: it runs the monster target search
`FUN_005dd7f0` and keeps its answer only when the distance the search wrote into the
second out word is within a reach the caller passes as the fourth stack word.
pet-ai.md:74 reads this as the second foe pass of the necromancer pet think, "only if
within 0x18"; monster-ai.md:95 gives the search's own signature.

## The disassembly

| Address | Instruction | Role |
|---------|-------------|------|
| 0x5dde50..0x5dde5f | `PUSH EBP` / `MOV EBP,ESP` / `MOV EAX,[EBP + 0x10]` / `PUSH ESI` / `MOV ESI,[EBP + 0xc]` / `PUSH EAX` / `PUSH ESI` / `PUSH EAX` | the three stack words go to the search in order: the AI control, the out-distance word, the out-in-melee word; ECX and EDX carry on untouched |
| 0x5dde60..0x5dde67 | `CALL 0x005dd7f0` / `TEST EAX,EAX` / `JZ 0x005dde70` | the target search; a zero answer takes the zero path |
| 0x5dde69..0x5dde6e | `MOV ECX,[ESI]` / `CMP ECX,[EBP + 0x14]` / `JLE 0x005dde72` | the signed distance the search wrote against the reach, the fourth stack word |
| 0x5dde70..0x5dde74 | `XOR EAX,EAX` / `POP ESI` / `POP EBP` / `RET 0x10` | a distance over the reach turns the answer into 0; the in-range path returns the search's answer |

The out words are only read: the wrapper writes nothing of its own.

## The callers

| Caller | Reach passed | Call site |
|---|---|---|
| `pet_follow_owner` (`FUN_005e4830`, names.tsv) | `0x18` | `0x5e495d` |
| `FUN_005ecee0` | a MonStats word, `MOVSX [EDX + ECX*2 + 0x68]` | `0x5ed00d` |
| `FUN_005ed2a0` | the same MonStats word | `0x5ed3cd` |
| `FUN_005ed730` | `0x1c` | `0x5ed89d` |
| `FUN_005ed9e0` | `0x18` | `0x5eda28` |

Each site sets ECX and EDX from its own game and unit registers just before the call,
which is what lets the search see them.

## The oracle

`tools/emu/foe_search_reach_gate.py` replaces `FUN_005dd7f0` with a hook that records
the three stack words and the two registers, writes a planted distance and in-melee
value into the out words and returns a planted answer. The checks cover the answer,
the slot order, the registers and the out words. The mutants `distance_ignored`,
`limit_exclusive`, `distance_unsigned`, `melee_word_read`, `result_dropped`,
`control_slot_swapped` and `registers_dropped` are caught at the default count and at
`--count 1`.

```sh
cd tools/emu
.venv/bin/python foe_search_reach_gate.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005dde50` | `foe_search_reach_gate` | Fastcall (ECX game, EDX monster) `ret 0x10` with four stack words (AI control, out distance, out in-melee, reach): the target search `FUN_005dd7f0` runs with the first three words and the registers pass on, and its answer is returned when the signed distance it wrote is at or under the reach, else 0. Five call sites, the pet thinks among them, with reaches 0x18, 0x1c and a MonStats word. No counterpart found in the tree |