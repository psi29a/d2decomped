# Monster-target gate — FUN_004814a0

`game.exe` 1.14d, 227 bytes at `0x4814a0`, `RET 0xc`. Oracle:
`tools/emu/monster_target_gate.py`. `collision.md:620` reads this as the type 1 (monster)
arm of the three target-type gates `FUN_00481600` calls; `object-target-gate.md` covers
the type 2 arm. What follows is the same function taken instruction by instruction, and
what it adds to that paragraph is the order of the calls, the registers each one is given,
the jump table's contents and the four ways out. Measured 2026-12-23.

## Reading

EAX carries the resolved target and is kept in EDI; ESI keeps the acting player from the
caller `FUN_00481600` (0x4816e9 reaches it with ESI still the queue's unit, the pushes
being the action, 1 and the id). The stack carries the queue's action (`[ebp+8]`), target
type (`[ebp+0xc]`) and id (`[ebp+0x10]`).

1. `FUN_00464820` runs with ECX = the target (plain `RET`; its own body reads `[ecx+0xc4]`,
   `[ecx]` and `[ecx+0x10]`). A **zero** answer goes to step 5, a nonzero one to step 2.
2. The action is ranged: `add eax,-5 / cmp eax,0xd / ja abandon`, so actions 5..0x12 only.
3. `movzx eax, byte ptr [eax + 0x48158c]` indexes a table whose bytes were read out of the
   file: seven `00` then seven `01` (0x48158c..0x481592), and `jmp dword ptr [eax*4 +
   0x481584]` over two entries, `004814cb` and `004814d3`. So actions 5..0xb call
   `d2d_left_skill(ESI)` (`FUN_00620190`) and 0xc..0x12 `d2d_right_skill(ESI)`
   (`FUN_006201d0`), both `RET 4`, each with the acting player pushed.
4. A null skill record is abandoned. Otherwise `FUN_00643ce0` runs on it (three words:
   the record, `0x6d8e84` = `.\UNIT\UnitMode.cpp`, line `0x44f`; `RET 0xc`) and answers
   the sign-extended word at `[record]` — its node id. A negative answer is abandoned
   (`jl`), then the row count at `[PTR_DAT_00744304 + 0xba0]` bounds it, the row is
   `+0xb98 + id * 0x23c`, a null row is abandoned, and the byte at row `+7` is tested
   against `DAT_006ce268`. `mov cl, byte ptr [0x6ce268]` writes ECX's low byte only.
5. The bit gate: a null target (EDI) is abandoned, otherwise EDX becomes
   `(target + 0xc4) >> 1 & 1` — the selectable bit `FUN_004815a0` reads the same way — and
   a clear one is abandoned.
6. Both live paths meet at 0x48154b: EAX = the action, EBX = ESI the acting player, then
   `FUN_00480c80` (plain `RET`; the caller's EBX is saved on the stack and restored at
   both exits after this point). A zero answer answers 1 for a retry; otherwise
   `FUN_004812e0` runs with EAX the player, EBX = `[ebp+0x10]` the id and the action then
   the target type pushed (`RET 8`), and the gate answers 0.

Each of those abandons runs `xor ecx,ecx / call FUN_00467a70` (plain `RET`), then answers 0.

Two registers matter because nothing writes them in between. ECX arrives as the target at
0x4814a7 and reaches `FUN_00480c80` unchanged on the bit-gate path; on the Skills.txt path
it holds `PTR_DAT_00744304`, with only its low byte replaced by `DAT_006ce268`. EDX is the
incoming value on that path and the selectable bit on the other, so a callee downstream of
this gate sees either. `object-target-gate.md:17` names the two registers `FUN_00480c80`
is given the other way round; at 0x4815c9 and 0x4815cc the sibling sets EBX from
`[ebp+8]` (the unit) and EAX from ESI (the action), which is what `FUN_00480c80`'s own
body wants.

Not traced: what `DAT_006ce268` holds and who writes it, the name of the row `+7` bit, and
`FUN_00464820`'s reason for either answer.

## What the oracle checks

Each case lays out a target block with the flags word at `+0xc4` (and a decoy word at
`+0xc0`), a fake Skills.txt table whose rows carry a byte each, and the mask global; then
calls the gate with the target in EAX, the player in ESI, three stack words and a decoy EDI
and EBX. `FUN_00464820`, both skill getters, `FUN_00643ce0`, `FUN_00467a70`,
`FUN_00480c80` and `FUN_004812e0` are hooked as recorders, so a case compares the recorded
calls with the registers each one is given, EAX, ESP after `RET 0xc`, the return into the
magic address, and ESI, EDI, EBX and EBP kept.

Fixed cases cover both answers of the question, each arm of the switch and its two bounds,
a null target, a clear selectable bit and a flags word with only bit 0 set, a null skill
record, a negative node id, an id past the row count and the last slot, a null row pointer,
a clear mask bit, an empty row byte, and both sides of the position test. Eighteen planted
defects — the question's test dropped, the selectable bit not read or read at position 0,
the action range narrowed at either end, the two arms exchanged, the null record let
through, the node id compared unsigned, the row count bound made inclusive, the stride a
word off, the null row let through, the row byte read one below, the mask test inverted,
the mask ignored, ECX's low byte left alone, EBX left as the caller's, the position test
dropped and the engage's two words exchanged — are each caught.