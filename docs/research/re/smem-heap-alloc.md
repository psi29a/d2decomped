# FUN_00412e40 — `smem_heap_alloc`

The allocation core the Storm debug-memory allocator runs behind SMemAlloc. Two
stack words — a0 the block at `[EBP+8]`, a1 the flags at `[EBP+0xc]` — with the
requested size in EDI and the address of a section word in EBX; `RET 8`. XrefsTo
on `0x412e40` measured 2026-12-19 returns three calls: `004130b7 -> 00412e40`
inside `d2d_storm_mem_alloc` at `00413020` (names.tsv's `storm_mem_alloc`, the
chat-ignorelist.md allocator front end, which stores a bucket index into the word
before the call), `00412f9a -> 00412e40` inside FUN_00412F30 (the record
relocation helper that storm-block-grow.md's `storm_block_grow` serves) and
`004132d1 -> 00413250`'s bucket-indexed sibling. The failure report it fires with
a null allocation names the stock function: the context string at `0x6cedbc` reads
`SMemHeapAlloc()` (game-strings.tsv), which is why this page carries that name.
Its four internal calls are the error report FUN_00411620, the block allocator
FUN_00412BA0 and the two fill helpers FUN_0041D300/FUN_0041D2C0 (game-calls.tsv).

## The disassembly (0x412e40..0x412f29)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x412e40..0x412e4a | `PUSH EBP` / `MOV EBP,ESP` / `PUSH ECX` / `CMP EDI,0x7fffffff` / `JBE 0x412e7d` | the caller's ECX is saved into `[EBP-4]`, the slot the mapped-word scratch later overwrites byte-wise; an unsigned comparison gates on the requested size in EDI — at or below `0x7fffffff` the gate is skipped |
| 0x412e4c..0x412e64 | `MOV EAX,[EBX]` / `CMP EAX,-0x1` / `LEA EAX,[EAX+EAX*2]` / `LEA ECX,[EAX*8+0x776cc0]` / `PUSH ECX` / `CALL [0x6cc214]` / `MOV dword ptr [EBX],-0x1` | the gate's section leave: when `[EBX]` is not -1, LeaveCriticalSection runs on the section at `0x776cc0 + [EBX]*0x18` (the 256 sections of chat-ignorelist.md) and the word becomes -1; a word of -1 skips to the report |
| 0x412e6a..0x412e78 | `MOV EAX,[EBP+0x8]` / `LEA ECX,[EAX+0x60]` / `MOV EAX,[EAX+0x5c]` / `MOV EDX,0x8` / `CALL FUN_00411620` | the gate's report #1: EAX is the block's name pointer `[block+0x5c]`, ECX its flag byte at `+0x60`, EDX 8 — even a null block gets here, where loading `[0+0x5c]` faults at 0x412e70. In stock FUN_00411620 ends in ExitProcess and returns to nothing |
| 0x412e7d..0x412e83 | `PUSH ESI` / `MOV ESI,[EBP+0x8]` / `TEST ESI,ESI` / `JZ 0x412eb7` | the caller's ESI is saved for the epilogue; a null block jumps to the tail's leave sequence with ESI = 0 and faults at 0x412ed5 on `[0+0x60]` |
| 0x412e85..0x412ea2 | `MOV EAX,[EBP+0xc]` / `TEST EAX,0x4000000` → byte 0x40 / `TEST EAX,0x8000000` → OR byte 0x80 into `[EBP-4]` / `MOV EDX,[EBP-4]` | the mapped word: bit 26 of flags contributes 0x40 and bit 27 contributes 0x80 into the low byte of the saved-ECX slot, so EDX ends up carrying ECX's three high bytes over that byte |
| 0x412ea5..0x412eb2 | `PUSH EDX` / `PUSH EDI` / `MOV EAX,ESI` / `CALL FUN_00412BA0` / `MOV ESI,EAX` / `TEST ESI,ESI` / `JNZ 0x412ef8` | the block allocation takes the block in EAX with (size, mapped word) pushed (`RET 8`); a non-zero answer skips everything below and carries on to the fill stage |
| 0x412eb4..0x412ecf | `MOV ESI,[EBP+0x8]` / `[EBX] != -1` gate, section leave, word = -1 | the failure tail reloads ESI to the block and runs the same section leave sequence as the gate; with the word already -1 nothing leaves |
| 0x412ed5..0x412ef3 | `CMP byte ptr [ESI+0x60],0` / `LEA ECX,[ESI+0x60]` / `MOV EDX,0x8` / `JZ` / `MOV EAX,[ESI+0x5c]` / `CALL FUN_00411620` / `OR EAX,-0x1` / `MOV ECX,0x6cedbc` / `CALL FUN_00411620` | the tail's two reports: a non-zero flag byte adds one with the block's name pointer and `+0x60`; then unconditionally a second report fires with EAX -1, ECX `0x6cedbc` ("SMemHeapAlloc()") and EDX still 8 |
| 0x412ef8..0x412f0b | `TEST byte ptr [EBP+0xc],8` / `JZ` / `PUSH EDI` / `PUSH ESI` / `CALL FUN_0041D300` / `MOV EAX,ESI` / `POP ESI` / `RET 0x8` | flags bit 3 zero-fills the answer (or the block on the failure tail) through the `RET 8` helper; the epilogue restores the caller's ESI and answers EAX |
| 0x412f0e..0x412f29 | `CMP dword ptr [0x7788cc],0` / `JZ` / `PUSH 0xee` / `PUSH EDI` / `PUSH ESI` / `CALL FUN_0041D2C0` / epilogue | otherwise the "Debug Memory" flag dword at `0x7788cc` (debug-mem-flags.md's word) byte-fills with 0xee through the `RET 0xc` helper; same epilogue and answer |

There is no SEH frame or security cookie in this function. Under stock the two
report calls leave the process inside FUN_00411620's ExitProcess, so the
post-report body runs only when an environment stubs the report; chat-ignorelist.md's Step 5
describes the same call from `storm_mem_alloc`'s side, which re-reads `[EBP+0x10]`
afterwards and leaves the section itself when this function did not — the word
then still holds the bucket index, not -1. A null block faults on the low page in
stock rather than answering 0.

## What the oracle covers

```sh
cd tools/emu
.venv/bin/python smem_heap_alloc.py --exe /path/to/game.exe --mutation-check
```

The oracle runs game.exe's own code for the gate, the mapped-word computation and
the two report segments, with the four callees replaced by scripted stubs — the
report records EAX/ECX/EDX (which replaces stock's ExitProcess), the block
allocator records EAX plus its two pushed words and answers a scripted value, and
the two fill helpers record their stack words — while both critical section import
slots (`0x6cc218`, `0x6cc214`) are replaced with recorders. Each case plants the
block's name pointer and flag byte, the section word and the debug-memory dword
before each run, so mutation runs see identical inputs. Twelve fixed shapes cover
a plain success with the byte fill, the zero-fill bit outranking `0x7788cc`, each
mapped flag bit alone, the size boundary itself, an oversize success (gate leave,
report, then a normal allocation), a failed allocation reporting through both
reports, a flag field whose low byte reads 0 while its high bytes do not, two
null-block faults at `0x412ed5`, an oversize gate faulting on the name load at
`0x412e70` and an oversize failure proving the gate's word clear suppresses the
second leave; twelve planted model defects are each caught by that run. The caller
registers must come back — ECX ends wherever the stock code's last write left it
(the second report's `MOV ECX` or the gate's LEA; only a call reaching
neither keeps the entry value), and EDX either holds 8 from the tail or the
word pushed to FUN_00412BA0.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00412e40` | `smem_heap_alloc` | (stack a0 = the block, a1 = flags; size in EDI, section-word address in EBX; `ret 8`): an unsigned size gate above `0x7fffffff` leaves the section at `0x776cc0 + [EBX]*0x18`, clears the word to -1 and reports with the block's name pointer before falling through under a stubbed report; a non-null block then computes a mapped word — flags bit 26 contributes 0x40, bit 27 contributes 0x80, over the saved ECX's three high bytes — and calls `FUN_00412ba0(block, size, word)`; a real answer skips to the fill stage (bit 3 zero-fills via `FUN_0041d300`, else `0x7788cc` byte-fills 0xee via `FUN_0041d2c0`) and is returned; a zero answer reloads the block, leaves the section, reports once more per a non-zero flag byte at `+0x60` and unconditionally with "SMemHeapAlloc()" (`0x6cedbc`), fills the block and returns it. Callers `storm_mem_alloc` (`00413020`), FUN_00412f30, FUN_00413250 | no counterpart found in the tree |