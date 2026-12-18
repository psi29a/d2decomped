# FUN_00516a10 — `sound_node_chain_free`

ui-module-frontier.md:142 documents this call site: `sound_slot_free`
(`FUN_004b94e0`, EDI slot) runs "each listed callback (`d2d_unit_sound_list_call`),
`FUN_00516a10`" on its way to freeing the slot. XrefsTo on 2026-12-17 finds two
callers, and both pass an address: `sound_slot_free` at 0x4b9513 (`MOV ECX,EBX`
with EBX = `LEA [EDI+0x28]`, the head word of a list embedded in the slot) and
`FUN_004ba020` at 0x4ba631 (ECX = EBP-0x8, a stack local). The debug file string
at 0x6deb68 reads `.\Src\D2SoundUtil.cpp`, which also anchors the allocator twin:
`FUN_00516a70` debug-allocates an 8-byte node from the same string (line 0x120)
and zeroes its +4 word. So nodes are `{key@0, next@4}` linked through +4, and
collision.md:4301-4308 documents the `FUN_0040b380`/`FUN_0040b3c0` pair as this
debug allocator/free idiom.

## The disassembly (0x516a10..0x516a66)

| Address   | Instruction                        | Reading                                          |
|-----------|------------------------------------|--------------------------------------------------|
| 0x516a10  | `PUSH EDI` / `MOV EDI,ECX`         | EDI becomes the address of the head word          |
| 0x516a13  | `CMP [EDI],0` / `JZ 0x516a65`      | a zero head exits; this path also skips the `PUSH ESI` below, so both paths stay balanced |
| 0x516a18  | `PUSH ESI`                         | saved across the drain                             |
| 0x516a20  | `EAX=[EDI]; ESI=[EAX]`             | each round loads the current head, its key into ESI |
| 0x516a2c  | `CMP [ECX],ESI` (walk at +4)       | the value test compares against the head's own key, so it matches on the first compare — a vestigial search; EDX would record a predecessor |
| 0x516a3b  | `CMP EAX,ECX` → `[EDI]=[EAX+4]`    | the matched node at the head is unlinked: its +4 overwrites the head word |
| 0x516a44  | `TEST EDX` / write `[EDX+4]`       | back-link step, dead on this path because EDX stays 0 |
| 0x516a4e  | `PUSH 0` / `PUSH 0xf1`             | debug free's stack words: line 0xf1 then flag 0     |
| 0x516a55  | `MOV EDX,0x6deb68; CALL 0x40b3c0`  | debug free (ECX the node)                          |
| 0x516a5f  | `CMP [EDI],0` / `JNZ 0x516a20`     | drains until the head word reaches 0               |
| 0x516a64  | `POP ESI` / `POP EDI` / `RET`      | plain RET; EAX is whatever the last debug free leaves |

Net behaviour: given a node-chain head, the function frees each node through the
debug free — node in ECX, `.\Src\D2SoundUtil.cpp` in EDX, stack words line 0xf1
then 0 — unlinking it from the chain first, and clears the head word as it goes;
a zero head is a no-op.

## The oracle

`tools/emu/sound_node_chain_free.py` hooks `FUN_0040b3c0` (two stack words),
logs each free with its node pointer, file string, line and extra word, and
scripts chains of 0..3 nodes in a fake arena. For each case it checks the free
log against the model round by round, the cleared head word, the post-call ESP
and the incoming ESI/EDI sentinels; random padding brings the total to the
requested `--count` (at least the fixed set's size). Six planted defects — one
node only, reversed order,
the tail unfreed, swapped stack words, a wrong file pointer and a junk free for
an empty chain — each diverge on a fixed case and are caught at the default
count and at `--count 1`. Checks game.exe only; d2d has no counterpart yet.