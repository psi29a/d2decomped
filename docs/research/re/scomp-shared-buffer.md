# FUN_0041e440 — `scomp_shared_buffer`

The SCOMP.CPP block the Storm compress helpers work in. The family around it in
names.tsv is `0041e000 scomp_explode_work_buffer`, the forwarders `0041e340
storm_unpack_forward`, `0041e3a0 storm_wordcopy_forward_1`, `0041e400
storm_wordcopy_forward_2` and `0041ea20 storm_dispatch_forward` (which forwards to
`FUN_0041e720`). XrefsTo on 0x41e440 gives the two calls at 0x41e62d in
`FUN_0041e570` and 0x41e816 in `FUN_0041e720` (measured 2026-12-13), and each of
those passes the address of a local as the answer word.

## The disassembly (0x41e440..0x41e50d)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x41e440..0x41e449 | `PUSH ESI` / `PUSH EDI` / `PUSH 0x779214` / `MOV ESI,EAX` / `CALL dword ptr [0x6cc218]` | the section at 0x779214 taken, EAX the size kept in ESI |
| 0x41e44f..0x41e45e | `CALL dword ptr [0x6cc20c]` / `MOV EDI,EAX` / `MOV EAX,[0x77920c]` / `TEST EAX,EAX` / `JNZ 0x41e4db` | `GetCurrentThreadId` into EDI, then the shared block read; a block present jumps to 0x41e4db |
| 0x41e460..0x41e477 | `PUSH EAX` / `PUSH 0x620` / `PUSH 0x6cfeec` / `PUSH ESI` / `MOV dword ptr [0x779208],ESI` / `CALL FUN_00413020` / `MOV [0x77920c],EAX` | the fresh block: `SMemAlloc(size, ".\SOURCE\SCOMP.CPP", 0x620, 0)`, the size recorded at 0x779208 first, the block stored at 0x77920c |
| 0x41e47c..0x41e48c | `MOV dword ptr [0x779210],0x0` / `CMP dword ptr [0x779208],ESI` / `JNC 0x41e4bd` | the holder word cleared, then the recorded size against the request; the fresh path jumps on, since it recorded the request a moment ago |
| 0x41e48e..0x41e4b8 | `PUSH 0x0` / `PUSH 0x62f` / `PUSH 0x6cfeec` / `PUSH EAX` / `CALL FUN_00412650` / `PUSH 0x0` / `PUSH 0x631` / `PUSH 0x6cfeec` / `PUSH ESI` / `MOV dword ptr [0x779208],ESI` / `CALL FUN_00413020` / `MOV [0x77920c],EAX` | the grow: `SMemFree(block, ..., 0x62f, 0)` then `SMemAlloc(size, ..., 0x631, 0)`, the size recorded before the second call |
| 0x41e4bd..0x41e4d0 | `PUSH 0x779214` / `MOV dword ptr [EBX],0x1` / `MOV dword ptr [0x779210],EDI` / `MOV ESI,EAX` / `CALL dword ptr [0x6cc214]` | the shared answer: the word at EBX becomes 1, the holder becomes this thread, and the section is released |
| 0x41e4db..0x41e4e2 | `CMP dword ptr [0x779210],0x0` / `JZ 0x41e486` | a block with no holder joins the size check above |
| 0x41e4e4..0x41e50d | `PUSH 0x0` / `PUSH 0x626` / `PUSH 0x6cfeec` / `PUSH ESI` / `CALL FUN_00413020` / `PUSH 0x779214` / `MOV dword ptr [EBX],0x0` / `MOV ESI,EAX` / `CALL dword ptr [0x6cc214]` / `POP EDI` / `MOV EAX,ESI` / `POP ESI` / `RET` | a held block: a private one of the requested size at line 0x626, the answer word 0, the three globals untouched |

Two hundred and six bytes, no stack word and a plain RET: EAX the size, EBX the word
answered through. The three imports come through the table — `[0x6cc218]`
EnterCriticalSection, `[0x6cc20c]` GetCurrentThreadId, `[0x6cc214]`
LeaveCriticalSection — and `SMemAlloc` / `SMemFree` pop their own four words, so the
body cleans nothing between its calls. The string at 0x6cfeec reads
`.\SOURCE\SCOMP.CPP`, with `1.1.3` right after it.

```sh
cd tools/emu
.venv/bin/python scomp_shared_buffer.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041e440` | `scomp_shared_buffer` | EAX the size, EBX the answer word (plain RET): under the section at 0x779214, with no block at 0x77920c it takes one of the requested size (`SMemAlloc`, `.\SOURCE\SCOMP.CPP` line 0x620) and records that size at 0x779208; with a block whose holder at 0x779210 is 0 it keeps it, freeing and retaking at lines 0x62f/0x631 when the recorded size sits below the request; with a block a thread holds it takes a private one at line 0x626 and leaves the globals. The answer word becomes 1 on the shared paths with the holder set to the calling thread, 0 on the private one, and the block leaves in EAX. Callers `FUN_0041e570` (0x41e62d) and `FUN_0041e720` (0x41e816) | no counterpart: d2d has no Storm compress block |

## What belongs to it

The holder word is what makes the answer word mean something. `FUN_0041e510`, the
sibling that gives the block back, takes the section too: with its flag word non-zero
it writes 0 at 0x779210 and keeps the block, with the flag 0 it runs `SMemFree` on the
pointer at line 0x647. So the flag this function answers with 1 marks the shared block
whose holder it clears, and the flag 0 marks a private block the caller frees.

The oracle hooks `storm_mem_alloc` (`00413020`) and `SMemFree` (`00412650`) and the
three imports, seeds 0x779208/0x77920c/0x779210 and compares the call log, the answer
in EAX, the word at EBX and the three globals. Nine fixed shapes cover the fresh path,
the grow with the recorded size below, above and equal to the request, the held block,
a fresh block over a set holder word and a zero size with a zero thread; 21 planted
model defects are each caught by the run above.
