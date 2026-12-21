# FUN_00476ea0 — `palshift_init`

The PalShift.cpp boot initializer: no arguments, plain `RET`, and the only call
site `XrefsTo 0x476ea0` measured on 2026-12-19 is `game_boot_init`'s boot
sequence at `0044e2b9`. Its two allocations carry the source tag at `0x6d6f68`
(`.\GAME\PalShift.cpp`, game-strings.tsv line 802) with line words 0x63 and
0x52, the same tag its family uses; `palshift_free` (names.tsv) releases the
three globals this function fills. The row count comes from `[tables+0xa80]`,
the MonStats row count of the data-tables object at `[0x744304]` that
collision.md line 1839 documents. Its four callees are file_open
(FUN_00516e46), the line-tagged allocator (FUN_0040b380, celcmp.md line 212),
file_read_error_name (FUN_00516f85) and file_close (FUN_00516e84); the CRT
memset at 0x681ef0 runs real. No d2d counterpart exists yet, so the reading
below stays mechanical.

## The disassembly (0x476ea0..0x476fa2)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x476ea0..0x476eac | prologue, `SUB ESP,8`, `MOV EAX,[0x744304]`, two frame locals at `[EBP-4]`/`[EBP-8]` | the data-tables pointer is loaded and eight bytes of frame are reserved for the two file-open out words |
| 0x476eac..0x476ec4 | `MOV ESI,[EAX+0xa80]`, ×3 `ADD ESI,ESI`, `PUSH 0`/`PUSH 0x63`, `MOV EDX,0x6d6f68`, `MOV ECX,ESI`, `CALL 0x40b380` | the row count times eight becomes the allocation size; the allocator runs with the tag string in EDX and the line word 0x63 plus a zero on the stack (`RET 8`) |
| 0x476ec9..0x476ed5 | `MOV EDI,EAX`, push (size, 0, ptr), `MOV [0x7b9578],EDI`, `CALL 0x681ef0` | the answer becomes DAT_0x7b9578's class index table and is zeroed by the real CRT memset through three stack words the caller pops afterwards |
| 0x476eda..0x476ef8 | count reloaded into ECX, `TEST`/`JLE`, then `MOV [EDI+EAX*8],EAX` while EAX is below it | a signed gate skips a count of zero or less; each entry's low dword takes its own index and the high word keeps what the memset left |
| 0x476efa..0x476f11 | `PUSH 1`, `LEA EDX,[EBP-4]`/`PUSH EDX`, `MOV EDX,0x6d6fa0`, `XOR ECX,ECX`, `MOV [0x7b957c],0`, `CALL 0x516e46` | Block B opens "Data\Global\Monsters\RandTransforms.dat" with the out word at `[EBP-4]` and mode 1; the list head DAT_0x7b957c is cleared before the call |
| 0x476f16..0x476f3d | nonzero answer: `MOV EDX,[EBP-4]`, read 0x1e00 into DAT_0x7b9580 (FUN_00516f85), close (FUN_00516e84), `MOV [0x7bb380],1`; a zero answer skips the three steps | the open's word is read into the static buffer and the loaded flag DAT_0x7bb380 takes 1 only on this path, and a zero answer skips the three steps |
| 0x476f42..0x476f66 | `PUSH 1`, `LEA EAX,[EBP-8]`/`PUSH EAX`, `MOV EDX,0x6d6f7c`, `XOR ECX,ECX`, `CALL 0x516e46`, then the same allocation shape at line word 0x52 with size 0x100 | Block C opens "Data\Global\Monsters\GreenBlood.dat" with the out word at `[EBP-8]`; a zero answer jumps to the epilogue |
| 0x476f6b..0x476f98 | nonzero: `MOV ESI,EAX`, `MOV [0x7bb384],ESI`, memset(ESI, 0, 0x100), read the open's word into ESI, close | GreenBlood's block becomes DAT_0x7bb384 and its contents land in it |
| 0x476f9d..0x476fa2 | `POP EDI`/`POP ESI`, `MOV ESP,EBP`, `POP EBP`, `RET` | the epilogue restores the two saved registers and answers; ECX, EDX and EAX keep whatever the last executed block left |

Three facts pin the model. First, the entry loop's gate is signed: a count word
of zero or less skips it while still allocating and storing, so an empty table
is a legitimate shape and the oracle covers it with a fixed case at 0 rows.
Second, each open's out word is read back later as the handle argument of
read and close through EDX; on a failed open nothing reads it, so the flag and
the block slots keep their previous values — which is why the planted sentinels
matter to the comparison. Third, at the `RET` ECX is 0 on each path (both open
setups clear it), EDX ends on the last handle or, when GreenBlood's open fails,
on its own path pointer left by 0x476f48, and EAX holds whatever the last
callee the path ran returned — under the oracle's stubs, the close constant.

## The oracle

`tools/emu/palshift_init.py` replays the function under Unicorn with a fake
data-tables object behind 0x744304 (its count word at +0xa80) and the four
callees hooked with the stack shapes their real epilogues consume (open and
read two words, close none); the allocator hands out pre-assigned buffers
filled with a stale word pattern so a dropped memset shows up as a word
mismatch. Six fixed cases cover the four open-gate combinations, a zero-row
table and wider tables; `--count` adds random draws of the same pools. Each
case compares the exact call log, each planted word including each global's
before/after, both frame out slots, the entry table itself and the final
registers against an instruction-level transcription. Ten planted model defects
(a stuck-zero or doubled index write, a dropped memset, an unconditional flag,
a missed list-head clear, wrong read sizes, a wrong allocation line word, a
missed block store, a zero-answering close, a swapped tag pointer) are each
caught by the run at the default count and at `--count 1`.

The per-class loader `palshift_dat_open` (FUN_00477170, palshift-dat-open.md)
is a different function with its own oracle; this page covers only the boot-time
initializer and nothing it loads later.