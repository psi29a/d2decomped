# FUN_00412080 — `storm_block_grow`

One block of a Storm heap grows in place to hold a larger record. The function spans
0x412080..0x4121cb (331 bytes) and leaves through `ret 0xc`. XrefsTo for 0x412080
(measured 2026-12-13) finds one static call site, 0x412f70 inside FUN_00412f30: that
caller first asks `record_extents` (0x411b90) for the block's extents and takes the
0x412080 arm when the extent it was handed exceeds the first value record_extents
wrote, and the equal-or-below case goes to `storm_chunk_record` (0x4121d0).

EAX carries the heap handle and is copied to EBX. The stack arguments are the block
(record) at [EBP+8], the spare at [EBP+0xc] and the count at [EBP+0x10]. The result is
1 on success and 0 on each refusal.

## The disassembly (0x412080..0x4121cb)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x41208b..0x41209c | two stack pointers pushed (&[EBP−4] pad, &[EBP−8] aligned size), ECX = count, EDX = &[EBP−0xc], ESI = &[EBP−0x14], `call 0x4119b0` | `count_to_aligned` sizes the request: the first flag dword, the second flag dword, the aligned size and the pad |
| 0x4120a1..0x4120b4 | EDI = the aligned size, `CMP EDI,0xffff`/`JA`, `CMP dword[EBP−0xc],0`/`JNE` | a size past 0xFFFF or the first flag refuses; the 0xFFFF test is unreachable in practice, since count ≤ 0xFE87 keeps the aligned size at or below 0xFE98 |
| 0x4120ba..0x4120cb | EDX = word[R], `CMP EDI,EDX`/`JA`; otherwise EDX = word − aligned, EDI += EDX, [EBP−4] += EDX, jump to the tail | the block already holds the request: the difference joins the pad, EDI keeps the block's own word and no chain is touched |
| 0x4120d0..0x4120e2 | EAX = aligned − word (the gap), EDI = R + aligned stored at [EBP−0xc], EDI = 0 (accumulator), ECX = R + word | the new end is the record past the aligned size; the walk starts at the first block after the record, which sits at R + word |
| 0x4120e4..0x4120ff | `CMP ECX,[EBX+0x20]`/`JE`, `TEST byte[ECX+3],2`/`JE`, size word into the accumulator, ECX += size, `CMP EDI,EAX`/`JB` | the walk: the handle's sentinel at +0x20 ends it, an occupied block (bit 1 clear) refuses, and it stops once the accumulator reaches the gap |
| 0x412101..0x412114 | `CMP EDI,EAX`/`MOV ECX,EDI`/`JA`, `MOV ECX,EAX`, EDX = word + ECX stored at [EBP−0x10], `CMP EDX,0xffff`/`JA` | the merged size uses the larger of the accumulator and the gap; a merge past 0xFFFF refuses |
| 0x41211a..0x412146 | `CMP EDI,EAX`/`JAE`; else the span (new end − handle) against [EBX+0x2c], then against [EBX+0x30] with `JA`, `call 0x411bd0`, `[EBX+0x20] = new end` | a walk that fell short of the gap has to widen the heap: past the low water mark at +0x2c the span is capped by +0x30 and FUN_00411bd0 must return nonzero, after which the handle's end word moves to the new end |
| 0x412149..0x412155 | word[R] = merged, &[EBP−4] pushed, EDI = &[EBP−8], ECX = R, `call 0x411c70` | `chunk_relocate` (ret 4) takes the merged block and writes back an offset and a pad |
| 0x41215a..0x412163 | EDI = [EBP−8], word[R] = EDI | the block's word ends up as the offset chunk_relocate left |
| 0x412166..0x41217f | `CMP EAX,[EBX+0x20]`/`JE`, `AND byte[EAX+3],0xef`, `TEST byte[EAX+3],2`/`JE`, `[EBX+0x24]` decremented when nonzero | the new end loses bit 4 when it differs from the handle's end word, and a free block there drops the free count at +0x24 by one |
| 0x412182..0x412184 | EAX = handle, `call 0x411dc0` | `storm_free_run_coalesce` rebuilds the free lists |
| 0x412189..0x4121a4 | CL = byte[R+3] `AND 0xfe`, `CMP dword[EBP−0x14],0`/`SETNE AL`/`OR CL,AL`, EDX = pad, ESI = the offset, EAX = R, handle pushed, `call 0x411a50` | `record_init` (ret 4) rewrites the record header; the flag byte rides in CL while the upper 24 bits of ECX keep whatever the walk left there |
| 0x4121a9..0x4121bd | [EBX+0x18] += count − spare, EAX = 1, `ret 0xc`; 0x4121c0 is the shared refusal with EAX = 0 | the handle's total grows by the extent minus the spare |

## The oracle

`tools/emu/storm_block_grow.py --exe game.exe [--count N] [--seed S] [--mutation-check]`.
`count_to_aligned` runs for real with the two globals at 0x776cbc and 0x7784c4 set per case,
while FUN_00411bd0, FUN_00411c70, FUN_00411a50 and FUN_00411dc0 are hooked, since each of
them has an oracle of its own; this oracle claims the caller. The rig lays a 0x18000 region
buffer with the block header at offset 0, the chain starting at the block's own word, and 0x5E
poison elsewhere, plus a 0x60 handle with the total, the end word, the free count, the low water
mark and the maximum, and guard blocks on both sides.

Each run compares the return value, the recorded call sequence (block pointer, the merged word
the relocate sees, the offset and pad slots, the flags byte, the size and the handle), the region
bytes and the handle bytes against a Python model of the walk above, and checks the guards.

Fifteen fixed shapes cover the arms: a plain absorb; a block that already fits; a walk that runs
out of free blocks; a refused grow; a span past the low water mark; a span past the maximum; an
occupied block in the chain; a merged size past 0xFFFF; the sentinel already at the walk start;
a zero free count; the second flag set; the first flag set; a relocate that moves the offset and
the pad; the sentinel mid chain; and a two-byte block whose chain overlaps its own header. A
seeded sweep fills the remaining cases up to --count (default 60).

Thirteen mutants are claimed: the pad dropped from record_init, bit 0 of the flag byte kept, the
free count kept, the handle's end word not stored, the total delta signed the wrong way, the
word left at the merged value after the relocate, the gap off by one, the grow skipped, the free
bit ignored, the coalesce dropped, the relocate dropped, the pad shrunk by one, and the maximum
check dropped. `--mutation-check` prints the case that catches each one.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00412080` | `storm_block_grow` | EAX heap handle, `ret 0xc`, one static call site (XrefsTo, 2026-12-13): `count_to_aligned` sizes the request, the block's word is compared with the aligned size, free blocks after the record are summed until the accumulator reaches the gap, the merged size (the larger of the accumulator and the gap) is capped at 0xFFFF, a short walk widens the heap through FUN_00411bd0 within the +0x2c/+0x30 bounds and moves the handle's end word, `chunk_relocate` rewrites the block word and the pad, bit 4 clears at the new end, a free block there drops the free count, `storm_free_run_coalesce` runs, `record_init` rewrites the header and [handle+0x18] grows by the extent minus the spare. 1 caller: FUN_00412f30 | no counterpart found in the tree |
