# FUN_005aa180 — `owner_state_d_gate`

A 52-byte gate with no direct caller; its xref is the callback table slot at 0x73c860
(neighbouring slots hold FUN_005a9fb0 and FUN_005aa250). It takes one stack argument X
and leaves the incoming ECX/EDX untouched, passing them straight to the owner lookup.

## The disassembly (0x5aa180..0x5aa1b1)

| Address  | Instruction                            | Role                                          |
|----------|----------------------------------------|-----------------------------------------------|
| 0x5aa184 | `mov esi,[ebp+8]; test; jz`            | null X answers 2 before any call               |
| 0x5aa191 | `call FUN_00552fd0`                    | owner lookup, registers passed through (fastcall) |
| 0x5aa19a | `cmp esi,eax; jnz`                     | the answer must equal X                        |
| 0x5aa19e | `push 0xd; push eax; call FUN_00639df0`| state test (unit, 0xd)                         |
| 0x5aa1aa | `xor edi,edi`                          | the whole chain answering 0 sets it                       |

The default is 2 (`mov edi,2` at entry); a null X, a null or mismatching owner or a clear
state each fall back to it. FUN_00552fd0 is the owner lookup
of missiles.md (unit flag +0xc8 bit 10, then FUN_00552f60 on unit +0x98), and
FUN_00639df0(unit, state) is the state test already verified in collision.md; this
call probes state 0xd. The two pushes give the state call cdecl order: arg1 the unit
(the lookup result, equal to X by that point), arg2 the state id last-writer-first.

## The oracle

`tools/emu/owner_state_d_gate.py` hooks the owner lookup with a synthetic answer -
recording the pass-through ECX/EDX tuple - and the state test with a synthetic answer;
it checks which calls happen, both tuples and the returned dword 0 or 2. Fixed cases
pin the null-X path making no call, the broken-chain shapes, and the success
chain with a negative state answer (any non-zero counts). Mutants `null_arg_proceeds`,
`owner_equality_ignored`, `state_test_state_wrong`, `state_result_ignored` and
`pass_through_registers_set_to_x` are each caught at the default count and at
`--count 1`.