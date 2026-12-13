# item_prop_stat_fill — FUN_004e49c0, one item's property stats packed into a summary block

One function per row here; tables sorted by address. Verified with tools/emu/item_prop_stat_fill.py.

| address | name | what the disassembly shows |
|---|---|---|
| 0x004e49c0 | item_prop_stat_fill | zeroes a 0xa8-byte output block, then walks the entry table at 0x72cdd0 (16-byte stride, count word immediately before it at 0x72cdcc) and for each entry code that has a dispatch case pulls one stat through FUN_00625d00 — the thunk to the stat getter FUN_00625350 — storing it into a fixed slot; codes 0x15/0x16 re-query ids 0x17/0x18 when the answer is 0, and code 0x3b afterwards reads unit_stat_value(item, 0x146, 0) through FUN_00625480 into one extra slot; a tail sets one summary word to 1 for each of seven field pairs whose members are both > 0; RET 0x4 returns 1 |

## Signature and the tables

- One stack word: the item pointer that unit_stat_value receives (pushed last at 0x4e4ad8). EDI
  holds the object the stat getter queries. The sole call site (XrefsTo, checked 2026-12-12) is
  FUN_004e60a0 at 0x4e6213: `PUSH EBX` with the item in EBX and `LEA ESI,[EBP-0x1c0]` as the
  output block; EDI there comes from a FUN_006251f0 lookup the caller cached at [EBP-0x8]
  (MOV at 0x4e61a9). The same caller invokes item_prop_line_format (0x4e5e90) at 0x4e60e8.
- RET 0x4. EAX ends at 1: the first summary pair's two exits both run `MOV EAX,1` (0x4e4b5f /
  0x4e4b69) before any store, and nothing after it touches EAX until the RET at 0x4e4bd7. The
  count check `CMP [0x72cdcc],EBX / JLE` (0x4e49d7) lands on that same tail when the count word
  is not positive, so a zero count still returns 1 through the zeroed block.
- Entry table: records start at 0x72cdd0 with a 16-byte stride — the cursor local at [EBP-0x4]
  (seeded at 0x4e49e3) advances by `ADD dword ptr [EBP+0x8... -0x4],0x10` per record — and only
  each record's +0 dword is read (`MOV EAX,[EAX]` at 0x4e49f3). The count word sits immediately
  before the first record. Dispatch reads the entry code, drops it when it equals -1 (CMP/JZ at
  0x4e49f5) or lies outside `[v-0x11] <= 0x2a` (0x4e49fe..0x4e4a04), then jumps through a byte
  map at 0x4e4c1c into the pointer table at 0x4e4bdc. Ghidra's decompilation of the whole body
  resolves that indirection to a switch over the entry word with cases {0x11, 0x12, 0x15, 0x16,
  0x30..0x37 except 0x38, 0x39, 0x3a, 0x3b}; no other value — in-range or not — reaches a
  block.

## One record's pass (only when the code has a case)

- The blocks share one shape: `PUSH 0 / PUSH EAX(code) / PUSH EDI / CALL FUN_00625d00`, then a
  store of EAX into a slot of the block. FUN_00625d00 tail-jumps to the stat getter FUN_00625350,
  which answers with unit +0x5c's stat list (the same rows unit_stat_value walks).
- Slot map (output dwords): 0x11→7, 0x12→6, 0x15→0, 0x16→1, 0x30→24, 0x31→25, 0x32→18,
  0x33→19, 0x34→36, 0x35→37, 0x36→12, 0x37→13, 0x39→30, 0x3a→31, 0x3b→32.
- Codes 0x15 and 0x16 gate on a zero answer: the block at 0x4e4aec stores the raw result to slot
  0, `TEST EAX,EAX / JNZ` skips the re-query when it is nonzero, and the fall-through re-calls
  with id 0x17 (`PUSH EAX` on that path holds 0, then `PUSH 0x17 / PUSH EDI`) and stores the new
  answer over it. The sibling block at 0x4e4b08 does the same for code 0x16 with id 0x18 into
  slot 1.
- Code 0x3b's block (0x4e4ac9..0x4e4ae4) stores the stat into slot 32, then loads [EBP+8] into
  EDX and calls unit_stat_value(item, 0x146, 0) unconditionally — three pushes at 0x4e4ad1..ad8,
  RET 0xc — storing the answer into slot 33.

## Tail: seven summary pairs

At 0x4e4b53..0x4e4bd4 the block tests each field pair and stores the constant 1 into a summary
word when both members are > 0 (`CMP word,0 / JLE` twice per pair): slots (0,1)→4, (6,7)→10,
(12,13)→16, (18,19)→22, (24,25)→28, (30,31)→34, (36,37)→40. Byte offsets of the stores run from
+0x10 to +0xa0; the output block is 0xa8 bytes, so slot 41 stays untouched and nothing overlaps a
summary word.

## Zero fill at entry

0x4e49c5..0x4e49cd push 0xa8 / 0 / ESI and call the thunk at 0x681ef0 with `ADD ESP,0xc` right
after (0x4e49d4), so the callee pops nothing: dst=Esi buffer, val=0, n=0xa8.

## Oracle notes

- tools/emu/item_prop_stat_fill.py plants test entry codes and the count word at their real
  addresses so both fixed reads hit them; the zero-fill thunk, the stat getter and unit_stat_value
  run through stand-ins that record each call's wiring (unit pointer identity, id, layer) and
  answer from the case script. Two distinct pointers go in — EDI for the getter, the stack word
  for unit_stat_value — pinning each register role to what the disassembly uses.
- Shapes force each mutant: a zero-answer fallback pair, the caseless in-range code 0x38 riding
  along with handled codes, one planted record past the announced count, both slots of the first
  summary pair positive plus one lone member of another, codes 0x11/0x12 for the swapped-slot
  mutant, and a lone 0x3b case. Seven mutants are caught at --count 1 and at the default count.