# FUN_005a9f90 — `zero_arg_elem_calc_forward`

A 26-byte thunk with no direct caller: the single xref is a data pointer at 0x73c84c,
one slot in the table of 0x5a9xxx calculation callbacks (neighbouring slots hold
FUN_005a9d80, FUN_005b07a0, FUN_005aa1c0 and friends). It takes one stack argument.

## The disassembly (0x5a9f90..0x5a9fa7)

| Address  | Instruction                     | Role                                      |
|----------|---------------------------------|-------------------------------------------|
| 0x5a9f93 | `cmp [ebp+8],0; jnz`            | a non-zero argument takes the xor tail    |
| 0x5a9f99 | `push 0; call FUN_005a9e10`     | zero argument: one pushed zero as operand |
| 0x5a9fa1 | `ret 4`                         | the callee's answer passes through        |
| 0x5a9fa4 | `xor eax,eax; ret 4`            | non-zero argument answers 0, no call      |

The gate is inverted relative to a usual "enabled" flag: only the zero argument runs
anything. FUN_005a9e10 is T361 in TODO.md (untouched by this batch); from this call
site it is an item-table based calculation (the same 0x1a4-stride record table with
base at PTR_DAT_00744304+0xb64 that missiles.md documents), and the thunk does not
normalise or inspect its answer.

## The oracle

`tools/emu/zero_arg_elem_calc_forward.py` hooks FUN_005a9e10 with a synthetic answer
and checks which branch happens: calls are empty for non-zero arguments, the call
tuple is the single zero for zero arguments, and the returned dword equals the
synthetic answer on the forwarding path. Mutants `nonzero_arg_forwards`,
`call_with_one`, `return_zero_instead` and `always_calls` are each caught at the
default count and at `--count 1`.