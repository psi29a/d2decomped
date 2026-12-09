# FUN_0058f9b0 — `quest_record_byte_clear`

The instruction-level twin of [stack-arg3-byte-zeroed.md](stack-arg3-byte-zeroed.md)
(FUN_00586c40): the same 15 bytes — store one zero byte at the third stack
argument and return that pointer with its low byte cleared. The copy traced here
differs by provenance only:

## Reach

`XrefsTo 0x58f9b0` finds a single stored pointer: `0058fa6f -> 0058f9b0 [DATA] in
FUN_0058fa20`, the quest-record constructor that also stores FUN_0058f8f0 (T251,
`quest_npc_intro_block_send`) at record +0xa0. So this one runs as a per-record
callback of the Act 5 quest-0x24 descriptor row, where its third stack argument —
a pointer supplied by whoever fires the callback — gets cleared byte-wise. Which
code invokes the stored callbacks with which arguments lives outside these two
functions; the observable behaviour is what T249 already pinned and this oracle
re-runs against this address.

## The disassembly (0x58f9b0..0x58f9bc)

Byte-for-byte the shape documented in stack-arg3-byte-zeroed.md: `mov eax,
[ebp+0x10]`, `mov byte ptr [eax],0`, `xor al,al`, `ret 0xc`. The first two stack
arguments are ignored; EAX at return is `(ptr & 0xFFFFFF00)`.

## The oracle

`tools/emu/quest_record_byte_clear.py` is the T249 harness with the address
swapped: guard / buffer / guard span, junk in the first two arguments, fixed and
random slot offsets into both guards. Mutants `return_zero`, `return_raw_pointer`
and `no_write` stand against the store and the return mask; each is caught at the
default count and at `--count 1`.