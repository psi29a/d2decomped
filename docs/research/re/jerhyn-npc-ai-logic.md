# FUN_0059f580 — `jerhyn_npc_ai_logic`

The Jerhyn NPC AI step of the town-NPC think. `XrefsTo 0x59f580` (2026-12-16)
lists one call site, `005e71d2` in `FUN_005e7130`, and town-npcs.md walks
that think: for class 0xc9 (Jerhyn, A2Q4/A2Q7) the wrapper
`FUN_0059f570` (`QUEST_ShouldBlockJerhyn`) gates it, and town-npcs.md names
this function `QUEST_JerhynNpcAILogic` with the two output pointers
`pbRunDefaultAi` / `pbDelayNextMove`. The think's own use matches: after the
call a nonzero second pointer reschedules at 0x14 (20) frames and a zero
first pointer returns at once.

## Shape (0x59f580..0x59f81b, 668 bytes)

ECX the game object (kept in EBX), EDX a second object saved at [EBP-4],
two stack pointers and a plain `ret 8`. The record lookup `FUN_00543640`
(kind 0xb) yields a record; its +9 byte is the intro test and its +0x18
word the data block (ESI) below.

| Step | What it reads / calls | Exit |
|------|------------------------|------|
| record | `FUN_00543640(game, 0xb)`; record +9 byte | null record or clear +9: (1, 0) |
| started | data +0xd byte | clear: (1, 0) |
| quests | `FUN_00544760(game, 0xc, 0xd)` then `(game, 0xe, 0xd)` (the quest-state query over `FUN_0065c310`) | either nonzero: (1, 0) |
| Tombs probe | `FUN_0059d7c0`: record kind 0xd present, +9 set, +0xc below 2 | nonzero: (1, 0) |
| relocated | data +0x14 byte | set: (1, 0) |
| latch | `FUN_0059d7e0` (that record at +0xc == 1) nonzero sets data +0x12 | +0x12 not 1 after: (1, 0) |
| scan gate | data +0x13 clear or +0xf set | the scan block below |
| walk gate | data +0x11 == 1 | clear: keeps (0, 1) |
| distance | `FUN_005dc5c0(obj2, data+0x20, data+0x24)` | over 2 unsigned: the walk block |
| unit | `FUN_00552f60(game, 2, data+0x38)` | null: (0, 1) |
| spot | `unit_pos` (0x620870) fills the frame pair, +4 on its first word; `unit_room` (0x620bb0); `FUN_0064e7b0(room, pair, shape, 0x3c01, 0)` for shapes 1, 2, 3 | first nonzero probe: the relocate block; none: (0, 1) |

The (v, w) answers write the first and second output pointer.

## The scan block (data +0x13 clear or +0xf set)

+0x1a is cleared, +0x1c (a dword) zeroed, and `FUN_005537d0` walks the
unit chains of the record's +4 object with the callback `FUN_0059b820`
pushed as its last argument (0x59b820, RET 8: the chain data, 0, 0, the
callback). The callback derives a quest id from its first argument (a
table word picked by the byte at +0x6d), takes two `FUN_0065c310` quest
state answers for it and returns 0 when either is 1; otherwise it
re-looks-up record kind 0xb through that argument, measures the unit's
distance to the found record's data +0x20/+0x24 pair through
`FUN_005dc5c0`, and returns 0 over 0x1e (30). A unit within 30 sets that
data's +0x1a byte and stores the unit id (or -1 with no unit) at +0x1c,
answering 1. A clear +0x1a after the scan answers (0, 1). A set one calls
`FUN_005ded90` (game, the second object, the +0x20/+0x24 pair), sets
+0x13, clears +0x12 and answers (0, 0).

## The walk and relocate blocks

Distance over 2: +0x19 set, +0x18 clear, `FUN_005ded90` with the same
pair, and only the second output written 0 -- (0, 0) with the first
already 0. Within 2 and a unit found: the free-spot probes above, then
`FUN_00554ea0` (game, second object, room, x+4, y, 0, 0; RET 0x14). Its
answer zero keeps (0, 1); nonzero sets +0xf and +0x14 and keeps (0, 1).
The next call then leaves at the relocated gate (+0x14 set).

## The oracle

`tools/emu/jerhyn_npc_ai_logic.py` hooks the twelve callees (the record
lookup, the quest query per kind, the two Tombs probes, the distance, the
unit lookup, `unit_pos`, `unit_room`, the free-spot probes per shape, the
relocate, the move and the chain scan) with answers from the case; the
scan handler stands in for the callback and writes +0x1a/+0x1c. The rig
seeds a pattern-filled data block, the record (+4 the data, +9 the intro
byte, +0x18 the state pointer) and the 0x40-byte state, calls the entry
and reads back the two outputs, the state image and the ordered log.
22 fixed cases plus random ones; the 24 mutants (gates, the latch, the
scan block, the walk bound, the +4 on the coordinate, the probe shapes,
the flag stores) are caught at the default count and at `--count 1`.

Run: `cd tools/emu && .venv/bin/python jerhyn_npc_ai_logic.py --exe /path/to/game.exe --mutation-check`

| d2d | |
|-----|---|
| counterpart | no counterpart (not compared) |