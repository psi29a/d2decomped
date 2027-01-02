# quest_object_event_dispatch — FUN_005449e0

The object-event dispatcher the act-1 quest notes cite ("Object event N for
class C → FUN_005449e0", quests-act1.md). It has no direct caller in the image;
the quest code reaches it through its event tables. 20 internal calls to 20
distinct helpers (game-calls.tsv), no CRT or IAT reference on its path — a
clean oracle target.

## Shape

`quest_object_event_dispatch(ECX context, EDX event)`, plain RET with the
epilogue's `MOV ESP,EBP`; no stack argument and no meaningful return value.
The code word is `[event+4]`, or -1 when the event pointer is null. The head
call passes the event to unit_roomtype (0x620bb0, one stack argument) and keeps
the answer in EBX. For a null event, unit_roomtype asserts (line 0x896) and
exits through 0x681e09 without returning, so the null-event case does not reach
the default exit; the oracle passes non-null events and stubs that helper.

The context's object list sits behind a header: `[context+0x10f4]` points at a
header whose first field holds the first entry (the same `+0x10f4` word
quest_data_value, FUN_00544470, names as the game's quest data). Entries carry
their type word at +0 and the next pointer at +0xf4; a walk stops at the first
type match or at the end of the list without calling anything.

## Dispatch by code

| Code | Behaviour |
|---|---|
| 0x1a | calls FUN_00593290 (Cain rescued, see quests-act1.md) with ECX=context, EDX=event |
| 0x7a | walks for type 0xb; match → FUN_0059b710 on the entry, EDX=event |
| 0x83 | needs unit_roomtype's answer nonzero; then if `[event+0x10]==1` calls FUN_00624690(event, 2); then level id via room_level_id: 0x4c → FUN_005b23c0(0x12d, 1, -1, 0), 0x6c → FUN_005b5750 |
| 0xbd | level id then act index (level_act_index): act 0 → walk type 4 → FUN_005942c0; else level id 0x6d or ≥ 0x71 → walk type 0x21 → FUN_0058a730, otherwise walk type 0x20 → FUN_00588ca0 |
| 0x10c | walks for type 4; match → FUN_00594630 |
| 0x155 | walks for type 0x14; match → FUN_005bcac0 |
| 0x16f | walks for type 0x10; match → FUN_005b85e0 |
| 0x173 | walks for type 5; match → FUN_005956c0, its object-event-7 retry (section below) |
| 0x178 | walks for type 0x18; match → FUN_005b6710 |
| 0x1cb / 0x1cc / 0x1cd | direct calls to FUN_0058b940 / FUN_0058a500 / FUN_00589540 with ECX=context, EDX=event |
| 0x1da, 0x1db, 0x1dc | walk for type 0x23; match → FUN_0058c0e0 |

Codes above 0x16f go through a jump table: `code-0x173` indexes a byte map at
0x544dbc (values 0..6), which indexes dwords at 0x544da0; unmapped indices land
on the default exit. The walk arms pass ECX = matched entry, EDX = event to the
helpers they call; the direct arms pass ECX = context.

## The 0xbd / type 0x21 arm's helper, `FUN_0058a730` (`Quests/a5q3.cpp`)

Fastcall: `ECX` quest record, `EDX` object unit (`RET 0`, 153 bytes). Reads
`mode = obj ? [obj + 0x10] : 0`:

- Mode 1: `FUN_00624690(obj, 2)`.
- Mode 2: loads `qdata = [quest_rec + 0x18]` and level id via
  `FUN_00620bb0(obj)` -> `FUN_0061a1b0(room)`. In Harrogath (`0x6d`),
  increments `dword [qdata + 0xdc]`, sets `byte [qdata + 0xae] = 1` once
  signed `[qdata + 0xdc] > 5`, and calls `FUN_00624690(obj, 3)` when
  `[qdata + 0xae] != 0`. In any other level, calls `FUN_00624690(obj, 3)`
  when `byte [qdata + 0xad] != 0` without touching `+0xdc`.
- Mode 3: `FUN_00624690(obj, 4)`.
- Any other mode (0, `>= 4`, or null object): no mode change.

Always re-queues event 7 at `[game + 0xa8] + 0x19` (25 frames) via
`FUN_005417d0([quest_rec + 4], obj, 7, frame + 25, 0, 0)` (`RET 0x10`).
Verified by `cd tools/emu && uv run python a5q3_portal_event.py --exe /path/to/game.exe --mutation-check`
(11 cases, all 8 bytecode mutations caught).

## The 0x173 arm's helper, FUN_005956c0

Fastcall: ECX the record whose entry matched, EDX the word this event carries. It
pushes that pair onto `FUN_005954f0(record, [record+0x18])` — two words, popped by
the callee (`MOV ESP,EBP / POP EBP / RET 0x8` at 0x5956b6). Then it re-reads
`[record+0x18]`, the quest data block `d` of quests-act1.md's tower treasure, and
takes the retry only when `d+0x118` is nonzero **and** `d+0x119` is clear:

```
if (d[0x118] && !d[0x119]) {
    FUN_005417d0([record+0x4], carried, 7, [game+0xa8] + 10, 0, 0);   // RET 0x10
}
```

`[record+0x4]` is the game block. Event 7 with the frame word plus ten and two
zeros is what `FUN_00595a50` sends from the tower chest path, so both ends of the
claim run the same retry. What the function hands back is that callee's answer
when it ran and the quest data block's pointer when it did not; no other store,
and ESI/EDI are the only registers it disturbs beyond its callees'.

`tools/emu/object_event_retry.py` pins this down: `cd tools/emu &&
.venv/bin/python object_event_retry.py --exe /path/to/game.exe --mutation-check`
hooks both callees, plants four fixed cases (the retry running, each flag byte
stopping it, and that retry answering nothing over a frame word of -10) and reads
three record/data/game blocks, the stack window either side of the entry ESP,
seven registers and the callee logs.

## Fidelity notes

The 0x83 arm's null test on the event pointer (`CMP [ebp-4],EDI` with EDI zeroed
by the preceding SUB chain) is unreachable in practice — code -1 does not match —
but the transcription keeps it. The three table calls share one epilogue style
with the direct arms; register state at each hook point (including the 0x83 arm
loading ECX with the event before its helpers) is recorded by the oracle rather
than assumed from callee bodies.

## Oracle

`tools/emu/object_event_dispatch.py` runs the function with its 19 callees
hooked, answering unit_roomtype / room_level_id / level_act_index from the case.
It compares the event list — targets, order, ECX/EDX and stack arguments —
against a transcription of the dispatch above, with the object list planted
behind its header. Ten planted deviations are caught by --mutation-check.
