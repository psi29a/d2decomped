# SOURCE SCOMP.CPP explode handler

Trace date: 2026-12-04. `FUN_0041e000`, tagged `SOURCE/SCOMP.CPP` in
`build/gaps/functions.tsv`, read from the local Ghidra disassembly
(`tools/ghidra/scripts/Disasm`, 0x41e000..0x41e076, 119 bytes, 30 instructions)
and checked against game.exe 1.14d, SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`. The
persistent oracle is `tools/emu/scomp_explode_work.py`:

```sh
cd tools/emu && .venv/bin/python scomp_explode_work.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041e000` | `scomp_explode_work_buffer` | ECX = a1, EDX = a2 (a pointer to a dword), three stack words a3, a4, a5 with `RET 0xc`; only a3 and a4 are read: `storm_mem_alloc` `FUN_00413020` (`RET 0x10`) is called with `(0x3134, 0x6cfeec, 0x47b, 0)` and its EAX becomes the work pointer EDI; `[EBP-0x10] = *a2`, then the six-dword context at `[EBP-0x18]` is filled with `(a1, 0, *a2, a3, 0, a4)`; `FUN_006b01b0` (the PKWARE explode, cdecl, the caller adds `0x10`) is called with `(0x41dec0, 0x41df00, work, &ctx)`, i.e. the read callback `buffer_consume_cursor_0x10`, the write callback `buffer_fill_cursor_0x04`, the work record and the context as its user value; `SMemFree` `FUN_00412650` (`RET 0x10`) is called with `(work, 0x6cfeec, 0x48d, 0)`; then `*a2 = [EBP-0x14]`, the context's second dword, and the function returns the EAX that `FUN_00412650` left, since no `MOV` follows that call. XrefsTo: one computed call at `0x41e87d` in `FUN_0041e720` and one DATA reference at `0x6cfee8` (2026-12-04) | no counterpart |

The disassembly is `PUSH EBP; MOV EBP,ESP; SUB ESP,0x18; PUSH EBX; PUSH ESI;
PUSH EDI; PUSH 0x0; PUSH 0x47b; PUSH 0x6cfeec; PUSH 0x3134; MOV ESI,EDX; MOV
EBX,ECX; CALL FUN_00413020; MOV ECX,[EBP+0x8]; MOV EDX,[EBP+0xc]; MOV EDI,EAX;
MOV EAX,[ESI]; MOV [EBP-0x10],EAX; LEA EAX,[EBP-0x18]; PUSH EAX; PUSH EDI; MOV
[EBP-0x18],EBX; XOR EBX,EBX; PUSH 0x41df00; PUSH 0x41dec0; MOV [EBP-0x14],EBX;
MOV [EBP-0xc],ECX; MOV [EBP-0x8],EBX; MOV [EBP-0x4],EDX; CALL FUN_006b01b0; ADD
ESP,0x10; PUSH EBX; PUSH 0x48d; PUSH 0x6cfeec; PUSH EDI; CALL FUN_00412650; MOV
ECX,[EBP-0x14]; POP EDI; MOV [ESI],ECX; POP ESI; POP EBX; MOV ESP,EBP; POP EBP;
RET 0xc`. There is no branch, so the three stack words and ECX/EDX only travel
into the three callees and into the context. The tag string at `0x6cfeec` is
`.\SOURCE\SCOMP.CPP`, carried by both the alloc and the free with the lines
`0x47b` and `0x48d`.

The context is six dwords `+0x0 .. +0x14` and its address `EBP-0x18` is the
explode's user value. Read against the two callbacks' own readings
(`docs/research/re/source-buffer-consume.md`), the words are the same pair of
cursor objects: `+0x0 / +0x4 / +0x8` is `buffer_fill_cursor_0x04`'s object
(base, cursor, limit) with base = a1 and limit = `*a2`, and `+0xc / +0x10 /
+0x14` is `buffer_consume_cursor_0x10`'s object with base = a3 and limit = a4.
The dword the function hands back through a2 is the `+0x4` cursor of the fill
side, which starts at 0 and the callbacks advance. That is a reading of the
layout, not a claim the disassembly of this function makes: here `+0x4` is
stored 0 before the call and read after it.

Only the first two stack words are read, so the third (`[EBP+0x10]`) is removed
by the `RET 0xc` without being used. `MOV EAX,[ESI]` runs after the alloc call,
and the write-back `MOV [ESI],ECX` runs after the free call, so `*a2` is read
once and written once. The caller `FUN_0041e720` reaches this function through
`CALL EAX` at `0x41e87d` with ECX = a size, EDX = the address of a local dword
and three pushed words, then reads its own locals back (`/tmp/bk46-caller.txt`,
2026-12-04).

The oracle hooks the three callees and simulates none of them: `FUN_00413020`
(`nstack` 4 for its `RET 0x10`) answers a fresh random work pointer,
`FUN_006b01b0` (`nstack` 0, the caller cleans with `ADD ESP,0x10`) answers a
random value and, like the write callback it runs, stores that value through
`user + 0x4`, and `FUN_00412650` (`nstack` 4) answers a random value that the
function returns. Observables: the three hook events (EAX, ECX, EDX, ESI, EBX,
EDI, ESP and the four stack words), the returned EAX, the ESP after the frame
and the two `RET 0x10`s, EBX/ESI/EDI after the restores, the three caller
words, the six context dwords after the call, the count cell, the other count
cell and the six dwords around them, and two sentinels — a heap buffer and the
words above the frame. EIP must be at the return sentinel.

The fixed cases put the small and the large value (`0`, `1`, `0x7fffffff`,
`0x80000000`, `0xffffffff`) into each of the ten input words one at a time, since
the function has no branch to bound, plus rows where the work pointer and the
explode's answer share a value, and one row where the write-back returns the
count it started with, so the count cell shows no change while the sentinels and
the return value are still checked. `--mutation-check` plants defects, one `caught` line each: the
alloc's line taken from the free, the implode's `0x400` size, another file tag,
a reversed argument order, swapped registers, the two callbacks exchanged, the
context words taken from the wrong input, the free's pointer and line, a stale
or zeroed write-back, the `RET 0xc` cleanup, a cleared third stack word, the
other count cell or a neighbour written, a touched heap buffer and a clobbered
saved EBX. Each one prints a `caught` line.