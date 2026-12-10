# FUN_005c0d20 — `list_element_at`

The guarded read side of the affix-list family: `affix_pick_add` (FUN_005c0d00)
writes stride-8 entries at +count×8 of a list its caller passes in ECX, and this
function returns the pointer to one entry. It takes EAX an element index and ECX
the list base, with the entry count as one stack argument at [ebp+8]; it cleans
0x4 bytes. XrefsTo for the entry came back empty (measured 2026-12-10), matching
the TODO's zero-callers note — the affix-list shape it serves is named by its
neighbour rather than by call sites of this function itself.

## The disassembly (0x5c0d20..0x5c0d35)

| Address  | Instruction                          | Role                                            |
|----------|--------------------------------------|-------------------------------------------------|
| 0x5c0d23 | `CMP EAX,[EBP+8]`                     | index against the entry count                    |
| 0x5c0d26 | `JL` / fall-through                   | a signed compare picks the branch                |
| 0x5c0d28 | `XOR EAX,EAX`                         | at or above the count, null comes back           |
| 0x5c0d2e | `LEA EAX,[ECX+EAX*8]`                 | below it, the pointer to entry `index`           |

Both operands read as signed dwords, so a negative index still indexes forward —
the function is a raw address computation with no clamping beyond the upper bound.

## The oracle

`tools/emu/list_element_at.py` is a leaf oracle: the function makes no internal
calls, so it checks the returned dword against a model across indices around the
bound (−1, 0, both sides of the count, and INT_MIN/INT_MAX extremes), small entry
counts including zero and two list bases. Mutants `off_by_one`, `unsigned_cmp` and
`stride_4` plant an off-by-one bound, an unsigned comparison and a wrong stride in
the model; each is caught at the default count and at `--count 1`.