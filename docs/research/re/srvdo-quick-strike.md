# SOURCE: srvdo 92 (Quick Strike) — game.exe 1.14d

Row of `build/gaps/functions.tsv` that carried status `cited` on 2026-12-17
(`python3 tools/gaps.py`): `005cbfc7` (136 bytes, SKILLS/SkillMonst.cpp, one
caller, five callees) is cited at skills-frontier.md:53 — "The parent validates
a skill ID against the Skills.txt count and resolves its 0x23c-byte row. The
branch gets a unit via `FUN_00553540`, applies `FUN_0057d4f0` and
`FUN_0057c9f0`, checks the signed row short at +0x48 (falling back to
`FUN_0063e6b0` for type-1 units), validates it against the table count +0xb6c,
then calls `FUN_0056ecb0` and returns 1; failed gates return 0." — and listed
among the `FUN_0057c9f0` callers at combat.md:1286 ("which drop a record they
won't resolve") — but it had no oracle of its own. The queue item that brought
it here is BK726. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp \
        -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x5cbf90 0x5cc060 /tmp/d.txt

`FUN_005cbfc7` is the branch body inside `FUN_005cbf90`, the srvdofunc 92
handler. `XrefsTo 0x5cbf90` finds one data reference, `0x732420` — slot 92 of
the srvdofunc table at `0x7322b0` (function-ids.md:57; reading the table
through the emulator puts `0x5cbf90` at slot 92 and `0x56f550`,
`srvdo_left_hand_throw` per names.tsv, at slot 5). `XrefsTo 0x5cbfc7` finds
one conditional jump, `0x5cbfbb` in the parent — the branch has no independent
entry, as skills-frontier.md notes. The port comment at
`components/game/ai.cpp:2644` names the skill: "Quick Strike (srvdofunc 92,
FUN_005cbf90 -> FUN_0056ecb0): its srvmissilea raven1, Blood Raven's MissA1
too." Hence `srvdo_quick_strike`, following `srvdo_left_hand_throw` (slot 5).

The **d2d** column is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005cbfc7` | `srvdo_quick_strike` | The branch of the srvdofunc 92 handler (`FUN_005cbf90`: ECX the game context, EDX the unit, stack the skill id and a level, `ret 8`). The guards answer 0 for a negative id, an id at or above the count at `[[0x744304]+0xba0]` or a null row (base `+0xb98` plus id × `0x23c`). The branch takes the target (`FUN_00553540`, 0 answers 0), runs the pair `FUN_0057d4f0(context, unit, target, 0)` and `FUN_0057c9f0(context, unit, target)`, reads the signed short at the row's `+0x48`, replaces a negative one with `FUN_0063e6b0(context, unit, unit, 1)` when the unit's first word is 1, checks the value against the limit at `+0xb6c`, fires `FUN_0056ecb0(context, value, unit, skill, level, 0, 0, 0, 0, 1)` and answers 1. Run: `cd tools/emu && .venv/bin/python srvdo_quick_strike.py --exe /path/to/game.exe --mutation-check` | not compared |

## The reading

`FUN_005cbf90` (`0x5cbf90..0x5cc04c`, read 2026-12-17 with `Disasm`) is

    005cbf90  PUSH EBP
    005cbf91  MOV EBP,ESP
    005cbf93  PUSH ECX                       ; the context, kept at [EBP-4]
    005cbf94  PUSH ESI
    005cbf95  PUSH EDI
    005cbf96  MOV EDI,dword ptr [EBP + 0x8]  ; the skill id
    005cbf99  TEST EDI,EDI
    005cbf9b  MOV ESI,EDX                    ; the unit
    005cbf9d  MOV dword ptr [EBP + -0x4],ECX
    005cbfa0  JL 0x005cbfbd                  ; negative id: 0
    005cbfa2  MOV EAX,[0x00744304]           ; the srvdo table
    005cbfa7  CMP EDI,dword ptr [EAX + 0xba0]
    005cbfad  JGE 0x005cbfbd                 ; id at or above the count: 0
    005cbfaf  IMUL EDI,EDI,0x23c
    005cbfb5  ADD EDI,dword ptr [EAX + 0xb98] ; the row
    005cbfbb  JNZ 0x005cbfc7                 ; a null row: 0
    005cbfbd  POP EDI
    005cbfbe  XOR EAX,EAX
    005cbfc0  POP ESI
    005cbfc1  MOV ESP,EBP
    005cbfc3  POP EBP
    005cbfc4  RET 0x8
    005cbfc7  PUSH EBX                       ; --- the branch (this item) ---
    005cbfc8  PUSH ESI                       ; the unit (ESI already holds EDX)
    005cbfc9  PUSH ECX                       ; the context
    005cbfca  CALL 0x00553540                ; the target for the unit
    005cbfcf  MOV EBX,EAX
    005cbfd1  TEST EBX,EBX
    005cbfd3  JZ 0x005cc044                  ; no target: 0
    005cbfd5  MOV ECX,dword ptr [EBP + -0x4]
    005cbfd8  PUSH 0x0
    005cbfda  PUSH EBX                       ; the target
    005cbfdb  MOV EDX,ESI                    ; the unit
    005cbfdd  CALL 0x0057d4f0                ; resolve and apply the pair
    005cbfe2  PUSH EBX                       ; the target
    005cbfe3  MOV EBX,dword ptr [EBP + -0x4]
    005cbfe6  MOV EDX,ESI
    005cbfe8  MOV ECX,EBX
    005cbfea  CALL 0x0057c9f0                ; drop the pair, unlinking first
    005cbfef  MOVSX EAX,word ptr [EDI + 0x48] ; the row's signed short
    005cbff3  TEST EAX,EAX
    005cbff5  JGE 0x005cc00c
    005cbff7  TEST ESI,ESI
    005cbff9  JZ 0x005cc008                  ; no unit: keep the negative
    005cbffb  CMP dword ptr [ESI],0x1
    005cbffe  JNZ 0x005cc008                 ; not type 1: keep the negative
    005cc000  PUSH 0x1
    005cc002  PUSH ESI                       ; the unit
    005cc003  CALL 0x0063e6b0                ; the mode's missile field
    005cc008  TEST EAX,EAX
    005cc00a  JL 0x005cc044                  ; still negative: 0
    005cc00c  MOV ECX,dword ptr [0x00744304]
    005cc012  CMP EAX,dword ptr [ECX + 0xb6c]
    005cc018  JGE 0x005cc044                 ; at or above the limit: 0
    005cc01a  MOV EDX,dword ptr [EBP + 0xc]  ; the level
    005cc01d  MOV ECX,dword ptr [EBP + 0x8]  ; the skill id
    005cc020  PUSH 0x1
    005cc022  PUSH 0x0
    005cc024  PUSH 0x0
    005cc026  PUSH 0x0
    005cc028  PUSH 0x0
    005cc02a  PUSH EDX                       ; the level
    005cc02b  PUSH ECX                       ; the skill id
    005cc02c  PUSH ESI                       ; the unit
    005cc02d  MOV EDX,EAX                    ; the value
    005cc02f  MOV ECX,EBX                    ; the context
    005cc031  CALL 0x0056ecb0                ; fire the missile
    005cc036  POP EBX                        ; --- success: 1 ---
    005cc037  POP EDI
    005cc038  MOV EAX,0x1
    005cc03d  POP ESI
    005cc03e  MOV ESP,EBP
    005cc040  POP EBP
    005cc041  RET 0x8
    005cc044  POP EBX                        ; --- a failed gate: 0 ---
    005cc045  POP EDI
    005cc046  XOR EAX,EAX
    005cc048  POP ESI
    005cc049  MOV ESP,EBP
    005cc04b  POP EBP
    005cc04c  RET 0x8

The pair is the damage-record family combat.md describes: `FUN_0057d4f0`
resolves the record, applies the hit's effects and ends with `FUN_0057c9f0` on
the pair, dropping it out of reach (combat.md:1276); `FUN_0057c9f0` (ECX the
context, EDX the attacker, the struck unit on the stack, `RET 4`) frees the
nodes whose +4 / +8 / +0xc / +0x10 equal the two units' raw +0 / +0xc,
unlinking each first (combat.md:1282). This branch calls `FUN_0057c9f0`
directly after `FUN_0057d4f0` — one of the callers combat.md:1286 lists as
"drop a record they won't resolve".

`FUN_0063e6b0` selects a mode's missile field (council-s1.md:46); here the
second stack word is 1. `FUN_0056ecb0` is the missile maker skills.md names
("`FUN_0056ee90` with the skill row's +0x04 flag"); the `FUN_005ca260` row of
skill-functions.md calls it with eight stack words (unit, skill, level, dx,
dy, 0, 0, 0), and this branch passes (unit, skill, level, 0, 0, 0, 0, 1) —
what is passed, recorded as passed. The signed short at the row's `+0x48` is
the offset the `FUN_005c9640` row reads as srvmissilea (skills.md:1207 gives
srvmissile as `+0x46`); the limit at `+0xb6c` is the same gate
`strike_approach_gate` checks (names.tsv).

The branch's prologue saves EBX, ESI (already the unit) and ECX (the context);
the target callee `FUN_00553540` cleans its two stack words with `ret 8`, so
the epilogues restore the entry EBX, EDI and ESI (saved by the parent and the
branch); the guard path at `0x5cbfbd` also restores the entry EDI and ESI.
The oracle checks the picture per path.

## Verification

`tools/emu/srvdo_quick_strike.py` runs the real parent under Unicorn so the
branch executes with its genuine inherited frame, with the five callees hooked
as recorders: the target getter answers the case's fake target, the pair
helpers, the selector and the missile answer case-controlled values, and the
fake table lives at the global `0x744304` the parent loads. Each case checks
the ordered events, EAX, the register picture at the `ret` (EBX, ECX, EDX,
ESI, EDI, EBP per path), ESP (the `ret 8` balance) and EIP == RET_MAGIC.
Fixed cases cover a plain success, a negative id, an id at the count, a null
row base, a null target, a negative short with a type-2 unit and with a null
unit, the type-1 fallback answering and answering below zero, a value at the
limit and one below it, a null unit argument with a non-negative short, the
last row and a zero short; random cases add other ids, table fields, row
shorts and fallback answers. Planted bugs are checked:
`unit_call_dropped`, `unit_returns_zero`, `unit_args_swapped`,
`apply_dropped`, `apply_args_wrong`, `apply_ctx_wrong`, `unlink_dropped`,
`unlink_args_wrong`, `row_offset_wrong`, `row_unsigned`, `row_base_ignored`,
`fallback_skipped`, `fallback_type_check_wrong`, `fallback_args_wrong`,
`fallback_ignored`, `limit_check_dropped`, `limit_off_by_one`,
`limit_field_wrong`, `missile_dropped`, `missile_args_wrong`,
`missile_ctx_wrong`, `missile_value_wrong`, `count_guard_dropped`,
`negative_guard_dropped`, `epilogue_shuffle_wrong`, `eax_wrong` and
`ret_word_wrong`.

    cd tools/emu
    .venv/bin/python srvdo_quick_strike.py --exe /path/to/game.exe --mutation-check
