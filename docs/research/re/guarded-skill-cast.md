# FUN_005bf170 — `guarded_skill_cast`

A frame function with EDX the caster unit, ECX a context pointer and one stack
argument at [ebp+8] whose +4 word (−1 when the pointer is null) is the code to
validate; it cleans 0x14 bytes of arguments. XrefsTo for the entry came back empty
(measured 2026-12-10): no recorded call site and no data reference.

## The disassembly (0x5bf170..0x5bf1df)

| Address  | Instruction                                    | Role                                          |
|----------|------------------------------------------------|-----------------------------------------------|
| 0x5bf180 | `OR EAX,0xffffffff`                            | a null argument feeds −1 into the validator   |
| 0x5bf189 | `CALL FUN_006335f0(code)`                      | bounds-checks the code against a runtime count |
| 0x5bf192 | fall-through return                            | EAX carries that zero out                     |
| 0x5bf19a | `CALL FUN_00553540(ctx, caster)`               | the target derivation (frontier-ring.md)      |
| 0x5bf1af | `CALL FUN_005fdca0(caster, 0x2f; 1, target, 0)` | cast at a target when one exists             |
| 0x5bf1be | two getter calls on the +0x2c pointer          | ushorts at +0x12 and +0x10 of that pointer    |
| 0x5bf1d7 | `CALL FUN_005fdd60(caster, 0x2f; 1, w, w, 0)`  | the spot-cast twin with no target             |

The two helpers are the cast pair skills.md documents at its phase-6 section: ECX the
caster, EDX a skill id (here 0x2f), then stack parameters. The stack shapes differ in
one detail worth pinning down: on the null-target path the first getter's result stays
on the stack when the second is called, so FUN_005fdd60 receives four dwords while
FUN_005fdca0 receives three; both callees clean exactly what their caller stages. The
trailing rows are unverified against data tables: no MPQ tree was available on this
machine when the entry was traced.

## The oracle

`tools/emu/guarded_skill_cast.py` hooks the validator, the target derivation, both
ushort getters and both cast helpers with their real stack cleanups (1, 2, 1, 1, 3 and
4 dwords) plus the skill id each dispatch passes in EDX. It checks each tuple and the
returned dword — which rides out from whichever helper ran last, zero on the invalid
path. Mutants `code_from_word0`, `validator_gate_open`, `spot_getter_swapped` and
`skill_id_wrong` are each caught at the default count and at `--count 1`. Cases cover
null arguments, both validator answers, a target word of either sign or zero and the
two dispatch shapes.