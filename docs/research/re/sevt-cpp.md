# SEVT.CPP small functions

Small `SOURCE/SEVT.CPP` functions (`game-srcfiles.tsv`; `build/gaps/functions.tsv`)
in the 0x426xxx-0x430xxx range, read from the disassembly of game.exe 1.14d
(SHA-256 `631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`).  d2d has no counterpart of any of them.  The oracle is
`tools/emu/sevt_small.py`; it runs game.exe's own code (no MPQs, no files):

```sh
cd tools/emu && .venv/bin/python sevt_small.py --exe /path/to/game.exe --mutation-check
```

It checks the executable hash, requires EIP at the return sentinel and the
stack popped by the function's `ret` size, and runs each function over 1000
cases of random values plus a few fixed edge cases, then plants mutants in the
model of each function and requires each of them to be caught.  The names are
descriptive, chosen by the agent that traced them, not game symbols.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00426ae0` | `sevt_arg_or_ecx4` | stdcall `ret 0x4`: one stack argument and a register in ECX; returns the argument when it is non-zero, else ECX + 4 (`MOV EAX,[EBP+0x8]`; `TEST EAX,EAX`; `JNE` over `LEA EAX,[ECX+0x4]`). No callers in the image (XrefsTo: 0) | no counterpart |
| `FUN_00426bb0` | `sevt_read_pos` | stdcall `ret 0x4`: one stack argument and a register in ECX; let base be the argument when it is non-zero, else ECX + 4; returns the dword at `base + 4` when it is positive as a signed value, else 0 (`SETLE CL; SUB ECX,1; AND EAX,ECX`). No callers in the image (XrefsTo: 0) | no counterpart |
| `FUN_00426cf0` | `sevt_list_compact` | one argument in ECX (a Storm intrusive-list object); the head is at `+8`, each node keeps its previous link at `+0` and its offset at `+4`. Walks the list: for each node whose previous link is non-zero it computes a target (`off + (node - elem[4])` when `off` is non-negative (signed), else `~off`), writes the previous link into the target, sets `elem[4] = off`, and zeroes the node's two link fields; a non-positive head returns unchanged, and a zero previous link loops back to the head read without changing anything (the function never returns in that case). Two call sites: `0x426d33` inside `FUN_00426d30` and `0x6cb385` (global `0x7088e8`) (sevt-cpp.md) | no counterpart |
| `FUN_00426d30` | `sevt_list_compact_relink` | No arguments, no frame, no return value: the list object pointer is in ECX. Calls `FUN_00426cf0(ECX)` (the list-compact walk, which the oracle hooks because it does not return on a live list whose stores miss `obj + 8`), then reloads ESI from `[obj + 4]` (the previous link); when that link is zero it returns unchanged, else it computes a target (`[obj + 8] + (obj + 4) - [esi + 4]` when `[obj + 8]` is non-negative (signed), else `~[obj + 8]`), writes the previous link at that target, writes `[obj + 8]` into `[esi + 4]`, and zeroes `[obj + 4]` and `[obj + 8]`. EAX at the `RET` is `obj + 4` (the `LEA`), whatever the callee returned. No callers in the image (XrefsTo: 0) | no counterpart |
| `FUN_0042e600` | `sevt_word_store` | stdcall `ret 0x4`: one stack argument and a pointer in ECX; stores the low 16 bits of the argument into `*ECX` (`MOV CX,word ptr [EBP+0x8]`; `MOV word ptr [EAX],CX`). The return value is not set. No callers in the image (XrefsTo: 0) | no counterpart |
| `FUN_0042e650` | `sevt_table_store` | stdcall `ret 0x4`: one stack argument (the destination pointer) and a source word at `*ECX`; when that word is below 0x100, stores the table word at `0x730578 + 2 * word` into `*arg`, otherwise stores the source word itself (`CMP AX,0x100; JAE`; `MOVZX EAX,AX` / `MOVZX ECX,[EAX*2+0x730578]`; `MOV EAX,[EBP+0x8]`; `MOV word ptr [EAX],CX`). No callers in the image (XrefsTo: 0) | no counterpart |
| `FUN_0042fa20` | `sevt_connect_aborted_set` | No arguments, no frame, no lock: `MOV dword ptr [0x0077932c],0; RET`; zeroes the global that `FUN_0042fa30` reads. One call site: `0x43bfb0` inside `FUN_0043bf60` | no counterpart |
| `FUN_0042fa30` | `sevt_connect_aborted_get` | No arguments, no frame, no lock: `MOV EAX,[0x0077932c]; RET`; returns the dword at `0x77932c`. Two call sites: `0x43b85f` (the `ret 4` routine at `0x43b850`, which tests the result with `TEST EAX,EAX; JNE`) and `0x43c053` (inside `FUN_0043bf60`) | no counterpart |
| `FUN_004303e0` | `sevt_is_cr_lf` | stdcall `ret 0x4`: one stack argument read as a 16-bit word (`MOV AX,[EBP+0x8]`); returns 1 when it is 0x0d or 0x0a (`CMP AX,0xd; JE`; `CMP AX,0xa; JE`; the targets do `MOV AL,1`), else `XOR AL,AL`. Only AL is written, so the rest of EAX is not defined by the function. No callers in the image (XrefsTo: 0) | no counterpart |
| `FUN_00430840` | `sevt_pick_sorceress` | stdcall `ret 0x4`: one stack argument (the record), a pointer. `MOV EAX,[EBP+0x8]; MOV ECX,[EAX+0xc]; PUSH 0x140b; PUSH 0xfaa; MOV EDX,0x1; CALL 0x4307a0; MOV EAX,1`. Passes the class index 1, the record's `+0xc` field in ECX, the name id 0xfaa and the description id 0x140b to `FUN_004307a0`, then returns 1. Its 38 bytes differ from `FUN_00430920`'s in five byte positions: one byte of each pushed id, one byte of the EDX immediate, and two bytes of the `CALL`'s relative offset. No call sites; the address is the callback dword (+0x28) of the 0x30-byte char-create control records at `0x70af60` and `0x70aff0` (char-create-table.md) | no counterpart |
| `FUN_00430870` | `sevt_pick_amazon` | stdcall `ret 0x4`, the same shape with the class index 0 (`XOR EDX,EDX`, so 35 bytes) and the ids 0xfab (name) and 0x1408 (description). No call sites; the address is the callback dword (+0x28) of the 0x30-byte char-create control records at `0x70aed0` and `0x70b050` (char-create-table.md) | no counterpart |
| `FUN_00430920` | `sevt_pick_necromancer` | stdcall `ret 0x4`, the same shape as `FUN_00430840` with the class index 2, the name id 0xfa9 and the description id 0x1409. No call sites; the address is the callback dword (+0x28) of the 0x30-byte char-create control records at `0x70af00` and `0x70afc0` (char-create-table.md) | no counterpart |
| `FUN_00430950` | `sevt_pick_barbarian` | stdcall `ret 0x4`, the same shape with the class index 4, the name id 0xfa7 and the description id 0x140a. No call sites; the address is the callback dword (+0x28) of the 0x30-byte char-create control record at `0x70af30` (char-create-table.md) | no counterpart |
| `FUN_00430980` | `sevt_pick_paladin` | stdcall `ret 0x4`, the same shape with the class index 3, the name id 0xfa8 and the description id 0x140c. No call sites; the address is the callback dword (+0x28) of the 0x30-byte char-create control records at `0x70af90` and `0x70b020` (char-create-table.md) | no counterpart |

## `FUN_00426ae0` (`sevt_arg_or_ecx4`)

Eight instructions: `PUSH EBP; MOV EBP,ESP; MOV EAX,[EBP+0x8]; TEST EAX,EAX;
JNE 0x426aed; LEA EAX,[ECX+0x4]; POP EBP; RET 0x4`.  If the first stack
argument is non-zero it is returned unchanged; otherwise ECX + 4 is returned.
No side effects.  No callers in the image (XrefsTo: 0).

The oracle runs it with a random argument and a random ECX and compares EAX with
`arg if arg != 0 else ecx + 4`.  A random 32-bit argument is rarely zero,
so a few fixed cases (argument 0 with several ECX values, argument 1) come
first; they are what make the `always_arg`, `always_ecx4`, `wrong_offset` and
`wrong_test` mutants catchable.

## `FUN_00426bb0` (`sevt_read_pos`)

Fourteen instructions: `PUSH EBP; MOV EBP,ESP; MOV EAX,[EBP+0x8]; TEST EAX,EAX;
JNE 0x426bbd; LEA EAX,[ECX+0x4]; MOV EAX,[EAX+0x4]; XOR ECX,ECX; TEST EAX,EAX;
SETLE CL; SUB ECX,1; AND EAX,ECX; POP EBP; RET 0x4`.  The first stack argument is
the base when it is non-zero, else the base is ECX + 4.  The dword at `base + 4`
is read into EAX.  `SETLE CL` sets CL to 1 when that value is less than or equal
to zero (signed) and to 0 otherwise; `SUB ECX,1` then gives 0 or 0xffffffff, and
`AND EAX,ECX` keeps the value when it is positive and gives 0 otherwise.  So the
result is the signed value clamped to non-negative (zero stays zero).  No side
effects.  No callers in the image (XrefsTo: 0).

The oracle builds two heap buffers, runs both base paths (a non-zero argument
that points at the first buffer, and a zero argument with ECX + 4 pointing at the
second), and writes random words at `base + 4` and random guard words at
`base + 0`.  The fixed cases (positive, zero, 0x7fffffff and the negative values
0x80000000, 0xdeadbeef and 0xffffffff, each on both paths and in the value that
path reads) are what make the `wrong_offset`, `no_pos`, `wrong_base` and
`always_zero` mutants catchable.

## `FUN_00426cf0` (`sevt_list_compact`)

Twenty-six instructions: `PUSH ESI; PUSH EDI; MOV EAX,[ECX+8]; TEST EAX,EAX;
JLE 0x426d2a; MOV EDI,[EAX]; TEST EDI,EDI; JZ 0x426cf2; MOV ESI,[EAX+4];
TEST ESI,ESI; JGE 0x426d0a; NOT ESI; JMP 0x426d11; MOV EDX,EAX; SUB EDX,[EDI+4];
ADD ESI,EDX; MOV [ESI],EDI; MOV EDX,[EAX]; MOV ESI,[EAX+4]; MOV [EDX+4],ESI;
MOV [EAX],0; MOV [EAX+4],0; JMP 0x426cf2; POP EDI; POP ESI; RET`.  The argument
is in ECX (a Storm intrusive-list object); the head is at `+8`.  Each node keeps
its previous link at `+0` and its offset at `+4`.  The walk reads the head (`node`); when
it is non-positive (signed) the function returns.  Otherwise it reads the node's
previous link; when that is zero it loops back (the head is unchanged, so a live
list with a zero previous link loops).  Otherwise it reads the node's offset and
computes a target: `offset + (node - elem[4])` when the offset is
non-negative (signed), else `~offset` (`node` is the head pointer, `elem` the previous
link).  It then writes the previous link into the target, sets `elem[4] = offset`,
and zeroes the node's two link fields, and loops back.  The walk re-reads `obj+8` each pass and never writes it
directly, so a live list loops unless one of its stores lands on `obj+8` through
an alias (for example `elem = obj+4` with offset `~elem`: the negative arm then
writes the offset through `[elem+4]`, the next head read is negative and the
function returns).  The oracle's buffers are disjoint, so its live lists loop;
it budgets exactly one iteration and
compares the four writes, plus the two returning shapes (head zero, head
signed-negative) and the zero-link shape (an endless loop, stopped only by the
budget).  Two call sites: `0x426d33` inside
`FUN_00426d30` (which then re-links the element at `obj+4` using `obj+8` as the
offset and clears both) and `0x6cb385` (global `0x7088e8`).  d2d has no port of
this SEVT.CPP helper.

The oracle (`tools/emu/sevt_list_compact.py`) pins the computed target to a
pre-allocated buffer by construction and checks the four writes (target,
`elem[4]`, and the node's two link fields) plus the two returning shapes and
the zero-link shape.
Each live case pre-allocates a target buffer and chooses the inputs so the
computed target is exactly that buffer, keeping each read mapped.  Three fixed
live cases put the offset at 0, 1 and 0x7fffffff, the non-negative side of the
`JGE`; the random live cases cover both sides.  The planted mutants
(`no_subadd`, `no_not`, `zero_not` (JG for JGE, caught only by the zero
offset), `wrong_base`) flip the branch or the base and are caught.

## `FUN_00426d30` (`sevt_list_compact_relink`)

Twenty-three instructions: `PUSH ESI; MOV ESI,ECX; CALL 0x426cf0; LEA EAX,[ESI+0x4];
MOV ESI,[EAX]; TEST ESI,ESI; JZ 0x426d6a; MOV EDX,[EAX+0x4]; TEST EDX,EDX;
JGE 0x426d4c; NOT EDX; JMP 0x426d53; MOV ECX,EAX; SUB ECX,[ESI+0x4]; ADD EDX,ECX;
MOV [EDX],ESI; MOV ECX,[EAX]; MOV EDX,[EAX+0x4]; MOV [ECX+0x4],EDX; MOV [EAX],0;
MOV [EAX+0x4],0; POP ESI; RET`.  The list object pointer is in ECX.  The function
calls the list-compact walk `FUN_00426cf0(ECX)`, then reloads ESI from `[obj+4]`
(the previous link).  When that link is zero it jumps to the epilogue and returns
without touching the object.  Otherwise it computes a target: `[obj+8] + (obj+4) -
[esi+4]` when `[obj+8]` is non-negative (signed), else `~[obj+8]` (`NOT EDX`).  It
writes the previous link into the target, then writes `[obj+8]` into
`[esi+4]`, and zeroes both `[obj+4]` and `[obj+8]`.  EAX at the `RET` is `obj+4`
(the `LEA`), whatever the callee returned.  No callers in the image (XrefsTo: 0).

The oracle (`tools/emu/sevt_small.py`) hooks the walk `FUN_00426cf0` because it
does not return on a live list whose stores miss `obj+8`: the hook logs the object pointer it is called with
and answers a random value the function drops.  Each case builds a fresh heap
object with a previous link at `+4` and a head at `+8`, and picks the link's `+4`
(or the negative head) so the target lands in a scratch page the case maps at
0x10000000; a planted defect that moves the target reads a page mapped on demand.
The case compares six observables with the model: EAX, the logged call, the two
object fields, the dword at the target (the previous link), and the dword at
`[link + 4]` (the old head).  The fixed cases take the head boundaries 0, 1 and
0x7fffffff on the non-negative (signed) arm and the complement of a scratch address on
the signed-negative arm, each with a zero previous link and with a non-zero one;
the random cases draw one of the two arms the same way.  Seven planted mutants
are caught: `always_zero` (zeroes the fields on the zero-link arm too),
`store_skipped` (the target keeps its old value), `wrong_sign` (the arm is
inverted), `no_not` (the negative arm forgets `NOT`), `old_head_not_stored`
(`[link + 4]` keeps its old value), `fields_not_zeroed` (the fields are kept) and
`sign_threshold` (`JGE` read as a test on the sign bit becoming a test for
non-zero).

## `FUN_0042e600` (`sevt_word_store`)

Seven instructions: `PUSH EBP; MOV EBP,ESP; MOV EAX,ECX; MOV CX,word ptr
[EBP+0x8]; MOV word ptr [EAX],CX; POP EBP; RET 0x4`.  The pointer is in ECX and
the value is the first stack argument, read as a 16-bit word.  Only the low
16 bits are stored; the two bytes after the word are not written.  No callers
in the image (XrefsTo: 0).

The oracle gives it a fresh heap word and a random 32-bit argument and checks
that the word equals the low 16 bits of the argument.  A second heap word is the
decoy, so a model that stores to the wrong pointer is caught.

## `FUN_0042e650` (`sevt_table_store`)

The low path is `PUSH EBP; MOV EBP,ESP; MOVZX EAX,word ptr [ECX];
CMP AX,0x100; JAE 0x42e671; MOVZX EAX,AX; MOVZX ECX,word ptr
[EAX*2+0x730578]`, then `MOV EAX,dword ptr [EBP+0x8]; MOV word ptr
[EAX],CX; POP EBP; RET 0x4`; the high path at `0x42e671` is `MOVZX ECX,AX`
followed by the same store.  The source word is loaded from `*ECX`; the first stack argument is the
destination pointer.  When the source word is below 0x100 it indexes the
256-word table at `0x730578` (two bytes per entry) and the table word is
stored at `*arg`; otherwise the source word itself is stored.  Only the low 16
bits of the destination are written; the two bytes after the word are not
written.  No callers in the image (XrefsTo: 0).

The oracle writes the input word at a fresh heap word pointed to by ECX and
passes a fresh destination pointer on the stack, with a decoy word beside the
output.  The destination dword is primed with a nonzero upper-word sentinel,
and the oracle checks the whole dword: the low word equals `table[word]` when
`word < 0x100` else `word`, and the next two bytes are unchanged.  The fixed
cases (0, 1, 97, 122, 255 for the low path and 256, 300, 65535 for the high
path) are what make the `wrong_ptr`, `no_table`, `high_path_zero`,
`always_zero` and `wide_store` mutants catchable.

## `FUN_0042fa20` (`sevt_connect_aborted_set`)

Two instructions: `MOV dword ptr [0x0077932c],0` then `RET`.  No arguments, no
frame, no lock.  Whatever the dword held, it is zero after the call.  The one
call site is `0x43bfb0`, inside `FUN_0043bf60` (which also calls the connecting
box `FUN_00437550`, `frontend-mainmenus.md`).  As for the getter above, the
meaning of the flag was not traced, so the name is the agent's reading.

The oracle writes a fresh random value to the global and checks that the call
leaves it zero.  Its decoy is `0x7792f8`, so a model that zeroes another dword
instead is caught.

## `FUN_0042fa30` (`sevt_connect_aborted_get`)

Two instructions: `MOV EAX,[0x0077932c]` then `RET`.  No arguments, no frame,
no lock.  It returns whatever dword `0x77932c` holds at call time, so the read
is live: a value written before the call shows up in EAX.

What was checked in the disassembly: there are two call sites.  One is
`0x43b85f`, in the `ret 4` routine that starts at `0x43b850` (it has no entry
in `game-functions.tsv`); it tests the result with `TEST EAX,EAX; JNE`.  The
other is `0x43c053`, inside `FUN_0043bf60`.  The global `0x77932c` is also
touched elsewhere: `FUN_0042fa20` and `FUN_00433810` (`0x43381c`, with EBX = 0)
write zero, `FUN_00435180` (`0x43520a`) writes 1, and the code at `0x4338a9` (in
`FUN_00433810`) and at `0x43040f` (in the routine at `0x430400`) compare it.  What the
flag means was not traced, so the name `sevt_connect_aborted_get` is the
agent's reading, not a proven one.

The oracle writes a fresh random value to the global and checks that the getter
returns exactly that value.  Its decoy is `0x7792f8`, another dword that
SEVT.CPP code writes, so a model that reads the wrong global is caught.

## `FUN_004303e0` (`sevt_is_cr_lf`)

Thirteen instructions: `PUSH EBP; MOV EBP,ESP; MOV AX,word ptr [EBP+0x8];
CMP AX,0xd; JE 0x4303f9; CMP AX,0xa; JE 0x4303f9; XOR AL,AL; POP EBP; RET 0x4`,
and at `0x4303f9` `MOV AL,1; POP EBP; RET 0x4`.  The first stack argument is read
as a 16-bit word.  The function writes only AL (1 for CR or LF, 0 otherwise);
AH is whatever `MOV AX` loaded, that is the input's bits 8..15, and bits
16..31 of EAX are left as they were on entry.  A caller that wants a boolean
reads AL.  No callers in the image (XrefsTo: 0).

The oracle compares AL and AH (EAX bits 0..15) with the model, and checks that
bits 16..31 of EAX are unchanged from the value the harness put there (a random
value per case).  The fixed cases (0x0d, 0x0a and their neighbours, with and
without high bits) are what make the `wrong_cr`, `wrong_lf`, `always_one` and
`always_zero` mutants catchable, since those constants are rare in random
words.

## `FUN_00430840`, `FUN_00430870`, `FUN_00430920`, `FUN_00430950`, `FUN_00430980` (the class picks)

`FUN_00430840`, `FUN_00430920`, `FUN_00430950` and `FUN_00430980` (the
nonzero classes): eleven instructions, 38 bytes each, and the same eleven in
the same order: `PUSH EBP; MOV EBP,ESP; MOV EAX,[EBP+0x8]; MOV ECX,[EAX+0xc]; PUSH desc_id;
PUSH name_id; MOV EDX, class; CALL 0x4307a0; MOV EAX,1; POP EBP; RET 0x4`.  The
stack argument is a record pointer; the dword at its `+0xc` goes to the callee in
ECX, the class index goes in EDX, and the two TBL ids are pushed as the callee's
two stack arguments (the description id first, so it is the higher one on the
stack).  Each function then sets EAX to 1 and returns, dropping whatever the
callee returned.  The Amazon's `FUN_00430870` is below the table.

The four differ in three constants.  Byte for byte, `FUN_00430920`,
`FUN_00430950` and `FUN_00430980` differ from `FUN_00430840` in five of the 38
byte positions: one byte of the first `PUSH` immediate (+0x0a), one byte of the
second (+0x0f), one byte of the `MOV EDX` immediate (+0x14), and two bytes of
the `CALL`'s relative offset (+0x19, +0x1a).  The `CALL` target is `0x4307a0`
in each; the relative offset changes because the functions sit at different
addresses.

| Function | Class in EDX | Name id | Description id |
|---|---|---|---|
| `FUN_00430840` | 1 | 0xfaa | 0x140b |
| `FUN_00430870` | 0 | 0xfab | 0x1408 |
| `FUN_00430920` | 2 | 0xfa9 | 0x1409 |
| `FUN_00430950` | 4 | 0xfa7 | 0x140a |
| `FUN_00430980` | 3 | 0xfa8 | 0x140c |

`FUN_00430870`, the Amazon (records `0x70aed0` and `0x70b050`), is the fifth: class 0 goes in
EDX as `XOR EDX,EDX` (two bytes, not `MOV EDX,imm32`'s five), so it is 35
bytes and otherwise the same eleven instructions.

The callee `FUN_004307a0` (151 bytes, `ret 0x8`) is the character-creation
class pick of `char-create-table.md` "The class under the mouse": it runs only
while `0x70cb80` is -1, writes two text-box records, and stores the class index
at `0x708d0c`.  The class index and the two ids above match the pairs that doc
lists for the Sorceress (0xfaa / 0x140b), the Necromancer (0xfa9 / 0x1409),
the Barbarian (0xfa7 / 0x140a) and the Paladin (0xfa8 / 0x140c), so the four
names are that doc's class names with `sevt_pick_` in front.

The oracle hooks `0x4307a0` and logs the four arguments it receives, then checks
the wrapper's EAX.  The hook answers a random value per case, which the wrapper
discards.  Its fixed cases put a value at the record's `+0xc`, 0 there, and the
values of the guard dwords the oracle writes at `+0`, `+4` and `+8`; a random
dword is rarely 0, so the zero case is what the `wrong_field` mutant needs.
Five mutants are planted per function (`wrong_field`, `wrong_name_id`,
`wrong_desc_id`, `wrong_class`, `always_one`) and each one is caught.
