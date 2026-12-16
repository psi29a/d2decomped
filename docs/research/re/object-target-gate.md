# Object-target gate — FUN_004815a0

`game.exe` 1.14d, 94 bytes at `0x4815a0`, `RET 0xc`. Oracle:
`tools/emu/object_target_gate.py`. `collision.md:602` reads this as the type 2 (object)
arm of the three target-type gates `FUN_00481600` calls; this note records the calls
the oracle pins down.

## Reading

The resolved target arrives in EAX and the acting player stays in ESI; the stack
carries the queue's action, target type and id (`[ebp+8]`, `[ebp+0xc]`, `[ebp+0x10]`).
The body saves ECX and the caller's EDI, then sets EDI to the target.

- A null target, or one whose `+0xc4` bit 1 is clear, calls `FUN_00467a70` with ECX = 0
  (abandon) and answers 0.
- Otherwise `FUN_00480c80` runs with EAX = the player, EBX = the action and EDI = the
  target. A zero answer answers 1, so the caller retries; a nonzero one calls
  `FUN_004812e0` with EAX = the action, EBX = the id, the player pushed first and the
  target type pushed below it, and answers 0.

The caller's EDI comes back on the way out, along with EBX and EBP; ESI keeps the
player. `RET 0xc` takes the three stack words.

## What the oracle checks

Each case builds a target block with a flags word at `+0xc4` (and a decoy word at
`+0xc0`), then calls the real gate with the target in EAX, the player in ESI and the
three stack words. `FUN_00467a70`, `FUN_00480c80` and `FUN_004812e0` are hooked as
recorders, so the case compares the recorded call list, the answer, ESP (entry + 4 +
12), the return into the magic address, and ESI, EDI, EBX and EBP.

Fixed cases cover a null target, an unselectable target, a flags word with bit 0 set
and bit 1 clear, a decoy below the flags word, a high flags word, both sides of the
position test, and a null player, action, type or id. Sixteen planted defects — the
null target and the selectable bit ignored, the bit read at position 0 or at the wrong
offset, the abandon call dropped or answering 1 or taking the target, the position
test dropped or its answer inverted, the retry answering 0, the engage call dropped,
each of its four words forwarded as zero, and the answer being the target — are each
caught.

| address | name | notes |
| --- | --- | --- |
| `004815a0` | `object_target_gate` | type 2 target: selectable bit, then `FUN_00480c80`, then `FUN_004812e0` or a retry |
