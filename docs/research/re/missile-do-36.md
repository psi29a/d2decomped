# FUN_005b0a40 — `missile_do_36`

Table slot 36 of the pSrvDoFunc base 0x73c768 used by missiles.md for do 20 and do
30: the data reference at 0x73c7f8 is this entry (0x73c7f8 − 0x73c768 = 4 * 36). No
direct call site exists. It takes ECX the game and EDX the holder, saves both in EDI
and ESI, and ends with a tail jmp into FUN_005ae1f0 that answers for the function.

## The disassembly (0x5b0a40..0x5b0a93)

| Address  | Instruction                                        | Role                                          |
|----------|----------------------------------------------------|-----------------------------------------------|
| 0x5b0a48 | `call FUN_0064a380(holder)`                        | the srvdata word +0x10 reader, unconditioned   |
| 0x5b0a50 | `call FUN_0064a730(holder)`                        | target x (srvdata +0x28), also unconditioned   |
| 0x5b0a55 | `TEST` / `JNZ` and `CMP 0x64` / `JG`               | body runs only for x == 0 and value ≤ 100 signed |
| 0x5b0a61 | `d2d_missile_set_data_28(holder, 1)`               | records the word                               |
| 0x5b0a67 | `call unit_room(holder)`                           | the holder's room                              |
| 0x5b0a71 | `call FUN_005444b0(game, 0x24)`                    | a kind-36 search over the game list            |
| 0x5b0a7f | `call FUN_0058e920` (stack holder)                 | spawn at the holder, only when the search hits |
| 0x5b0a87 | `call FUN_0061aed0(room, 1)`                       | room flag helper, runs on both paths           |
| 0x5b0a93 | tail `jmp FUN_005ae1f0`                            | the standing-struck step answers               |

There is no row lookup and no null test in this function - the two getters run before
any gate. The ten dwords pushed on the body path (the holder twice for the getters,
one plus a 1 for set data 28, one for unit room, the game plus 0x24 for the search,
the holder for the spawn and the room plus a 1 for the flag helper) balance exactly
against the callees' cleanup, which is what lets the tail jmp land back at the
caller's return address.

## The oracle

`tools/emu/missile_do_36.py` hooks both getters, set data 28, unit room, the search,
the spawn, the flag helper and the tail step, then checks each tuple plus the return
against the model above. Mutants `tx_gate_ignored`, `limit_includes_101`,
`zero_search_still_spawns`, `flag_inside_search_gate`, `d28_word_wrong` and
`tail_registers_swapped` are each caught at the default count and at `--count 1`. The
gate bound is signed: values above 100 skip, so −1 still enters the body. Which
Missiles.txt row uses do 36 is unverified: no MPQ tree was available on this machine
when the entry was traced.