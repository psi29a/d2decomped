# FUN_005af590 — `missile_do_21`

Table slot 21 of the pSrvDoFunc base 0x73c768 used by missiles.md for do 20 and do
30: the data reference at 0x73c7bc is this entry (0x73c7bc − 0x73c768 = 4 * 21). No
direct call site exists. It takes ECX and EDX only, EBX keeps the incoming ECX and ESI
the holder in EDX, and the answer comes from a tail jmp into FUN_005af540 (missile do
20), which was traced earlier in missiles.md "A missile on its owner's spot".

## The disassembly (0x5af590..0x5af619)

| Address  | Instruction                                        | Role                                          |
|----------|----------------------------------------------------|-----------------------------------------------|
| 0x5af594 | null holder test                                    | bail                                           |
| 0x5af59b | `[esi+4]` handle, signed negative check             | inlined row lookup of the control block        |
| 0x5af5a2 | `CMP` against the +0xb6c limit (`JGE`, signed)      | one at or past the limit bails                 |
| 0x5af5b6 | base + handle*0x1a4, zero test                      | a computed row of zero bails                   |
| 0x5af5c9 | `CMP word [+0x18], 0`                               | the row's skill word gates the whole path      |
| 0x5af5d4 | `call d2d_path_flag_8(holder[+0x2c])`               | a zero flag also skips to the tail             |
| 0x5af5df/5e7 | `FUN_0045ae20`, `FUN_0045adf0` (fastcall ECX holder) | two reads of the holder                  |
| 0x5af5f3 | `call FUN_0064a210(holder)`                         | the level (collision.md names it so)           |
| 0x5af5fa | `call FUN_0064a280(holder)`                         | the skill                                      |
| 0x5af604 | `call FUN_00552fd0` (ECX the saved param, EDX the holder) | the owner lookup, plain ret           |
| 0x5af60d | `call FUN_0056ede0` (ECX the saved param, EDX the owner) | apply: five staged dwords below          |
| 0x5af619 | tail `jmp FUN_005af540`                             | do 20 answers for this function                |

Both gates answer by reaching the tail jmp with no intermediate calls, and each of the
four lookup bails returns 2 directly. The apply call is where the stack bookkeeping
matters: the main path pushes eight dwords (the holder's +0x2c pointer, both reads,
the skill word, two holder pointers for the level/skill getters and the skill result),
the two getters clean one each and path flag cleans its own pointer, so FUN_0056ede0
must take the remaining five - lowest address first: the skill result, the level
result, the skill word, then the second and first read. Ghidra's parameter list for
the call agrees with that layout, and without those five pops the tail jmp would land
at the wrong return address.

## The oracle

`tools/emu/missile_do_21.py` installs a synthetic control block, hooks path flag, the
two reads, both getters, the owner lookup, the apply call and the tail step, then
checks each tuple plus the return against the model above. Mutants
`zero_skill_gate_ignored`, `path_flag_zero_proceeds`, `staged_order_swapped`,
`apply_reads_swapped`, `owner_lookup_regs_swapped` and `tail_registers_swapped` are
each caught at the default count and at `--count 1`. Which missile row in Missiles.txt
uses do 21 is unverified: no MPQ tree was available on this machine when the entry was
traced.