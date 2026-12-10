# FUN_005bf1f0 — `guarded_spot_cast`

The spot-cast twin of `FUN_005bf170` (`guarded-skill-cast.md`), with the target
derivation and both ushort getters cut out. It takes EDX the caster and one
meaningful stack argument at [ebp+8] whose +4 word (−1 when the pointer is null) is
the code to validate; it cleans 0x14 bytes of arguments, so five dwords reach the
frame — the two coordinates sit at [ebp+0x10] and [ebp+0x14] as low words. XrefsTo
for the entry came back empty (measured 2026-12-10).

## The disassembly (0x5bf1f0..0x5bf233)

| Address  | Instruction                                    | Role                                          |
|----------|------------------------------------------------|-----------------------------------------------|
| 0x5bf1f8 | `PUSH ESI` then `MOV ESI,EDX`                  | the caster survives across the validator call |
| 0x5bf1fd | `OR EAX,0xffffffff`                            | a null argument feeds −1 into the validator   |
| 0x5bf206 | `CALL FUN_006335f0(code)`                      | bounds-checks the code against a runtime count |
| 0x5bf20d | fall-through return                            | EAX carries that zero out                     |
| 0x5bf214 | two `MOVZX` from +0x10 and +0x14                | low words of the coordinate dwords            |
| 0x5bf21c | four pushes: 0, y word, x word, 1              | the spot-cast stack shape                     |
| 0x5bf229 | `CALL FUN_005fdd60(caster, 0x2f; 1, x, y, 0)`  | the phase-6 spot-cast helper (skills.md)      |

Both callees were traced before this entry — the validator and the spot-cast helper
both appear in guarded-skill-cast.md — although the TODO line for T274 counts one
internal call untraced; nothing beyond these two shapes remained at this address.
The trailing stack rows are unverified against data tables: no MPQ tree was available
on this machine when the entry was traced.

## The oracle

`tools/emu/guarded_spot_cast.py` hooks the validator and FUN_005fdd60 with their real
stack cleanups (1 and 4 dwords) plus the skill id passed in EDX. It checks each tuple
and the returned dword — which rides out from the helper, zero on the invalid path.
Mutants `code_from_word0`, `validator_gate_open`, `axis_swap` and `skill_id_wrong` are
each caught at the default count and at `--count 1`. Cases cover null arguments and
both validator answers.