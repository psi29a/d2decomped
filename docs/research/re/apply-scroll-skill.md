# Taking a scroll skill off a unit (FUN_00576e40) — game.exe 1.14d

A row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00576e40`, 132 bytes, cited to UNIT/SUNITNPC.CPP
and one ported caller. collision.md "Server NPC inventory, hire list and
scrolls" (batch 20) summarises it in four lines; this page carries the measured
body and its oracle. The name `apply_scroll_skill` is added here at names.tsv
between `FUN_00576c30` and `FUN_00579430`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00576e40` | `apply_scroll_skill` | Fastcall ECX the unit, EDX the skill, one stack word (how many are used), `RET 4`. Looks up the unit's node for that skill, subtracts the quantity from its count, clears what is left when that reaches zero or below and reselects the default attack when the right-hand skill was that node, stores the value, then sends S->C 0x22 to the client. Verified by `tools/emu/apply_scroll_skill.py --mutation-check` | not ported |

## The body

Measured with `Disasm.java 00576e40..00576ec1` on game.exe 1.14d, 2026-12-22;
the callees' word counts come from their own `RET`s in the same run.

| Range | Instructions | Meaning |
|---|---|---|
| `0x00576e40..0x00576e4c` | `PUSH EBP`; `[EBP-4] = EDX`; `EDI = ECX`; `JL 0x576ebd` on the flag the skill test set | a negative skill leaves at once with nothing done; the unit's stack slot is overwritten by the skill and only EDI keeps the pointer |
| `0x00576e4f..0x00576e58` | `CALL FUN_006439f0`; `EBX = EAX`; `JZ 0x576ebc` | `FUN_006439f0(unit, skill)` (fastcall, plain `RET`) names the unit's node for that skill; a null node leaves through the short epilogue with EAX still holding it |
| `0x00576e5a..0x00576e68` | `CALL FUN_006450f0` (the node pushed); `ESI = EAX - [EBP+8]`; `JG 0x576e83` | the node's `+0x30` count less the quantity used; while that stays signed above zero it is the value stored |
| `0x00576e6a..0x00576e81` | `CALL FUN_006201d0` (the unit pushed); `CMP EAX,EBX`; on a match `PUSH -1`, `PUSH 0x0`, EDX zeroed, ECX the unit, `CALL FUN_005701b0`; then `ESI = 0` | a remainder at or below zero clears the stored value, and only when the right-hand skill is that node does it reselect the default attack (two words behind the callee) |
| `0x00576e83..0x00576e85` | `CALL FUN_00645120` with the node and that value pushed | the value goes into the node either way |
| `0x00576e8a..0x00576e9b` | `TEST EDI,EDI`; a null unit ORs EAX with -1 and sets EBX to `EDI+6`, any other reads `[EDI+0xc]` and `[EDI]` | the packet's owner word and type: no unit sends owner -1 with type 6 |
| `0x00576e9b..0x00576eab` | three words pushed (the stored value, the skill from `[EBP-4]`, the owner), then 0x40b; EDX = `0x6e15f0`, ECX the unit, `CALL FUN_005531c0` | the client for this file's data under line 0x40b. `.\UNIT\SUNITNPC.CPP` sits at that string (`DumpBytes.java 006e15f0`) and only the line word goes away: `RET 0x4` |
| `0x00576ebb..0x00576ec1` | `MOV DL,BL`; `ECX = EAX`; `CALL FUN_0053c520` | the three standing words are the packet's, with the type over EDX's low byte; `FUN_0053c520` reads owner as a dword at `[EBP+8]`, the skill as a word at `[EBP+0xc]` and the count as a byte at `[EBP+0x10]`, then sends S->C 0x22 |

EBX, ESI, EDI and EBP come back what they were given: the three exits at
`0x576ebd`, `0x576ebc` and `0x576ebb` each pop exactly what they pushed and then
restore ESP from EBP. EAX is whatever the last callee answered, so a null node
answers zero there, and ECX and EDX leave holding what the packet was handed — or
the entry unit and skill where no packet goes out. The type byte lands over the string pointer's own low half, so the
packet sees `0x6e15` with the type below it.

## The caller

`XrefsTo 0x576e40` gives one site: `FUN_00579510` at `0x0057993f`, the scmd
handler collision.md's batch-20 section names ApplyScrollSkill.

## Verification

```sh
cd tools/emu
.venv/bin/python apply_scroll_skill.py --exe /path/to/game.exe --mutation-check
```

The oracle plants the unit's owner and type words with a decoy beside them, and a
planted answer for each of the seven callees, hooked at the word counts their own
`RET`s take and recording what they are handed. The seven fixed cases
cover a count that covers the quantity, one level, one short without a match,
one short whose right-hand skill is the node itself, a null node, a negative
skill and a null unit. The observables are each call's recorded fields in order
and the eight registers afterwards. Twelve bends move one decision each. Trace
2026-12-22.