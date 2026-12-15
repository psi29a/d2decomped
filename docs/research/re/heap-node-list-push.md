# SOURCE: the 12 byte heap node push — game.exe 1.14d

Rows of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`): `Disasm`
over the function's own range, `DumpBytes` for its bytes and `XrefsTo` over the
function. The critical section `0x7790cc` is the one
[storm-file.md](storm-file.md)'s "Conventions read from the assembly" section
says guards the message-facility list.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041c2f0` | `heap_node_list_push` | 66 bytes, two callees, three stack words, `RET 0xc`: locks the list at `0x7790cc`, takes 12 bytes from the process heap with flags 4, writes the first stack word's low half at `+0`, the second word at `+4` and the current head of `0x7790e8` at `+8`, makes that block the new head, unlocks, answers 1. `XrefsTo 0x41c2f0` on 2026-12-10 lists one call, `004513e4` in `lng_dll_load`, which passes `(0xfff, dll, 0)`. `tools/emu/heap_node_list_push.py` runs it | not compared |

## `FUN_0041c2f0` (`heap_node_list_push`)

66 bytes, `0x41c2f0..0x41c331`, `55 8b ec e8 a8 fe ff ff 6a 0c 6a 04 …`
(`DumpBytes 0x41c2f0 0x41c338 0x10 /tmp/bk317-b.txt`):

```
0041c2f0  PUSH EBP
0041c2f1  MOV EBP,ESP
0041c2f3  CALL 0x0041c1a0                ; the lock
0041c2f8  PUSH 0xc                       ; the HeapAlloc size
0041c2fa  PUSH 0x4                       ; the HeapAlloc flags
0041c2fc  CALL dword ptr [0x006cc31c]    ; GetProcessHeap
0041c302  PUSH EAX                       ; the heap handle
0041c303  CALL dword ptr [0x006cc318]    ; HeapAlloc(handle, 4, 12)
0041c309  MOV CX,word ptr [EBP + 0x8]    ; the first stack word's low half
0041c30d  MOV EDX,dword ptr [EBP + 0xc]  ; the second stack word
0041c310  MOV word ptr [EAX],CX
0041c313  MOV dword ptr [EAX + 0x4],EDX
0041c316  MOV ECX,dword ptr [0x007790e8] ; the current head
0041c31c  MOV dword ptr [EAX + 0x8],ECX
0041c31f  MOV [0x007790e8],EAX           ; the new head
0041c324  CALL 0x0041c1e0                ; the unlock
0041c329  MOV EAX,0x1
0041c32e  POP EBP
0041c32f  RET 0xc
```

The three pushed words are `HeapAlloc`'s own arguments: `GetProcessHeap` takes
none, `HeapAlloc` is stdcall and drops its three words itself, which is why
`RET 0xc` only has to remove the caller's three stack words. The node is a word,
a dword and a link, so the list at `0x7790e8` is a singly linked chain pushed at
the front under the `0x7790cc` lock.

### the two callees

`Disasm 0x41c1a0 0x41c1f0` on 2026-12-10 (`/tmp/bk317-callees.txt`):

```
0041c1a0  PUSH 0x70841c
0041c1a5  CALL dword ptr [0x006cc208]    ; InterlockedIncrement
0041c1ab  TEST EAX,EAX
0041c1ad  JNZ 0x0041c1c6
0041c1af  PUSH 0x7790cc
0041c1b4  CALL dword ptr [0x006cc210]    ; InitializeCriticalSection
0041c1ba  PUSH 0x7790cc
0041c1bf  CALL dword ptr [0x006cc218]    ; EnterCriticalSection
0041c1c5  RET
0041c1c6  PUSH 0x70841c
0041c1cb  CALL dword ptr [0x006cc204]    ; InterlockedDecrement
0041c1d1  PUSH 0x7790cc
0041c1d6  CALL dword ptr [0x006cc218]    ; EnterCriticalSection
0041c1dc  RET

0041c1e0  PUSH 0x7790cc
0041c1e5  CALL dword ptr [0x006cc214]    ; LeaveCriticalSection
0041c1eb  RET
```

`FUN_0041c1a0` (61 bytes) is the lazy lock: the interlocked counter at `0x70841c`
says whether this thread is the first in, in which case it initialises the
section at `0x7790cc` before entering it, and any other thread puts the counter
back and enters. `FUN_0041c1e0` (12 bytes) leaves it. The import names come from
the PE's import table, read locally with `pefile`.

## the caller

`XrefsTo 0x41c2f0` on 2026-12-10 (`/tmp/bk317-x.txt`):

```
004513e4 -> 0041c2f0  [UNCONDITIONAL_CALL]  in d2d_lng_dll_load @ 00451330
```

[game-frontier.md](game-frontier.md) line 49 records the arguments
`FUN_0041c2f0(0xfff, dll, 0)`: the language DLL handle is pushed onto the list
with the marker `0xfff` in the node's first word and the DLL handle at `+4`; the third argument 0 is unused.

## the oracle

`tools/emu/heap_node_list_push.py` runs the entry over its fixed and random
cases and hooks `FUN_0041c1a0`, `FUN_0041c1e0`, `GetProcessHeap` and `HeapAlloc`, so the
block address, the head and the four calls are observables. It compares the four
calls with their words, the 12 byte block inside a 0x20 byte buffer, the head at
`0x7790e8`, the seven registers, `ESP`, the 0x20 bytes below and at the entry
`ESP` and a guard buffer. `--mutation-check` plants one defect at a time in the
model; `cd tools/emu && .venv/bin/python heap_node_list_push.py --exe
/path/to/game.exe --mutation-check` prints the case and caught-mutation totals
(run 2026-12-15).