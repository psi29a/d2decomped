# FUN_004c1350 — `equipment_check`

The equipment check the two "check equipment" packet handlers run on a player
(net-packets.md ids 0x47/0x48 tail here through `FUN_004c1bc0`/`FUN_004c1bf0`).
One register argument, EBX = unit; no stack arguments. Entry guard: return at once
on a null unit, otherwise require bit 9 of `[unit+0xc4]` (a zero unit type passes
unconditionally). A null inventory (`[unit+0x60]`) exits before any pass runs.

## Shape

One node walk over the inventory-record chain when a record exists, then three
walks over the eleven body slots, then a tail:

1. **node walk** — `FUN_0063b2c0` gives the first cursor; `FUN_0063dfd0` validates
   it (marker word 4 at +0, else zero); `FUN_0063e020` must answer byte 1 from
   data+0x69. Gear-active (`FUN_0062ff70`) and an eligibility word (`FUN_00625820`,
   keep when zero) gate the can-wear fastcall `FUN_004c10e0` (ECX unit, EDX item).
   A nonzero answer runs the red path: `FUN_006280d0(item, 0x4000, 0)` then the update
   black box `FUN_004c0d20` (EDI = unit, one pushed dword). `FUN_0063dfa0` advances.
2. **pass A** — flag tests (`FUN_006280a0`) on 0x100/0x203 and 0x4000/0x208; a set
   flag needs the 0x625820 word nonzero to continue. A nonzero can-wear answer skips
   the slot; zero sets flag 0x4000 mode 1, stores `FUN_00623d60`'s AL byte into
   `FUN_004c1290` (ESI owner, EDI item) and marks `[EBP-0xc]`.
3. **pass B** — flag tests 0x100/0x226 (skip when set) and 0x4000/0x22a (set
   continues; clear needs the word zero). Can-wear nonzero continues: clears flag
   0x4000 mode 0, stores `FUN_00623d60`'s AL byte for the wield bookkeeping, skips items whose
   `FUN_00627d40` byte is 0xb/0xc, runs the wield pair (`FUN_0063d2b0`, fastcall
   `FUN_0046f280`), then either the update path (word `[item+0x10] == 1` and a zero
   word: `FUN_004c0d20` with pushed 1) and then `FUN_0063d1d0`. A completing slot raises
   the retry flag; while it stays up and the counter (starts at 0x64) is nonzero the
   pass runs again. The loop tail stores `[EBP-0xc] = 1` for any slot reaching the
   body, skipped ones included.
4. **pass C** — only items whose quality word (`FUN_00627e70`) equals 5 continue,
   with both 0x100/0x247 and 0x4000/0x248 clear; a test answer equal to the unit's
   type word runs `FUN_0063bef0` on the inventory first. Then the stat-list detach
   (`FUN_006277f0`) and the update black box run per slot.
5. **tail** — `FUN_004c1200` reads back the stats record built by `FUN_004c1160`;
   when `[EBP-0xc]` is set and the unit type word is zero, own-player look refresh
   runs `FUN_0046f950` then `FUN_00470610` (EDX 0); another type word gets
   `FUN_004aff60` (ECX 7, EDX unit, one stack word).

## Helpers referenced

| Address | Role here |
|---------|-----------|
| `0x46F280` | fastcall layer flags: ECX unit, EDX the stored byte |
| `0x46F950` | own-player look refresh, first step of the tail |
| `0x470610` | mode load: ECX unit, EDX 0 |
| `0x4AFF60` | message for a non-player unit type (ECX 7, EDX unit) |
| `0x4C0D20` | update black box: EDI unit, one pushed dword |
| `0x4C10E0` | can-wear fastcall: ECX unit, EDX item |
| `0x4C1160` | stat-list fill: EAX unit, ESI out record |
| `0x4C1200` | skill sync read-back: ESI unit, EDI record |
| `0x4C1290` | detach layer word: ESI owner, EDI item |
| `0x623D60` | layer byte from the item (returns AL) |
| `0x625820` | eligibility word for an item |
| `0x6277F0` | stat-list detach: owner, item |
| `0x627D40` | data byte at +0x44 of the item |
| `0x627E70` | quality word of the item |
| `0x6280A0` | flag test: item, flag, line, file |
| `0x6280D0` | flag set: item, flag, mode |
| `0x63B2C0` | first chain cursor of a record |
| `0x63BEF0` | inventory-record refresh on a type match |
| `0x63D1D0` | wield enters bookkeeping pair member |
| `0x63D2B0` | leaves-wield bookkeeping pair member |
| `0x63DFA0` | chain cursor successor |
| `0x63DFD0` | node validation (marker word at +0) |
| `0x63E020` | payload byte from the node's data block |

## The oracle

`tools/emu/equipment_check.py` runs FUN_004c1350 against game.exe 1.14d with each
helper hooked at its documented nstack and logged into one call stream; the model
transcribes the disassembly branch by branch, including pass B's retry loop (~100
passes for a completing slot) and the byte-1 payload gate. Observables per case:
the flag-test lines, can-wear answers, layer bytes, the retry counter's effect on
pass repetition and the tail choice.

Eight mutants (`pass_b_no_retry`, `chain_eligible_polarity`, `slot_range_short`,
`quality_gate_off`, `pass_a_canwear_polarity`, `flag_line_off`,
`tail_type_check_inverted`, `chain_payload_swapped`) are planted in the model only.
Fixed case 0 carries a three-node chain, two gated slots and slot 10; together with
case 2 each mutant fires from at least one fixed case, so the mutation check passes
even when random padding adds nothing (`--count` pads up to a minimum count).
Trace date: 2026-12-13. Runs at default count and at `--count 1`, both green; seeds
7, 42 and 1337 pass too.

The update black box (`FUN_004c0d20`) is hooked inert here: its own behaviour is
another item, as are the packet handlers that tail into FUN_004c1350.

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_0045d3b0`, `FUN_0045e2a0`, `FUN_0045e2d0` | S->C 0x47 / 0x48 and the level-up event: run the requirement pass 0x4c1350 on that player | tests each worn item's requirements itself after a move or a level (game::settle_requirements) and as it draws |
