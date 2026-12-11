# FUN_00413f30 — `delta_block_mix`

TODO.md (T371) counts 1 caller and no internal calls, and XrefsTo for 0x413f30 on 2026-12-10
finds a single unconditional call: FUN_00414150 at 0x4141bd. That caller lowercases a..z, maps
'/' to '\\', copies at most 0x3ff characters into a frame buffer, NUL-terminates it and hashes the
result through this function with 0 as the stack word; FUN_00414150 itself has two callers,
FUN_00432080 and FUN_0043e860 (edit-box text handlers). Nothing downstream of the digest is
recorded, so the name describes the mechanics rather than a purpose.

Params: ECX = a byte buffer, EDX = the byte count, [EBP+8] = an accumulator seed. The frame stores
the count at two locals and restores ESP from EBP on the way out.

## The disassembly (0x413f30..0x414114)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x413f36..0x413f4c | `CMP EDX,0xc` … `MOV ESI,[EBP+8]`, `MOV EDI,0x9e3779b9`, count into `[EBP-8]`/`[EBP-4]`, `MOV EBX,EDI`; `JC 0x41403b` | the prologue: seed into ESI, delta into EDI and EBX; counts below 12 skip the group loop |
| 0x413f52..0x413f5f | `MOV EAX,0xaaaaaaab`, `MUL EDX`, `SHR EDX,3` | the group count is `(count*0xaaaaaaab)>>32 >> 3` = floor(count/12) |
| 0x413f60..0x413fa1 | two shift-add chains: bytes 7,6,5 then `+EDX(b4+old EDI)` into EDI; bytes b,a,9 then `+ESI(old ESI)` into ESI | the group rebuilds a big-endian word from each half and folds the running words in before the final shift |
| 0x413fa4..0x413fc0 | shift-add chain over bytes 3..0 into EAX | builder 3: the plain big-endian word of the first four group bytes |
| 0x413fc2..0x413ffb | SUB/XOR lattice with shifts 13, 8, 13, then `ADD EAX,EBX` feeding the previous round's feedback; subtract and XOR again (shifts 12, 16); `[EBP-4] -= 0xc` | the mixing chain; `MOV EBX,EAX` does not appear here yet — the running words stay in ESI/EDI and the accumulator rides on EAX |
| 0x413fff..0x414029 | second half of the lattice (shifts 5, 3), then `SUB EDI,ESI` / `MOV EBX,EAX` at 0x414017; `SHL EAX,0xa` XOR into EDI; final two SUB/XORs (shift 15) | the feedback step: EAX is copied into EBX here, so the next round's `ADD EAX,EBX` chains onto this group; the loop exits with ESI = s6 and EDI = D |
| 0x41402b..0x414032 | `ADD ECX,0xc`, `SUB [EBP+8],1`, `JNZ` back to the group head at 0x413f60 | groups run exactly floor(count/12) times |
| 0x414038..0x414048 | `MOV EDX,[EBP-8]`, `EAX = [EBP-4]-1`, `ADD ESI,EDX`; `CMP EAX,0xa` / `JA 0x4140ab`; `JMP [EAX*4+0x414118]` | the tail adds the byte count to ESI on both paths, then indexes an 11-entry table with the remainder minus one; a zero remainder (wrap) jumps straight to the final round |
| 0x41404f..0x4140a9 | MOVZX/SHL/ADD groups: byte 10 into ESI (<<24), 9 (<<16), 8 (<<8); bytes 7..4 into EDI (<<24, <<16, <<8, bare); bytes 3..0 into EBX (<<24, <<16, <<8, bare) | entry r runs each statement from byte r down, so a byte j is folded exactly when the remainder holds an offset-j byte; high offsets are more significant within each group |
| 0x4140ab..0x41410c | three mix rounds over EBX/ESI/EDI (shifts 13, 8, 13 / 12, 16, 5 / accumulator from ESI with shifts 3, 10), ending `SHR EDI,0xf` + `XOR EAX,EDI` | the final round runs whether or not the ladder did; EAX is the return value |
| 0x414118..0x414144 | the table (DumpBytes): entries 0..10 land at 0x4140a6, 0x41409d, 0x414094, 0x41408b, 0x414085, 0x41407c, 0x414073, 0x41406a, 0x414061, 0x414058, 0x41404f | each entry targets one statement inside a single linear fall-through ladder |

The digest therefore chains group state through an `x += a` feedback each round and finishes with
a fixed three-round mix whose answer is `EAX ^ (d>>15)`. Counts below 12 run no groups; counts
with no leftover bytes still add the count to ESI and run the final round over the prologue state
or the last group's state.

## The oracle

`tools/emu/delta_block_mix.py --exe game.exe [--mutation-check] [--count N]`. The function calls
nothing, so the harness runs it directly: the input bytes are written to a zero-filled allocation,
`m.call` passes the seed as the single stack word with ECX/EDX set, and EAX comes back. Fifteen
hand shapes cover both remainders of interest and both loop outcomes (0, 1, 2, 5, 8, 11, 12, 13,
14, 23, 24, 25, 36, 37, 48); a seeded sweep fills up to --count (default 32). Buffers are zero-
padded past the logical count so mutant reads stay in mapped memory. The Python model is a literal
instruction-by-instruction transcription with each write masked to 32 bits; a mismatch between the
model and the real EAX fails the case.

Mutants claimed: swapped shifts on the top two ladder bytes, the X state not fed back between
groups, one extra group when bytes remain, the tail adding the group count instead of the byte
count, and the block-round shift taken as 13 where the disasm shows 12. Each is caught against
the real run on the default sweep; `--mutation-check` prints which case catches it.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00413f30` | `delta_block_mix` | call-free 12-byte block mixer keyed by 0x9e3779b9: ECX buffer, EDX count, one stack word seed; group loop (floor(count/12) groups from count*0xaaaaaaab) rebuilds three big-endian words per 12 bytes and mixes them through an XOR/shift lattice with the EAX result fed back into EBX each round; leftover bytes fold in through the 11-entry table at 0x414118 into one fall-through ladder (byte j folded when idx >= j); a final three-round mix runs on both paths and returns EAX; caller FUN_00414150 hashes normalized edit-box text. tools/emu/delta_block_mix.py | no counterpart found in the tree |