# FUN_005af170 — `missile_frame_ring_relocate`

A frame step with no recorded caller or data reference. It takes ECX (a value handed to
the tail step) and EDX (the holder), consumes no stack slots, and its answer comes from
the tail call into FUN_005ae1f0.

## The disassembly (0x5af170..0x5af23b)

| Address  | Instruction                                        | Role                                          |
|----------|----------------------------------------------------|-----------------------------------------------|
| 0x5af17a | null holder test                                    | bail                                           |
| 0x5af17f | `[esi+4]` handle, signed negative check             | inlined row lookup of the control block        |
| 0x5af186 | `CMP` against the +0xb6c limit (`JGE`, signed)      | one at or past the limit bails                 |
| 0x5af19a | base + handle*0x1a4, zero test                      | a computed row of zero bails                   |
| 0x5af1af | row `[+0x3c]` clamped to at least 1 in EBX          | the remainder's divisor                        |
| 0x5af1c0 | `call FUN_0064a3b0(holder)`                         | pick = srvdata word[+0xe] - word[+0x10]        |
| 0x5af1c5 | `CMP pick, [+0x38]; JGE`                            | strict threshold; equality skips               |
| 0x5af1cb | `IDIV EBX`, remainder must be zero                  | the counter's alignment gate                   |
| 0x5af1d2/1da | `call FUN_0064a730` / `d2d_missile_target_y`   | target x and y from srvdata +0x28 and +0x2c    |
| 0x5af1e1 | `(x - y)/2` truncated; `(x + y)/2` truncated        | the two halves via CDQ/IDIV correction + SAR   |
| 0x5af1fa/204 | `FUN_0045ae20(holder)`, `FUN_0045adf0(holder)`  | two holder reads, one half added to each       |
| 0x5af210 | `call FUN_00648ad0`                                 | mover: (holder[+0x2c], b, a)                   |
| 0x5af21c | `call FUN_00649970`                                 | route: (holder[+0x2c], holder, 0)              |
| 0x5af223/22a | `d2d_missile_set_data_28/_2c`                  | records the two halves on the holder           |
| 0x5af234 | tail `call FUN_005ae1f0` (ECX = saved param, EDX = holder) | its answer is this function's          |

Each of the four bail conditions answers 2 with no calls: null holder, a negative
handle, a handle at or past the +0xb6c limit, and a computed row address of zero. Only after
pick < row[+0x38] and pick mod max(1, row[+0x3c]) is zero do the mover, route and the
two data writes happen; both are truncated (toward-zero) halvings.

## The oracle

`tools/emu/missile_frame_ring_relocate.py` installs a synthetic control block, hooks
the picker, the two target reads, the two holder reads, the mover, the route, both data
writers and the tail step, then checks each tuple plus the return against a model of
the formulas above. Mutants `mod_gate_ignored`, `threshold_equality_open`,
`halfs_floor_div`, `move_route_args_swapped`, `set_data_2c_value_wrong`,
`zero_row_gate_ignored`, `negative_handle_unchecked` and `tail_registers_swapped` are
each caught at the default count and at `--count 1`. The picker's own body (FUN_0064a3b0)
is the srvdata delta of missiles.cpp:927's caller; the target pair mirrors
d2d_missile_target_y at +0x2c, with FUN_0064a730 reading the x word at +0x28.