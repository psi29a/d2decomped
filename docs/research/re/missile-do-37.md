# FUN_005b0aa0 — `missile_do_37`

One of the Missiles.txt srvDoFunc handlers: game-calls.tsv holds a data reference from 0x73c7fc
into the server-do table at 0x73c768 (entry 37, entry n sits at base + n×4), and no call site
exists — the table dispatches to it, so XrefsTo stays empty. Siblings follow the same shape
(missile_do_36 above it, missile_frame_ring_relocate below), and each tails into FUN_005ae1f0.

## The disassembly (0x5b0aa0..0x5b0bb4)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x5b0aa2 / 0x5b0aa9 | `MOV ESI,EDX`, `TEST`, `JZ` | a fastcall context in ECX (kept in EBX) and the holder in EDX; a null holder answers 2 (0x5b0ad7) |
| 0x5b0aab..0x5b0acd | signed +4, count at [DAT_00744304+0xb6c], `IMUL` 0x1a4, base at +0xb64 | the holder's id selects a row; negative ids, ids at or past the count and a zero row answer 2 without calling anything else |
| 0x5b0ad8 / 0x5b0add | `CMP word[entry+0x18],0`, `JLE` | block A fires only when its field word is positive (signed) |
| 0x5b0adf..0x5b0ae8 | `CALL FUN_0064a3b0(holder)`, compare vs [entry+0x38] | the live velocity-difference accessor (word[+0xe]−word[+0x10] of holder[+0x14]) must equal the row's compare dword or the block skips |
| 0x5b0aec..0x5b0b0c | FUN_0045ae20/df0, the sign-extended field word, live FUN_0064a210/64a280 | four values collected on the stack: kind accessors over the holder, the gated field word, then d and e from the holder's sub-record |
| 0x5b0b11 / 0x5b0b1a | `CALL FUN_00552fd0(ECX,EDX)`, then `CALL FUN_0056ede0` | the fastcall pair answers a value that becomes the second argument of FUN_0056ede0, which takes the five leftover stack slots as its remaining parameters (its RET 0x14 pops exactly those, so nothing leaks between blocks) |
| 0x5b0b1f / 0x5b0b66 | the same pair of gates for +0x1a/+0x3c and +0x1c/+0x40 | blocks B and C mirror block A on the next two field/compare pairs, with the sign-extended word pushed after a `MOVSX ECX` in both (raw bytes checked) |
| 0x5b0bad..0x5b0bb4 | three POPs, then `JMP FUN_005ae1f0` | a tail call into the do-1 handler with the same pair; its answer is the return |

Stack note for a port: each fired block pushes eight dwords and consumes exactly eight — the
three accessor calls clean one argument each and FUN_0056ede0 takes the other five as fastcall
tail parameters. The order inside the five differs from the natural reading only in that the
gated field word arrives third (e, d, field, b, a from the top).

## The oracle

`tools/emu/missile_do_37.py` runs each case against the real code and compares the outcome with
a log of each hook call in order. Cases build a holder (type word 3, an id into a prepared
table block and a sub-record at +0x14 with known words), point DAT_00744304 at a fresh block and
preset what FUN_00552fd0, FUN_0056ede0 and the tail handler answer. The velocity-difference and
the two record accessors run for real over the holder; the two kind accessors are hooked with
controlled answers so blocks can tell them apart from the field words. Modes cover a null holder,
a negative id, an over-range id, a zero row, the three blocks firing, no block firing (guards
plus the tail only) and a mixed run where block B misses its compare and block C's field word is
negative so it skips. Mutants `tail_returns_2`, `block_c_field_ignored`,
`first_block_gates_all` and `stack_slot_order_swap` plant a fixed 2 from the tail, an unsigned
read of the field words, a cascade where the first block gates the rest and swapped e/d slots in
the five-tuple; each is caught when a generated case shows the mutant's expectation disagreeing
with the real run.