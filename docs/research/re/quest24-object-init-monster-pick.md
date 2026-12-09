# FUN_0058e830 — `quest24_object_init_monster_pick`

Objects.txt InitFn slot 79: while quest 0x24 (Eve of Destruction) is open, it
draws MonStats class ids until one carries a SwitchAI bit, stores the pick in the
quest's data and re-fires the prisoner-packet event.

## Reach

The only reference is the pointer table at `0x731bc0` (Objects.txt `InitFn`, byte
`+0x1b1`), slot 79 — the last slot that passes add_object's `< 0x50` gate at
`0x54f6a0`; `FUN_0054f5d0` calls it at `0x54f6f9` with ECX a stack block holding
the object, its record, the game and the room (function-ids.md's row for
`0x731bc0`, objects.md "The seed"). Which Objects.txt rows file id 79 is data, not
code, so no caller can be named from the exe.

## The disassembly (0x58e830..0x58e910)

| Address | Instruction | What it does |
| --- | --- | --- |
| `0058e830`..`0058e836` | prologue (`push ebp`, frame, three pushes) | standard entry |
| `0058e837` | `mov [ebp-8],ecx` | saves the init block pointer |
| `0058e83a` | `mov ecx,[ecx]` | `ctx = *block`, the context's first word |
| `0058e842` | `call FUN_00543640` with `edx=0x24` | the quest record for kind 0x24 (Eve of Destruction, quests.md); a null record would fault on the next load and no traced caller passes one |
| `0058e849` | `mov esi,[ebx+0x18]` | `data = rec + 0x18`, its data block |
| `0058e84c` | `cmp byte [esi+0xa0],0 / jnz end` | the flag already set: stop, no writes and no event |
| loop `0058e870`..`0058e8d2` | at most 10 draws (`edi < 0xa`) | see below |
| `0058e8de`/`0058e8ec` | fallback | flag still clear: set it to 1 and force `data + 0xa4` back to 0 |
| `0058e8fd`..`0058e906` | `FUN_005537d0(ctx, 0, 0, FUN_0058e180)` | fires the event on either path; `FUN_0058e180` is the `quest_prisoner_packet` handler (names.tsv `0x58e120`, ported as `d2d_quest_prisoner_packet`) |

Each draw:

1. `FUN_005438b0(rec + 4)` — the record's context back-pointer, then its
   `+0x10f4` quest system plus `0x18`: the seed block (the same LCG rule as
   [state-step-chance-round.md](state-step-chance-round.md) and FUN_005869f0).
2. `FUN_004bc500(seed, 1, count)` — a class id in `[1, count)`; each draw's value
   goes straight into `data + 0xa4`.
3. The row test: `[[0x744304] + 0xa78] + v * 0x1a8` is the MonStats row (stride and
   count as in collision.md), its byte `+ 0xe` — the SwitchAI column (monster-ai.md)
   — masked by `[0x6ce280]`, the `0x40` bit (freeze_rules.py reads the same slot).
   A row carrying that bit sets `data + 0xa0` and ends the draws.

The bounds tests around step 3 (`-1 < v < count`, entry non-null) are defensive;
the rng already returns values inside `[1, count)`.

## What belongs to it

- The event tail is traced: `FUN_0058e180` calls the ported
  `d2d_quest_prisoner_packet`, which sends packet 0x50 with quest 0x24 and the
  data `+0xa4` word (names.tsv `0x58e120`; tools/emu/quest_prisoner_packet.py).
  This function is where that word gets chosen.
- The row flag it tests lives in MonStats data, which Levels.txt rows feed at load;
  no doc row names which class carries the bit, so the doc states the test as read.

## The oracle

`tools/emu/quest24_object_init_monster_pick.py` builds one fake world per case —
context, quest system, the kind-0x24 record chain, data block, seed block at
`qs + 0x18`, MonStats rows and the game pointer at `0x744304` — and calls the real
function with the init block in ECX. Only `FUN_005537d0` is hooked; lookup, the
seed getter and the rng run game.exe's own code. The model compares the flag byte,
the stored word, the final LCG state (so a step count off by one shows up) and the
event's context and handler arguments. Mutants:

| Mutant | Claimed bug | Caught by |
| --- | --- | --- |
| `mask_bit_one` | the row byte is tested against bit 0x1 | cases whose hits carry 0x40 only |
| `mask_row_plus_d` | the byte read is `+ 0xd`, not `+ 0xe` | same cases |
| `keeps_drawing_after_match` | the ten draws run through a hit | any matched case: state and word diverge |
| `fallback_keeps_last_draw` | the unmatched path leaves the last draw in `+0xa4` | unmatched cases, where a drawn value is at least 1 |
| `event_only_on_match` | no event when nothing matched | unmatched cases, where the event still fires |

Each mutant is caught at the default count and at `--count 1`.