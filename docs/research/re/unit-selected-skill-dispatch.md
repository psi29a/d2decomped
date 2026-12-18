# FUN_004d8520 — `unit_selected_skill_dispatch`

Traced 2026-12-17 with tools/emu/unit_selected_skill_dispatch.py. 131 bytes
(`0x4d8520..0x4d85a2`), fastcall: ECX a unit, EDX an arbitrary value, plain RET
with no stack arguments. XrefsTo found one caller, the per-unit view draw-list
helper `FUN_004dc7b0`, at 0x4dc9ca; d2d carries it in the world-view and panels
ports (`apps/d2d/world_view.cpp:422+`, `panels.cpp:871`). The sibling
`FUN_004d85c0` is the same code with two differences listed below.

## Disassembly (0x4d8520..0x4d85a2)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 004d8520..22 | `PUSH EBX` / `PUSH ESI` / `PUSH EDI` | the three callee-saved registers go on the stack and are restored at both exits |
| 004d8523..26 | `MOV EDI,ECX` / `PUSH EDI` / `MOV EBX,EDX` | unit A is moved to EDI (and pushed as the list argument), value B to EBX; both are forwarded unchanged through the rest of the body |
| 004d8526..31 | `CALL 0x620250` / `MOV ESI,EAX` / `TEST` / `JZ` | `unit_skill_list(A)` (ret 4) selects the unit's selected skill node; a null node exits at 0x4d859f with whatever EAX holds, which is 0 from the callee |
| 004d8533..3c | `MOV EAX,EDI` / `CALL 0x4d84c0` / `TEST` / `JZ` | the type/mode gate (collision.md batch 12): true iff (type 0 and mode 0x12) or (type 1 and mode 0xe), false for any other pair including a null unit; a false answer exits at 0x4d859f with that answer |
| 004d853e..4d | three pushes (`0x26`, `0x6db944`, node) / `CALL 0x643ce0` / `TEST` / `JL` | `skill_node_id(node, ".\UNIT\PlrSkills.cpp", 0x26)` (ret 0xc) reads the skill id; a signed-negative id exits at 0x4d859f with the id itself |
| 004d854f..5b | `MOV ECX,[0x744304]` / `CMP EAX,[ECX+0xba0]` / `JGE` | the data-table global carries the Skills.txt row count at +0xba0; an id at or above it exits with the id itself, signed comparison (`JGE`) |
| 004d855d..6b | `IMUL EAX,EAX,0x23c` / `ADD EAX,[ECX+0xb98]` / `TEST` / `JZ` | row = base at +0xb98 + id x 0x23c (the Skills.txt row stride from skills.md); a null row exits with 0 from the callee's register state |
| 004d856d..79 | `MOVSX EAX,word ptr [EAX+0x2e]` / two compares / `JNZ` | the row's type short selects the dispatch: 0x43 ('C') jumps to the gated call, 0x4c ('L') falls through; any other sign-extended value exits at 0x4d859f with itself |
| 004d857b..81 | `PUSH 0x1` / `MOV EDX,EBX` / `MOV ECX,EDI` / `CALL 0x4c9060` | the 'L' branch: a literal 1 is pushed and `FUN_004c9060(A, B)` (ret 4) runs with ECX/EDX set from EDI/EBX |
| 004d858a..92 | `PUSH ESI` / `CALL 0x6446a0` / `TEST AL,0x1` / `JZ` | the 'C' branch: `skill_get_flags(node)` (ret 4) reads bit 0 of its answer; a clear bit exits with that flags answer |
| 004d8594..9a | `PUSH 0x1` / ECX/EDX set / `CALL 0x4c9990` | the gated call: `FUN_004c9990(A, B)` (ret 4) with a literal 1 pushed |
| 004d859f..a2 | three pops / `RET` | shared exit; EAX is the last executed callee's answer |

## Reading

The function takes the unit's currently selected skill and decides which of two
untraced SKILLS-module entry points should act on the (unit, value) pair: 'C'
rows reach their target only through a `skill_get_flags` bit 0 gate, 'L' rows go
straight in. The row table comes from the same Skills.txt data the skills system
uses (`[0x744304]+0xb98/+0xba0`, stride 0x23c), and video-drivers.md:195 records
that `FUN_004c9060`/`FUN_004c9990` feed `FUN_004f67c0`'s perspective/sprite-size
path (3D rendering). EAX at the return is per exit path — measured by the oracle
— so the single caller must be testing nothing through it or ignoring it.

The sibling `FUN_004d85c0` differs in three measured places: it passes line 0x4f
instead of 0x26 to `skill_node_id`, pushes literal 0 instead of 1 before each
target call, and swaps which unit/value register role goes where (its EDX value
becomes the first argument). Its type/mode gate call is the same 0x4d84c0.

## Oracle

    cd tools/emu && .venv/bin/python unit_selected_skill_dispatch.py --exe /path/to/game.exe --mutation-check

The six callees are hooks with the ret n the disassembly confirms (4, plain RET,
0xc, 4, 4, 4), answering values planted per case. A fake data table in emulated
memory ([0x744304] points at it; row base and count bound are planted words) lets
the bound checks and the kind read run game.exe's own code over a controlled row.
The model computes the event order, each argument (including the literal third
argument and the ECX/EDX forwarding) and the final EAX per exit path before the
call runs; it also checks that EBX/ESI/EDI return as planted sentinels and that
ESP ends balanced at the plain RET. Fixed cases cover each of the nine exits
(null node, false gate, negative id, id past the count, null row, clear flags
bit, set flags bit, 'L' kind, unknown kind) plus random ones; twelve planted
defects — `line_word_wrong`, `gate_forwarded_node`, `node_zero_still_gates`,
`flags_gets_unit`, `cast_targets_swapped`, `literal_zero`,
`kind_not_sign_extended`, `stride_wrong`, `base_offset_wrong`, `eax_from_list`,
`flags_bit_ignored` and `count_field_wrong` — diverge on a fixed case, so each is
caught at the default count and at `--count 1`. The harness verifies the file
string bytes at 0x6db944 against ".\UNIT\PlrSkills.cpp" from game.exe's image.