# FUN_005153c0 — `sample_buffer_init`

The per-sample DirectSound initialiser: EAX a 0x60 sample block, one stack
word of flags, `RET 0x4`. sound.md:270 already names its product — "the
sample's 3D buffer is the IDirectSound3DBuffer (IID ... at 0x6de3d0) that
FUN_005153c0's QueryInterface keeps at sample +0xc" — and src-frontier.md:196
describes `sample_create` as "initialis[ing] it through FUN_005153c0 with the
flags on the stack". `XrefsTo 0x5153c0` on 2026-12-19 lists two callers, both
read the same day: `sample_create` (FUN_00515530) pushes its flags word in EBX
and passes the freshly allocated and zeroed sample in EAX at 0x51557b, and
`sample_reset` (FUN_00516140) re-pushes the sample's own +0x34 word at 0x5161b1
after freeing its old data — so a reset replays this entry over the same block.
No data reference reaches it, and no other call site exists.

## The disassembly (0x5153c0..0x51552a)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x5153c0..0x5153df | `MOV ESI,[EBP+8]`; `AND ESI,1`; `SETNZ DL`; `ADD EDX,1`; `LEA ECX,[EBP-0x18]`; `CALL 0x516720` | the flags word feeds `sound_format_fill` (frontier-ring.md:294) with EDX = 1 + (flags bit 0), filling a 20-byte format blob at [EBP−0x18]; EAX (the sample) is saved to EDI |
| 0x5153e4..0x515404 | `NEG ESI`; `SBB ESI,ESI`; `AND ESI,0x20000`; `ADD ESI,0x20000` | the location word: 0x40000 when bit 0 is set (the two-channel case), 0x20000 otherwise; EBX keeps it |
| 0x51540a..0x515431 | `MOV EAX,[0x881804]`; mask to 0/-1; `AND EAX,0x8000`; `ADD EAX,0xa0`; `JZ`/`OR 0x14` vs `OR 0x40` | the block word at [EBP−0x28]: 0xa0 base, +0x8000 when DAT_00881804 — the word `sample_create` stores its payload in — is nonzero, then OR 0x14 with flags bit 1 else 0x40 |
| 0x515420..0x51543a | five dwords at [EBP−0x2c] | the create block: (0x14, that word, the location word, 0, &blob) — the same shape sfile-open-wave-stream.md:29 documents for its request block |
| 0x51543d..0x51544f | `CALL 0x513b50`; `PUSH 0`; `PUSH EDI`; `PUSH EDX`; `PUSH EAX`; `MOV EAX,[ECX+0xc]`; `CALL EAX` | the create: DAT_00881768's object, its vtable slot +0xc called with `(object, block, sample output, 0)` (pushed in reverse: 0, EDI, EDX, EAX); a negative HRESULT (`JL`) skips to the failure return |
| 0x515455..0x51546d | `TEST ESI,ESI`/`JZ tail`; `[0x6de3d0]` QueryInterface | with flags bit 1 the new buffer takes a QueryInterface for the record at 0x6de3d0 writing sample+0xc (the IDirectSound3DBuffer of sound.md:270) |
| 0x515473..0x515485 | release through `[vtbl+8]`; `XOR EAX,EAX`; `RET 4` | a refused QueryInterface releases the new buffer and answers 0 |
| 0x51548c..0x5154a6 | `CALL 0x513b70`/`JZ tail`; `[0x6de410]` QueryInterface into [EDI+0x10] | DAT_00881770 gates only this second half: when nonzero the first result object takes a second QueryInterface writing sample+0x10 |
| 0x5154b3..0x5154d4 | `CALL 0x513b90`; `CMP EAX,1`; record 0x6de470 vs push 1 + 0x6de490; `[vtbl+0x14]` with (obj, record, 1, &[EBP−4]) | the property call on that second object: mode from DAT_00881774 picks record 0x6de490 at mode 1 else 0x6de470 (the two records `sample_set_pan` uses for properties 1 and 5/4, src-frontier.md:205) |
| 0x5154d2..0x5154e8 | `JL 0x5154e0`; `AND EAX,3`/`CMP AL,3`/`JZ tail`; release pair | the out word must carry both low bits; a negative result or a bad word releases the second object then the new buffer and answers 0 |
| 0x515506..0x515526 | `[EDI+4]←EBX`; `SHR EBX,1`→`[EDI+8]`; `[EDI+34]←flags`; `[EDI+30]←−1`; EAX 1 | the success tail stores the location word and its half at +4/+8, the untouched flags dword at +0x34 and −1 at +0x30, answering 1 |

Three facts pin the model. First, each HRESULT test in the chain is signed
(`JL`/`JGE`), so a create or QueryInterface result of 0 passes while 0x80000001
refuses. Second, DAT_00881770 gates only the second QueryInterface: with bit 1
set and a successful create the first QueryInterface runs even when that global
is zero, and the tail then answers 1 over a sample+0xc left holding the result.
Third, the two release paths differ in what they let go: a refused first or
second QueryInterface releases only the new buffer, while a refused property
call or an out word without both bits releases the second object through its
own vtable +8 first and the new buffer after it.

## The oracle

`tools/emu/sample_buffer_init.py` replays the entry under Unicorn over four
fake COM objects registered in `machine.slots`: DAT_00881768 takes a manager
whose slot +0xc logs (object, block, sample output, zero) and writes the new
buffer pointer into the sample; the created buffer carries stubs for the first
QueryInterface (+0) and Release (+8); the record objects carry the second
QueryInterface, the property call (+0x14) writing a scripted out word, and its
own Release. `sound_format_fill` and the three getters (0x513b50 / 0x513b70 /
0x513b90) run for real over primed globals, so the block word, the location
word and the blob contents come out of game.exe's own code. Each case compares
EAX, the ordered call log with frame pointers read as EBP offsets, and the 0x60
sample block after the call. Twelve fixed cases cover both no-chain shapes, the
whole chain under both modes, the create refusing, the DAT_00881770 gate, each
of the three failure steps, a bad out word and a high flags word riding to
+0x34; random draws extend to the default count of 60. Sixteen planted model
defects are each caught at the default count and at `--count 1` (2026-12-19):
the location word flipped, the OR term swapped, DAT_00881804 ignored, zero read
as a failure, the failure paths answering one, the DAT_00881770 gate dropped,
each negative QueryInterface or property result run on past, the two record
pointers swapped, the out-word test relaxed to either bit, the release pair
reordered, the flags word stored masked, and each tail store skipped.