# FUN_006b38a0 — `locked_surface_row_copy`

The staging copy helper of the DirectDraw driver family: two objects arrive in
ECX (the destination) and EDX (the source) plus a fragment count at `[EBP+8]`,
and the function ends in `RET 4`. The six call sites `XrefsTo 0x6b38a0`
measured on 2026-12-19 are one in each of FUN_006b5d40 (d3d_sprite_texture, at
006b6142), the debug font FUN_006b72a0 (006b7455, pushing 0x10), FUN_006b9bd0
(006b9bef and 006b9c02, two consecutive calls each pushing 0x40), the bind
helpers FUN_006bb870 (006bb996) and FUN_006bba00 (006bbb25); video-drivers.md
lines 527/551/596/626 describe each as the alternative to a direct `+0x14`
texture copy, taken when a bit of DAT_0x96f3a8 meets the constant at
0x6ce290. Its callees are the CRT memset (0x681ef0), the real memmove
(0x6829c0) and the shared error reporter FUN_006b20e0, which d3d_error_log's
names.tsv row documents for other codes; here the reporter's result is not
read. No d2d counterpart exists yet, so the reading below stays mechanical.

## The disassembly (0x6b38a0..0x6b39aa)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x6b38a0..0x6b38bd | prologue, `SUB ESP,0x108`, EDX into EBX and ECX into ESI, both saved at `[EBP-8]`/`[EBP-4]` | the two objects are parked in the frame for the unlocks regardless of what the locks answer |
| 0x6b38c0..0x6b38cf | word `0x7c` written at `[EBP-0x8C]`, memset(`[EBP-0x88]`, 0, 0x78), caller pops the three words | the source descriptor: a size word above a 0x78-byte buffer that starts zeroed |
| 0x6b38d1..0x6b38e5 | `ECX=[source]`, slot `+0x64` loaded from it, five stack words (obj, 0, &desc, 0x21, 0) pushed, call | the source locks itself through its table; the callee pops the five words and writes a fragment size at desc+0x10 and the data pointer at desc+0x24 |
| 0x6b38e7..0x6b38f7 | nonzero answer: EDX takes it, `ECX=0x6fb14c` ("Failed to lock source surface", game-strings.tsv line 4585), FUN_006b20e0, jump past the destination block and its `POP EDI` | a failed source lock reports and skips straight to the two unlocks; the reporter's answer is not read |
| 0x6b391a..0x6b3942 | same shape against `[EBP-0x108]` for the destination, message 0x6fb130 ("Failed to lock dest surface", line 4584), jump to the `POP EDI` | the destination locks second and reports its own message on failure |
| 0x6b3944..0x6b395d | sizes read from both desc+0x10 words, `CMP`, carry branch, min stored at `[EBP-0xC]`, destination size at `[EBP-0x10]` | the copy length is the unsigned minimum of the two fragment sizes |
| 0x6b3960..0x6b3980 | count from `[EBP+8]`; while it runs out: memmove(dst=dest data pointer, src=source data pointer, min), then dest advances by its own size and source by its own | each iteration copies one minimum-size fragment between the two locked buffers; a zero count jumps past the loop |
| 0x6b3982..0x6b39a8 | both objects reloaded, slot `+0x80` called with (obj, 0), source first then destination, epilogue pops and `RET 4` | each object is released even when its lock failed; EAX answers the destination's unlock result — the last call of each path — ECX keeps the address read from the source's `+0x80` word and EDX the pointer at the destination object's word zero |

Three facts pin the model. First, the two gates are independent: a failed
source lock leaves the destination untouched (its descriptor region keeps the
frame's previous words) while a failed destination lock runs after both memsets
and its own slot call, and each path still performs both unlocks, so the trace
shape distinguishes the two failures. Second, the copy advances the destination
by the destination's fragment size and the source by the source's — with the
minimum as the length this only agrees when the sizes are equal, and the oracle
carries fixed cases with unequal sizes on each side to hold that apart. Third,
the answer register comes from the last unlock call, not from any lock: under
the oracle's stubs EAX ends on the destination's scripted result while ECX and
EDX keep the slot address and the object word read on the way out.

## The oracle

`tools/emu/locked_surface_row_copy.py` replays the function under Unicorn with
two fake objects whose word zero points at one shared table holding a lock stub
and an unlock stub, so the handler names each object from its argument; the CRT
memset is hooked with the stack shape its callers pop, FUN_006b20e0 records the
message pointer and the code it was handed, and the memmove runs for real over
planted byte patterns, which turns the copy loop into a readback comparison of
both data areas. Six fixed cases cover both gates' outcomes, a zero count and
unequal fragment sizes in either order; `--count` adds random draws of the same
pools. Each run compares the exact call log, both descriptor frame images
(header word, zeroed buffer, written fields), the two saved object words at
`[EBP-4]`/`[EBP-8]`, both data areas and the final registers against an
instruction-level transcription. Ten planted model defects (a wrong copy length,
swapped pointer advances, a turned-around direction, an off-by-one count, a loop
that ignores its zero gate, an unwritten header word, a skipped memset, swapped
unlock order, unlocks missed after a destination failure and the EAX answer
taken from the source instead of the destination) are each caught by that run at
the default count and at `--count 1`.

The lock-failure strings are shared with nothing else in this range: the
smack floor tile path reports through the same FUN_006b20e0 but with its own
messages (video-drivers.md line 573). This page covers only the copy helper and
its two callers' gates; the sprite texture cache itself is documented at
`d3d_sprite_texture.py`.