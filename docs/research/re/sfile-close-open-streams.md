# FUN_0041a990 — `sfile_close_open_streams`

SFILE.CPP's close of the audio streams an open file handle holds. One stack word
a0, the `.?AUFILEREC@@` handle record of storm-file.md's file-record table, with
`RET 4`; it answers 1 and clears the handle's busy word at `+0x134`. XrefsTo on
`0x41a990` measured 2026-12-19 returns two calls: `00515e5f -> 0041a990` in
`d2d_sample_close_stream` at `00515e40` (names.tsv's `sample_close_stream`,
src-frontier.md:209) and `0041b2fe -> 0041a990` inside `sfile_open_wave_stream`
(FUN_0041B280), which closes a busy handle through it before opening anything new
(sfile-open-wave-stream.md). Its four internal calls are the store-into-slot
helper `FUN_00415950`, the queued-request cancel `FUN_0041a300`, the stream
destructor `FUN_004199a0` (audio-stream-dtor.md) and the Storm free `FUN_00412650`.

## The disassembly (0x41a990..0x41aa74)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x41a990..0x41a9ab | `PUSH EBP` / `MOV EBP,ESP` / `PUSH 0x779068` / `CALL [0x6cc218]` / `MOV ECX,[EBP+0x8]` / `LEA EAX,[EBP+0x8]` / `CALL FUN_00415950` / `TEST EAX,EAX` / `JNZ 0x41a9be` | the SFile critical section is taken and the handle re-stored into its own stack slot; `FUN_00415950` is `MOV [EAX],ECX; MOV EAX,1; RET` (storm-file.md:53), so the zero-answer branch below stays dead in stock |
| 0x41a9ad..0x41a9bb | `PUSH 0x779068` / `CALL [0x6cc214]` / `XOR EAX,EAX` / `POP EBP` / `RET 0x4` | the unreachable failure path: release the lock and answer 0 |
| 0x41a9be..0x41a9ca | `PUSH ESI` / `MOV ESI,[0x70838c]` / `PUSH EDI` / `XOR EDI,EDI` / `CMP ESI,EDI` / `JLE 0x41aa58` | the caller's ESI and EDI are saved — the exit restores both pushed values; the walk seeds from `0x70838c`, the audio-streams head of storm-file.md's list table; a seed reading signed-zero-or-negative ends the call with no stream touched |
| 0x41a9d0..0x41a9de | `PUSH EBX` (once, on entry to a non-empty walk) / `MOV EAX,[ESI+0x4]` / `XOR EBX,EBX` / `CMP EAX,EDI` / `SETLE BL` / `SUB EBX,0x1` / `AND EBX,EAX` | top of the loop: C = `[rec+4]` is taken before the match is processed; EBX becomes C while C reads signed-positive and 0 on zero or negative — the next link and the end-of-walk value in one word. The same `SETLE`/`AND` encoding as `FUN_00419b90`'s next read |
| 0x41a9e0..0x41a9e6 | `MOV EAX,[ESI+0x8]` / `CMP EAX,[EBP+0x8]` / `JNZ 0x41aa4d` | the match: a record whose file word at `+0x8` equals a0 is this handle's stream; any other record only steps the walk |
| 0x41a9e8..0x41a9fe | `MOV ECX,[0x77902c]` / null and zero gates / `CMP EAX,[ESI+0x3c]` / `JNZ` / `MOV [ECX+0x28],EDI` | the running request (the worker's in-flight slot, storm-file.md:249) gives up its buffer reference: when it is non-null and its `+0x28` is non-zero and equals the record's buffer object word at `+0x3c`, that word clears to 0 |
| 0x41aa01..0x41aa06 | `MOV ECX,[ESI+0x3c]` / `PUSH ECX` / `PUSH EDI` / `CALL FUN_0041a300` | the queued-request cancel: `FUN_0041a300(0, [rec+0x3c])`, both words on the stack (its prologue reads `[EBP+8]`/`[EBP+0xc]`; frontier-ring.md:214 documents the same call shape). A zero buffer word is passed as-is; the answer is unused |
| 0x41aa0b..0x41aa2f | `MOV EDX,[ESI]` / null gate `JZ 0x41aa32` / sign branch on `[ESI+0x4]`: `NOT ECX` or `ECX = ESI + C - [EDX+4]` / `MOV [ECX],EDX` / reloads / `MOV [EDX+0x4],EAX` / pair cleared | the shared unlink idiom (storm-file.md's request-release section): with a null P the whole splice including the clears is skipped; otherwise the slot is ~C on a negative C, else rec + C - [P+4]; the slot takes P, `[P+4]` takes C re-read from the record after the slot write, and the record's pair clears |
| 0x41aa32..0x41aa36 | `ADD dword ptr [ESI+0x4c],-0x1` / `JNZ 0x41aa4d` | the stream's reference count drops; a non-zero result only steps the walk (a count of 0 wraps to `0xffffffff` and keeps the record) |
| 0x41aa38..0x41aa48 | `MOV ECX,ESI` / `CALL FUN_004199a0` / `PUSH EDI` / `PUSH -0x1` / `PUSH 0x6cc824` / `PUSH ESI` / `CALL FUN_00412650` | at zero the destructor runs on the record and SMemFree frees it; the four stack words arrive as (record, tag `delete`, -1, 0) |
| 0x41aa4d..0x41aa57 | `CMP EBX,EDI` / `MOV ESI,EBX` / `JNZ 0x41a9d1` / `POP EBX` | the walk step to the next link taken at the top; when it reads zero the loop ends and the saved EBX pops |
| 0x41aa58..0x41aa74 | `MOV ECX,[EBP+0x8]` / `PUSH 0x779068` / `MOV [ECX+0x134],EDI` / `CALL [0x6cc214]` / `POP EDI` / `MOV EAX,0x1` / `POP ESI` / `POP EBP` / `RET 0x4` | the exit on both paths: the busy word clears to 0 (the caller re-arms it when a new stream opens), the lock leaves, EAX is 1 and ECX ends at a0; EDI/ESI come back as they went in and ESP lands on `machine.call`'s argument-area top |

There is no SEH frame or security cookie in this function. `sample_close_stream`
tests its sample and stream pointers before calling; `sfile_open_wave_stream` does
not null-check the handle: it reads `[EDI+0x134]` before calling this routine, so
a null handle faults there, before this function runs. A null a0 passed directly
would fault on the low page at the exit clear `[a0+0x134]` instead of answering 0.

## What the oracle covers

```sh
cd tools/emu
.venv/bin/python sfile_close_open_streams.py --exe /path/to/game.exe --mutation-check
```

The oracle runs game.exe's own code for the walk, the slot arithmetic and the
count drops, with the three callees replaced by scripted stubs — `FUN_0041a300`
records its two stack words (nstack 2 because the callee does `RET 8`), the
destructor records ECX and SMemFree records its four stack words — while the two
lock import slots (`0x6cc218`, `0x6cc214`) are replaced with recorders. Each case
plants a handle block, an optional request block at `0x77902c`'s target and a
chain of stream records in scratch heap: mid-shaped records carry the next
record's address as C with `[P+4]` back-computed so the formula path lands on
their own W word, tail-shaped records carry ~W. Seven fixed shapes cover an empty
list, a single tail free, two matches in a chain (formula unlink then destructor),
a running request whose buffer reference clears, a zero-P match that only drops
counts, a non-matching record ahead of a match beside a closed gate, and two
matches surviving their counts; 13 planted model defects are each caught by the
run above. The caller registers (EBX, EDI, ESI) are planted and must come back,
ECX must end at a0 and the busy word must clear to zero.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041a990` | `sfile_close_open_streams` | (stack a0 = the `.?AUFILEREC@@` handle; `ret 4`): under the SFile lock it walks the audio-streams list at `0x70838c`, taking each record's next link C from `[+4]` before processing; a match on `[+8] == a0` cancels queued requests through `FUN_0041a300(0, [+0x3c])`, clears a matching running-request buffer word (`0x77902c`, `+0x28`), unlinks the record when `[+0]` is non-null (slot ~C on negative C, else rec + C - [P+4]; the slot takes P, `[P+4]` takes C, the pair clears), drops `[+0x4c]` and at 0 runs `FUN_004199a0` then SMemFree (tag `delete`, -1, 0); the busy word `[+0x134]` of the handle clears after the walk and the answer is 1. Callers `sample_close_stream` (`00515e40`) and `sfile_open_wave_stream` (`0041b280`) | no counterpart found in the tree |