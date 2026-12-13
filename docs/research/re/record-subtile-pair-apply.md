# FUN_00650aa0 — `record_subtile_pair_apply`

A record takes a subtile pair: its pattern is stamped, moved, cleared or lifted at
the pair, the dynamic pair is set and the record ends on its own spot. The function
spans 0x650aa0..0x650bd9 (316 bytes) and leaves through `ret 0xc`. XrefsTo for
0x650aa0 (measured 2026-12-13) finds one static call site, 0x650c41 inside
FUN_00650c20, which packs its own args 4 and 5 into the pair dword and hands its
arg3 over as arg1. cursor-units.md places this chain on the path where the client
moves a unit into another room (`FUN_00650c20` -> `FUN_00650aa0` -> `FUN_0064fb90`
-> `FUN_0064fad0`).

EAX carries the record. The stack arguments are arg1, a room pointer at [EBP+8], and
arg2 at [EBP+0xc], a packed pair whose low and high words are the two coordinates.
The result is 1.

## The disassembly (0x650aa0..0x650bd9)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x650aa6..0x650abb | EDX = [record+0x30], `TEST`/`JE`, `CMP dword[EDX],3`/`JNE`; AX = word[record+2], CX = word[record+6] | the arm pick: a null pointer or a first word other than 3 leaves the unit arm, and the two words of the record are its own subtile |
| 0x650abd..0x650ae5 | EDI = arg2, `TEST DI,DI`, the high half shifted and tested, then `CALL 0x64eba0` | the grid arm with a (0, 0) pair clears the pattern: `grid_clear_shape_bits` with ECX = word[record+6], EDX = word[record+2] and the stack [record+0x1c], the two words, [record+0x44], [record+0x4c] |
| 0x650ae7..0x650b0b | the same test with the pair nonzero, then `CALL 0x64eed0` | the grid arm stamps: `grid_stamp_pair_relay` with ECX = [record+0x1c], EDX = word[record+2], the stack word[record+6], arg1, the low word, the high word, [record+0x44], [record+0x4c] |
| 0x650b0d..0x650b34 | the unit arm's (0, 0) test, then `CALL 0x64ec10` | the pattern lift takes the same registers with [record+0x48] in place of the shape word |
| 0x650b36..0x650b5a | the unit arm's stamp, then `CALL 0x64efa0` | `unit_coll_move` with the same registers as the grid stamp and [record+0x48] as its shape word |
| 0x650b5a..0x650b62 | `CMP dword[record+0x1c],arg1`/`JE`, `OR dword[record+0x34],1` | bit 0 of the flags word is taken when the record's room pointer differs from arg1 |
| 0x650b66..0x650b88 | ECX = (high << 16) + 0x8000, EAX = (low << 16) + 0x8000, arg1 pushed, `CALL 0x64fb90` | the dynamic-pair setter chat.md documents, given the two shifted coordinates with arg1 on the stack; the high word is kept at [EBP−4] for the check below |
| 0x650b8d..0x650ba8 | `TEST DI,DI`, `CMP word[EBP+0xe],DI`/`JE` past it, then `CALL 0x463740` with arg1 in ECX, the low word in EDX and the high word on the stack | a pair that is not (0, 0) is put to the room test; a nonzero answer moves on |
| 0x650baa..0x650bc4 | `PUSH 0x4cc`, `CALL 0x408090`, the module-name word pushed, `CALL 0x408a60`, `ADD ESP,0xc`, `PUSH -1`, `CALL 0x681e09` | the assert trio: the id loader, the report helper and the fatal handler, after which the run carries on |
| 0x650bc9..0x650bd9 | `CALL 0x6507b0`, EAX = 1, `ret 0xc` | the record ends on its own spot (missiles.md) and one comes back |

The two arms differ only in the shape word they forward, +0x44 for the grid arm and
+0x48 for the unit arm; both take the bits word from +0x4c. FUN_0064ec10 reads its
first stack dword as the record and dispatches on the fifth through a jump table at
0x64ed00, so the +0x48 word is a shape index there too.

## The oracle

`tools/emu/record_subtile_pair_apply.py --exe game.exe [--count N] [--seed S] [--mutation-check]`.
The seven callees are hooked with their real stack cleanups (5, 5, 6, 6, 3, 1 and 0
dwords) and the three assert helpers with none, since FUN_00408090 and FUN_00408a60
leave their arguments for the caller's `add esp,0xc` and FUN_00681e09 is a plain
`ret`. Each hook records its name, registers and stack words and answers from the
case; the fatal handler is answered inertly so the follow-through stays visible.

The record is a 0x58-byte buffer filled with a fixed pattern, the touched words set
from the case, with guard blocks on both sides. A run compares the return word, the
call sequence in order, each record byte and the guards against a Python model of
the dispatch above.

Fourteen fixed shapes cover the arms: a grid stamp, a grid clear, a unit move, a
pattern lift, an arm word other than 3, the room pointer equal and unequal to arg1,
a rejected spot, a pair with only its low word, a pair with only its high word, the
flag bit already set, the flags clear, pair words that differ, shape and mask that
differ, and a rejection combined with a room change. A seeded sweep fills the
remaining cases up to --count (default 60).

Twelve mutants are claimed: the dispatch call dropped, the flag bit dropped, the
flag bit taken whatever the room pointer holds, the dynamic-pair call skipped, the
pair words passed unshifted, the pair words swapped, the room test skipped, the
pair treated as empty on its low word alone, a zero answer from the room test
accepted, the shape and mask words swapped between the arms, the ending call
dropped, and a zero result. `--mutation-check` prints the case that catches each one.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00650aa0` | `record_subtile_pair_apply` | EAX record, `ret 0xc`, one static call site (XrefsTo, 2026-12-13): the dword at +0x30 picks the grid arm (shape word +0x44) or the unit arm (shape word +0x48), a (0, 0) pair clears or lifts the pattern and any other pair stamps or moves it, bit 0 of +0x34 is taken when +0x1c differs from arg1, `FUN_0064fb90` sets the dynamic pair from the two shifted coordinates, a nonzero pair is put to `FUN_00463740` which raises the assert id 0x4cc when it answers zero, and `FUN_006507b0` ends the record on its own spot. 1 caller: FUN_00650c20 | no counterpart found in the tree |
