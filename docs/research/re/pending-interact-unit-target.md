# FUN_00481400 — `pending_interact_unit_target`

The type-0 branch of the client-side pending-interact frame code (it sends C→S walk and
interaction commands), which collision.md:575-632 already describes from the decompile as
"player target, type 0". Its single call site (XrefsTo, run 2026-12-18) is FUN_00481600 at
0x4816f5 — the per-frame runner collision.md:430-437 documents as clearing the queue and
dispatching on the queued target type, reached from FUN_0044efa0 while a packet set flag lives.
The stack carries (action, type word, id); the resolved target arrives in EAX, the first helper
returns its answer in EAX, and the function copies the target to EDI before that call, using EDI
for the later range gate (so the target register survives the helper's EAX answer); the acting
player remains in ESI from the caller. UnitMode.cpp:161 is the port-side citation this trace pins down.

## Disassembly (`0x481400..0x48149e`, from /tmp/t545_main.txt)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 00481400..07 | `PUSH EBP/ECX/EDI` / `MOV EBP,ESP` / `MOV EDI,EAX` / `MOV ECX,EDI` / `CALL 0x464820` | the frame saves ECX and EDI; the target pointer moves to both EDI and ECX and goes to FUN_00464820 (its port note names it d2d_search_enemy_near_dead: bit 0x10000 of +0xc4, else the first word against +0x10) |
| 0048140e..1b | `TEST` / `JZ 00481456` / `TEST ESI,ESI` / `JNZ` / `OR ECX,-1` | a zero first answer takes the selectable/gate branch; a nonzero one builds a gate word in ECX: [player+0xc] when ESI is set, -1 otherwise (collision.md flags this ESI/-1 read as its untraced detail) |
| 0048141e..2a | `MOV EDI,[EBP+0x10]` / `MOV EDX,EDI` / `CALL 0x47a4f0` / `TEST` / `JZ 00481446` | the id moves over EDI and pairs with the gate word in FUN_0047a4f0; a zero answer abandons |
| 0048142c..43 | `MOV EAX,[EBP+0xc]` / `MOV ECX,[EBP+8]` / `PUSH 0/EDI/EAX` / `MOV EDX,ESI` / `CALL 0x481030` / `XOR EAX,EAX` / teardown / `RET 0xc` | the set answer sends directly: FUN_00481030 with ECX the action, EDX the player and type/id/0 on the stack; the function answers 0 |
| 00481446..53 | `XOR ECX,ECX` / `CALL 0x467a70` / teardown / `RET 0xc` | the abandon call (collision.md:604's FUN_00467a70) with ECX zeroed; answers 0 |
| 00481456..65 | `TEST EDI,EDI` / `JZ 00481446` / `MOV ECX,[EDI+0xc4]` / `SHR ECX,1` / `AND ECX,1` / `JZ 00481446` | the zero branch: a null target abandons; otherwise bit 1 of +0xc4 — the selectable bit collision.md:604 reads off this register — must be set |
| 00481467..74 | `MOV EAX,[EBP+8]` / `PUSH EBX` / `MOV EBX,ESI` / `CALL 0x480c80` / `TEST` / `JZ 00481492` | the range-and-line gate with the action in EAX, the player in EBX and the target still in EDI (no stack args, per collision.md:632's reading); a zero answer jumps to 0x481492 and answers 1, making FUN_00481600 send through FUN_00481030 |
| 00481476..8f | `MOV EDX,[EBP+0xc]` / `MOV EAX,[EBP+8]` / `MOV EBX,[EBP+0x10]` / `PUSH EDX/EAX` / `MOV EAX,ESI` / `CALL 0x4812e0` | out of position: FUN_004812e0 runs with the player in EAX, the id in EBX and action/type on the stack, walks toward the target and queues the action again; then answers 0 |
| 00481492..9b | `POP EBX` / `MOV EAX,1` / teardown / `RET 0xc` | in position: answers 1, which makes FUN_00481600 call FUN_00481030 to send the action (collision.md:438-448) |

## Reading

The function splits on FUN_00464820's answer about the target. A nonzero answer skips the range gate entirely and runs a direct send gated by FUN_0047a4f0 over ([player+0xc] or -1, id); either outcome answers 0. A zero answer demands a selectable target (bit 1 of +0xc4), then asks the range-and-line gate: out of position (range gate nonzero), FUN_004812e0 walks the unit toward the target and queues the action again, then the function answers 0; in position (range gate zero) it answers 1, which makes FUN_00481600 call FUN_00481030 to send the action. The zeroed-ECX abandon call closes the rejected paths.

## Oracle

`tools/emu/pending_interact_unit_target.py` runs game.exe with six hooks — FUN_00464820, FUN_0047a4f0, FUN_00481030, FUN_00467a70, FUN_00480c80 and FUN_004812e0 — each answering from the case's script and logging what it saw: the target pointer of the first test (asserted against the planted block), the gate word paired with the id, the direct send's ECX/EDX plus its three stacked words, the abandon call's zeroed ECX, the range gate's action/player/target triple and the walk command's EAX/EBX plus its two stacked words. The model replays both branches from the scripted answers, plants +0xc4's select bit and the player's +0xc gate word per case, and predicts the log, the answer, the restored EDI sentinel and ESP. Nine fixed cases cover a null target, a clear select bit, the out-of-position retry, the positioned walk, a null player on the nonzero branch (the -1 gate), both send-gate answers with a set player word, one of them with the id at 0; random cases re-roll the scripted answers and words. Nine planted defects — `zero_check_inverted`, `select_bit_wrong_mask`, `retry_answer_zeroed`, `walk_args_dropped`, `walk_args_swapped`, `send_gate_ignored`, `gate_always_minus_one`, `abandon_skipped` and `send_stack_id_first` — diverge on a fixed case, so each is caught at the default count and at `--count 1`.