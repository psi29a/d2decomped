# FUN_0060eb70 — `stpl_bucket_drain`

A bucket-array drain for the stpl.h hash-table family, in the shape used by three
callers: FUN_0060fd90 and FUN_00610020 (empty-then-free wrappers) pass flag 1 with
ECX = the table object, while FUN_00610aa0 (the destructor that names.tsv already
maps as stpl_hash_delete's first step) passes flag 0. Fastcall-style: ECX = the
object, one stack word = the mode flag, RET 4. It is byte-for-byte the walker of
FUN_0060ee60 apart from which drain helper it calls up front (0x60e820 here,
0x60ecb0 there); chat-ignorelist.md documents that twin's behaviour and this doc
covers this instance. None of the callers has a d2d counterpart yet, so the reading
below stays mechanical.

## The disassembly (0x60eb73..0x60eeb)

| Address    | Instruction                                        | Role                                                        |
|------------|----------------------------------------------------|-------------------------------------------------------------|
| 0x60eb7d   | `[obj+0x10]` ← 0                                   | the live-record word is cleared                             |
| 0x60eb80   | `CALL` 0x60e820 with ECX = obj+4                   | drains the sub-object's own list first                      |
| 0x60eb85   | unsigned compare of `[obj+0x18]` against 0, `JBE`  | a zero count jumps straight to the epilogue                 |
| 0x60eb93   | c ← signed word at B+k+8, k the byte offset        | each record is 12 bytes; k steps by 0xc per counted pass    |
| 0x60eb9b   | `JLE` on c                                         | a non-positive link slot counts the pass and advances       |
| 0x60eb9d   | flag compared with 0, `JZ` to the callback         | mode 0 calls out; any other mode splices in place           |
| 0x60ebe4…  | local counter +1, k += 0xc, continue while below n | the counted-pass block                                      |
| 0x60ebfb   | `RET 4`                                            | the stack word is popped by the cleanup                     |

The callback path (0x60ebd9) loads EDX = `[ [obj] ][0]`, pushes the record's +8
word, sets ECX = obj and calls it: thiscall-style with the vtable's first entry.
The splice path (0x60eba3…0x60ebd7) takes P = `[rec+0]`, targets Q = P + c, reads
the entry word S = `[Q]` and unwinds links around Q: a negative next word is used
complemented (`~next`), otherwise the target sits at `next + (Q - [S+4])`; the
resolved slot takes S, the neighbour's next field takes the pair again, and Q's two
words are cleared. Each positive record therefore needs two passes — one that runs
the splice or the callback, one that sees the emptied header and advances k.

## What stands in for what

- `FUN_0060e820` (the sub-object drain at obj+4) is a recording stand-in; h_lists.py
  verifies that helper against encoded chains on its own, so this oracle claims only
  the call boundary and the argument obj+4. On the zero-count path T280 returns
  whatever that helper left in EAX; the stand-in pins it to 0 so both sides agree.
- The mode-0 callback lands on a sentinel hooked by the harness, called with ECX =
  obj and the record's +8 word as its stack argument. The walk only converges when
  the callback empties the bucket header itself — the same deleting stand-in
  ignorelist_remaining.py uses for FUN_0060ee60 — so the oracle supplies exactly
  that behaviour and claims nothing about a real vtable entry beyond the call site.
- Case shapes follow the verified layout of ignorelist_remaining.py: one node per
  populated bucket, its links at node+0/node+4, the record's link slots pointing at
  it, and P at rec+0 staying zero so the splice target Q lands on the node itself.

## Oracle

`tools/emu/stpl_bucket_drain.py` runs FUN_0060eb70 natively in Unicorn against a
model that mirrors each block above; `--mutation-check` plants eight defects (the
+0x10 store, the stand-in argument, the mode test, the record stride, the count
bound, the splice write, the entry clears, the callback's argument source) and
requires each to be caught at the default count and at `--count 1`. A progress
guard stops the model once its dispatch counter passes n + 4, because a stuck walk
can otherwise spin without bound under a stride mutant. Checks game.exe only.

## Teardown: FUN_0060fd90

A hash-table sub-object teardown for the stpl.h family. Fastcall-style: ECX = the
object, plain RET (the stack is already balanced at entry), return value in EAX. The
sole caller found is FUN_00610aa0, which names.tsv maps into `stpl_hash_delete`'s chain
and calls twice, on obj+0x2c and on obj+4; no d2d counterpart exists yet, so the
reading below stays mechanical.

### The disassembly (0x60fd90..0x60fe21)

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
| 0x60fe21    | plain `RET`                                  | EAX holds the header's first link word address (obj+8)   |

At 0x60fde4, before the null test, `lea eax, [esi + 4]` loads EAX with the header's
first link-word address (obj+8); the `JZ` lands past the splice and the clears with EAX
untouched, so the null-link shape returns obj+8 too. No CRT or import-table call sits
anywhere on this path, so the harness runs it natively.

### What stands in for what

- `FUN_0060eb70` is a recording stand-in: stpl-bucket-drain.py verifies that walker
  against its own model, so this oracle claims only the boundary and the flag-1 argument.
- `FUN_0060f610` (the bucket-array free) is claimed by h-hasharrays.md's harness;
  here it records the argument obj+0x14 and leaves EAX alone.
- `FUN_0060e820` is verified by h-lists.py against encoded chains; its stand-in
  returns 0, and FUN_0060fd90 overwrites EAX with the header address at 0x60fde4
  before branching, so the stand-in's value does not reach the caller.

### The oracle

`tools/emu/stpl_table_teardown.py` runs FUN_0060fd90 natively in Unicorn against a
model that mirrors each block above, planting the two well-formed header states this
function can be shown — an empty terminator (`[obj+8]` = obj+8, `[obj+0xc]` = ~obj+8)
and a cleared header (both words 0) — plus per-call argument events. The first two
cases take one shape each whenever the count allows, so neither the null-link return
nor the splice is left to a random draw. The positive-link
branch of the splice needs a multi-link header that only real drain code produces; the
docstring notes it stays unreachable for hand-built shapes. `--mutation-check` plants
six defects (the descriptor store, the drain flag, both stand-in arguments, the
post-splice clears and the null-link skip) and requires each to be caught at the
default count and at `--count 1`. Checks game.exe only.
