# FUN_0060fd90 — `stpl_table_teardown`

A hash-table sub-object teardown for the stpl.h family. Fastcall-style: ECX = the
object, plain RET (the stack is already balanced at entry), return value in EAX. The
sole caller found is FUN_00610aa0, which names.tsv maps into `stpl_hash_delete`'s chain
and calls twice, on obj+0x2c and on obj+4; no d2d counterpart exists yet, so the
reading below stays mechanical.

## The disassembly (0x60fd90..0x60fe21)

The prologue registers an SEH frame: handler data 0x6ca326, the previous record
loaded from FS:[0], a stack cookie read through 0x749de0 and the frame anchored at
`[EBP-0xc]`. Nothing unwinds out of line; the registration is removed in-line before
the epilogue. The body then runs four calls and one splice:

| Address     | Instruction                                  | Role                                                    |
|-------------|----------------------------------------------|---------------------------------------------------------|
| 0x60fdc8    | `[obj]` ← 0x6e62b4                           | a descriptor word is stored into the object's first slot |
| 0x60fdd3    | `CALL` 0x60eb70 with ECX = obj, flag 1       | the bucket drain claimed by stpl-bucket-drain.md         |
| 0x60fdd8    | `CALL` 0x60f610 with ECX = obj+0x14          | frees the bucket array                                   |
| 0x60fdda    | `CALL` 0x60e820 with ECX = obj+4             | unlinks the sub-object's list                            |
| 0x60fde7    | unsigned test of `[obj+8]`, `JZ` past        | a null link word skips the whole splice                  |
| 0x60fde9…   | prev ← `[obj+0xc]`; negative: t = ~prev      | the complement-aware resolution                         |
|             | otherwise: t ← prev + (obj+8 - `[ [link+4] ]`)| a positive link travels through a stored offset        |
| 0x60fdfb    | `[t]` ← link                                 | the resolved slot takes the entry's word                 |
| 0x60fdfd…   | neighbour repair, unconditional              | `[ [w0]+4 ]` takes the header's second word             |
| 0x60fe05…   | both header words cleared                    | `[obj+8]` and `[obj+0xc]` ← 0                           |
| 0x60fe21    | plain `RET`                                  | EAX holds the header's first link word when it spliced   |

On the null-link shape the function returns whatever FUN_0060e820 left in EAX; no
CRT or import-table call sits anywhere on this path, so the harness runs it natively.

## What stands in for what

- `FUN_0060eb70` is a recording stand-in: stpl-bucket-drain.py verifies that walker
  against its own model, so this oracle claims only the boundary and the flag-1 argument.
- `FUN_0060f610` (the bucket-array free) is claimed by h-hasharrays.md's harness;
  here it records the argument obj+0x14 and leaves EAX alone.
- `FUN_0060e820` is verified by h-lists.py against encoded chains; its stand-in
  returns 0 so both sides agree on the null-link return path.

## The oracle

`tools/emu/stpl_table_teardown.py` runs FUN_0060fd90 natively in Unicorn against a
model that mirrors each block above, planting the two well-formed header states this
function can be shown — an empty terminator (`[obj+8]` = obj+8, `[obj+0xc]` = ~obj+8)
and a cleared header (both words 0) — plus per-call argument events. The positive-link
branch of the splice needs a multi-link header that only real drain code produces; the
docstring notes it stays unreachable for hand-built shapes. `--mutation-check` plants
six defects (the descriptor store, the drain flag, both stand-in arguments, the
post-splice clears and the null-link skip) and requires each to be caught at the
default count and at `--count 1`. Checks game.exe only.