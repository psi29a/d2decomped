# Making an object's 8-byte header pair (`FUN_0054f520`) — game.exe 1.14d

`FUN_0054f520` (`0x54f520..0x54f573`, 84 bytes, fastcall ECX an owner
record, plain `RET`) is called once, from `FUN_0054f5d0` at
`0x54f74b`:

```
0054f520  PUSH ESI / PUSH EDI
0054f522  PUSH 0x0
0054f524  MOV EDI, ECX
0054f526  MOV ECX, dword ptr [EDI + 0x1c] ; the pool
0054f529  PUSH 0x1b8
0054f52e  PUSH 0x6e10c8                   ; ".\OBJECTS\Objects.cpp"
0054f533  MOV EDX, 0x8
0054f538  CALL 0x0040b430                ; alloc_checked
0054f53d  MOV ESI, EAX
0054f53f  XOR EAX, EAX
0054f541  PUSH EAX
0054f542  MOV dword ptr [ESI], EAX        ; first +0 = 0
0054f544  PUSH 0x1bc
0054f549  MOV dword ptr [ESI + 0x4], 0xffffffff ; first +4 = -1
0054f550  MOV ECX, dword ptr [EDI + 0x1c]
0054f553  PUSH 0x6e10c8
0054f558  LEA EDX, [EAX + 0x8]            ; 8 again
0054f55b  CALL 0x0040b430
0054f560  MOV dword ptr [EAX], 0xffffffff ; second +0 = -1
0054f566  MOV dword ptr [EAX + 0x4], 0x0  ; second +4 = 0
0054f56d  MOV dword ptr [ESI], EAX        ; first +0 = the second block
0054f56f  POP EDI
0054f570  MOV EAX, ESI
0054f572  POP ESI
0054f573  RET
```

Two 8-byte blocks from `alloc_checked` (`FUN_0040b430`), asserted at
`.\OBJECTS\Objects.cpp` lines `0x1b8` and `0x1bc` in that order; the
first block's `+0` ends up holding the second block, its `+4` stays
`-1`, and the first block is returned. state-memory.md groups the
function with `FUN_0054f580` as allocating and freeing the 8-byte
object header chain.

## Oracle

`tools/emu/object_header_pair.py` runs `FUN_0054f520` as game.exe
wrote it; only `alloc_checked` (ECX pool, EDX size, three stack
words) is hooked, returning two scripted blocks in call order and
logging each call. After the run the return value and both blocks
are read back. Fixed cases cover two distinct pools; random cases
re-roll the pool. `--mutation-check` plants five defects in the
model (`lines_swapped`, `first_fields_swapped`, `link_wrong`,
`second_size_wrong` and `pool_from_ecx`). Verified 2026-12-26: 200
cases at the default count, and `--mutation-check` at the default
count and at `--count 1` on seeds 777 and 4242, each mutant caught.
No MPQs are read.
