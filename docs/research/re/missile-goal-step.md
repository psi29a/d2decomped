# FUN_005b0640 — `missile_goal_step`

A seed-step move with no recorded caller or data reference. It takes ECX (a value handed
to the step at the end) and EDX (the holder), consumes no stack slots, and its answer
comes from a call into FUN_005ae1f0 with the saved param and the holder.

## The disassembly (0x5b0640..0x5b079d)

| Address  | Instruction                                        | Role                                          |
|----------|----------------------------------------------------|-----------------------------------------------|
| 0x5b064c | null holder test                                    | bail                                           |
| 0x5b0653 | `[esi+4]` handle, signed negative check             | inlined row lookup of the control block        |
| 0x5b0660 | `CMP` against the +0xb6c limit (`JGE`, signed)      | one at or past the limit bails                 |
| 0x5b0674 | base + handle*0x1a4, zero test                      | a computed row of zero bails                   |
| 0x5b0683 | row `[+0x38]` clamped to at least 1 in EDI          | the remainder's divisor                        |
| 0x5b0694 | `call FUN_0064a3b0(holder)`                         | pick = srvdata word[+0xe] - word[+0x10]        |
| 0x5b069a | `IDIV EDI`, remainder must be zero                  | the alignment gate; a nonzero one tails out    |
| 0x5b06c2/6d1 | `call FUN_0064a730` / `d2d_missile_target_y`   | target x and the y pair from srvdata          |
| 0x5b06cb | `call FUN_00650e40(holder+0x20, x)`                 | seed block: stores x at +0x20, 666 at +0x24   |
| 0x5b06ec/6fd | `MUL 0x6ac690c5`, add 666, store both words     | one LCG step over the pair (missiles.md seed)  |
| 0x5b070e/71c | sign-picked halves, each through div-by-4 +3 bias | two clamped-to-1 scaled deltas from the y word |
| 0x5b0744/74f | `FUN_0045ae20(holder)`, `FUN_0045adf0(holder)`  | two holder reads, one delta added to each      |
| 0x5b075b | `call FUN_00648ad0`                                 | mover: (holder[+0x2c], b + q1, a + q2)         |
| 0x5b0767 | `call FUN_00649970`                                 | route: (holder[+0x2c], holder, 0)              |
| 0x5b076e/775 | `FUN_00650e50(holder+0x20)` into set_data_28    | data 28 gets the seed block's low word         |
| 0x5b0781/788 | packed `(q2 & 0xffff) << 16 \| (q1 & 0xffff)`   | data 2c via `d2d_missile_set_data_2c`          |
| 0x5b0792 | `call FUN_005ae1f0` (ECX = saved param, EDX = holder) | its answer is this function's              |

The four bail conditions each answer 2 with no calls: null holder, a negative handle, a
handle at or past the +0xb6c limit, and a computed row address of zero. A nonzero
remainder against max(1, row[+0x38]) also answers via the step call on (saved param,
holder) before any of the body runs. The push before the `FUN_0045adf0` call at
0x5b074e is not consumed by that callee; it stays on the stack and lands as the mover's
third argument.

The y pair comes from the dword FUN_0064a780 returns: its low half is the +0x2c word,
its high half the following one. The LCG result's low bit picks which halves negate;
each scaled delta goes through the signed div-by-4 that adds 3 before shifting when the
value is negative, and a zero result becomes 1.

## The oracle

`tools/emu/missile_goal_step.py` installs a synthetic control block, hooks the picker,
the two target reads, the two holder reads, the mover, the route, both data writers and
the tail step, runs FUN_00650e40/FUN_00650e50 natively so the seed writes are real, and
checks each tuple plus the return against a model of the formulas above. Mutants
`remainder_gate_ignored`, `divisor_from_f3c`, `div4_floor_bias`, `move_args_swapped`,
`zero_row_gate_ignored`, `negative_handle_unchecked`, `tail_registers_swapped` and
`seed_add_wrong` are each caught at the default count and at `--count 1`. The picker is
the srvdata delta used by missiles.cpp's caller; target x/y mirror
d2d_missile_target_y at +0x28/+0x2c, with FUN_0064a730 reading the x word.