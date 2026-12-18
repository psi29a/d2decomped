# SOURCE: mcp connect wait — game.exe 1.14d

Row `00449fb0` (185 bytes) of `build/gaps/functions.tsv` carried status
`cited` on 2026-12-17 (`python3 tools/gaps.py`): one caller, three callees,
one ported caller. The cites are the `mcp_result` row at
src-frontier.md:58 ("`FUN_00449fb0` sets 0xb when `FUN_0044a1d0` returns -1,
and 2 when the connection drops or 60000 ms pass (`GetTickCount`) while it
waits"), the `object_field_110_get` row at unnamed-frontier.md:553 (listing
the call at `0x44a00b` and calling `DAT_00798fb4` the realm connection, per
chatdlg.md:179) and the chat-dialog window note at frontier-ring.md:23. The
oracle is `tools/emu/mcp_connect_wait.py`; the queue item that brought it
here is BK739. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x449fb0 0x44a067 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00449fb0` | `mcp_connect_wait` | 185 bytes, `RET 4`, one stack word (the caller passes the immediate `0x798fb8`): a fastcall copy of that word (`FUN_0044a1d0`, ECX the word) answers -1 → `DAT_0079929c` (mcp_result) takes 0xb and the function returns. Otherwise a deadline of `GetTickCount() + 0xEA60` (60000 ms) bounds a poll loop over the realm connection `DAT_00798fb4`: its `+0x110` field (`FUN_006bc810`) is the socket record handed to the `getpeername` wrapper `FUN_0040dee0` (size word 0x10, a frame buffer), then the event at `DAT_007992ec` (created once via `CreateEventA`) is polled with `WaitForSingleObject(h, 0)`. A null record, a failed peer query, the deadline passing, or a wait answer other than 0 or `WAIT_TIMEOUT` writes 2 to mcp_result; `WAIT_OBJECT_0` returns with mcp_result untouched; `WAIT_TIMEOUT` sleeps 10 ms (`Sleep`) and loops. `XrefsTo 0x449fb0` on 2026-12-17 lists one caller, `FUN_0044a070` at 0x44a108. `tools/emu/mcp_connect_wait.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md).

## `FUN_00449fb0` (`mcp_connect_wait`)

185 bytes, `0x449fb0..0x44a068`, `55 8b ec 83 ec 10 83 3d ec 92 79 00 00 75 13 …`
(read from the PE image at the file offset of `0x449fb0`, 2026-12-17):

```
00449fb0  PUSH EBP
00449fb1  MOV EBP,ESP
00449fb3  SUB ESP,0x10
00449fb6  CMP dword ptr [0x007992ec],0x0     ; the event slot
00449fbd  JNZ 0x00449fd2
00449fbf  PUSH 0x0
00449fc1  PUSH 0x0
00449fc3  PUSH 0x0
00449fc5  PUSH 0x0
00449fc7  CALL dword ptr [0x006cc228]        ; CreateEventA(0,0,0,0)
00449fcd  MOV [0x007992ec],EAX
00449fd2  MOV ECX,dword ptr [EBP + 0x8]      ; the stack word
00449fd5  CALL 0x0044a1d0                    ; the fastcall copy
00449fda  CMP EAX,-0x1
00449fdd  JNZ 0x00449fef
00449fdf  MOV dword ptr [0x0079929c],0xb     ; mcp_result = 0xb
00449fe9  MOV ESP,EBP
00449feb  POP EBP
00449fec  RET 0x4
00449fef  PUSH ESI
00449ff0  PUSH EDI
00449ff1  CALL dword ptr [0x006cc260]        ; GetTickCount
00449ff7  MOV EDI,dword ptr [0x006cc230]     ; the WaitForSingleObject slot
00449ffd  MOV ESI,EAX
00449fff  ADD ESI,0xea60                     ; the deadline, 60000 ms out
0044a005  MOV EAX,[0x00798fb4]               ; the realm connection
0044a00a  PUSH EAX
0044a00b  CALL 0x006bc810                    ; object_field_110_get
0044a010  TEST EAX,EAX
0044a012  JZ 0x0044a057                      ; a null record: mcp_result 2
0044a014  LEA ECX,[EBP + 0x8]
0044a017  PUSH ECX                           ; the size pointer
0044a018  LEA EDX,[EBP + -0x10]              ; the frame buffer
0044a01b  MOV ECX,EAX                       ; the record
0044a01d  MOV dword ptr [EBP + 0x8],0x10     ; the size word, 0x10
0044a024  CALL 0x0040dee0                    ; getpeername under the lock
0044a029  TEST EAX,EAX
0044a02b  JZ 0x0044a057                      ; the peer query failed
0044a02d  CALL dword ptr [0x006cc260]        ; GetTickCount
0044a033  CMP EAX,ESI
0044a035  JNC 0x0044a057                     ; the deadline passed
0044a037  MOV EDX,dword ptr [0x007992ec]
0044a03d  PUSH 0x0                          ; the timeout word, pushed first
0044a03f  PUSH EDX                          ; the handle word, pushed second
0044a040  CALL EDI                          ; WaitForSingleObject(h, 0)
0044a042  TEST EAX,EAX
0044a044  JZ 0x0044a061                     ; WAIT_OBJECT_0: the epilogue
0044a046  CMP EAX,0x102
0044a04b  JNZ 0x0044a057                    ; another answer: mcp_result 2
0044a04d  PUSH 0xa
0044a04f  CALL dword ptr [0x006cc258]       ; Sleep(10)
0044a055  JMP 0x0044a005
0044a057  MOV dword ptr [0x0079929c],0x2    ; mcp_result = 2
0044a061  POP EDI
0044a062  POP ESI
0044a063  MOV ESP,EBP
0044a065  POP EBP
0044a066  RET 0x4
```

The event word at `DAT_007992ec` is created once: the `CMP`/`JNZ` at
`0x449fb6` skips `CreateEventA` when the slot already holds a handle. The
copy at `FUN_0044a1d0` is fastcall with ECX the stack word; its answer -1 is
the only value that takes the 0xb path. Inside the loop the `+0x110` field
of the realm connection is the record the peer query runs on, the size word
is written over the saved stack slot at `[EBP+0x8]` (the oracle watches the
clobber in its window above the frame), and the wait polls the event with a
zero timeout, so each pass costs one `Sleep(10)`. The deadline wraps at 32
bits: with an initial tick of `0xfffffff0` it becomes `0xea50`, so the next
tick (`0xfffffff1` or later) fails the unsigned deadline check and exits with
status 2 before any poll.

## Helpers

- The copy (`FUN_0044a1d0`, no names.tsv row): fastcall, ECX the stack word.
  The oracle hooks it as a recorder with a scripted answer; -1 takes the 0xb
  exit.
- `object_field_110_get` (`006bc810`, names.tsv; unnamed-frontier.md:553):
  the stack word in, the dword at `+0x110` out, 0 for a null word. The
  oracle hooks it and reads the field from its fake record block.
- The `getpeername` wrapper (`FUN_0040dee0`; safesock.md:70 "getpeername /
  getsockname under the lock; whether it worked"): ECX the record, EDX the
  `sockaddr`, stack its size. Here the size word is 0x10 and the buffer is
  the frame's `[EBP-0x10]`. The oracle hooks it as a recorder.
- Import slots: `CreateEventA` 0x6cc228, `WaitForSingleObject` 0x6cc230,
  `Sleep` 0x6cc258, `GetTickCount` 0x6cc260. The oracle replaces the four
  slots in the image and scripts their answers.

## Registers at the `RET`

EAX: the copy's answer (-1) on the 0xb path, 0 on the null-record and
failed-peer paths, the second `GetTickCount` answer on the deadline path, the
wait's answer on the other-answer path and 0 on the `WAIT_OBJECT_0` path.
ECX: the stack word (loaded at `0x449fd2`) on the 0xb path and on a
null-record exit before any peer call; the record from `0x44a01b` on the
peer, deadline and wait paths and on null-record exits of later passes — the
hooked callees write only EAX, ESP and the return word, so ECX survives.
EDX: as it came in on the 0xb path and a first-pass null-record exit, the
frame buffer `[EBP-0x10]` from `0x44a018` on the peer-fail and deadline
paths, the event handle from `0x44a037` on the wait paths and on
null-record exits of later passes. ESI (the deadline) and EDI (the wait
slot) are the pushes at `0x449fef`/`0x449ff0` and the pops at
`0x44a061`/`0x44a062`; the 0xb path skips that pair. EBP comes back as it
went in; ESP lands on the entry value plus 8; `RET 4` pops the return word
and the stack word.

## The caller

`XrefsTo 0x449fb0` on 2026-12-17 lists one site: `0044a108 -> 00449fb0
[UNCONDITIONAL_CALL]` in `FUN_0044a070`, the builder of the "clt->mcp"
connection (names.tsv rows `006bc680`, `006bc6a0`, `006bc010`). The window
`0x44a103..0x44a10f`:

```
0044a103  PUSH 0x798fb8                     ; the one stack word: the slot's address
0044a108  CALL 0x00449fb0
0044a10d  XOR EAX,EAX
0044a10f  CMP dword ptr [0x0079929c],EAX    ; mcp_result, read right after
```

So the stack word is the immediate address `0x798fb8`, and the caller reads
mcp_result once this function returns.

## Reproducing

```
cd tools/emu && .venv/bin/python mcp_connect_wait.py --exe /path/to/game.exe --mutation-check
```

40 cases and 55 planted defects, 16 of the cases fixed: the early -1 copy
path, the event slot already holding a handle, a null realm connection, a
null `+0x110` field, the peer query answering 0, the deadline reached on the
first pass, `WAIT_OBJECT_0` right away, `WAIT_OBJECT_0` after passes of
`Sleep`, a wait answer that is neither 0 nor `WAIT_TIMEOUT`, the connection
word dropping to null between passes, the peer answer dropping the
connection, and the residual-register shapes (a null-record exit of a later
pass carrying the handle in EDX and the record in ECX). The oracle runs
game.exe's own code for the body over a fake connection record (its `+0x110`
field scripted), the parameter block, the global windows around
`DAT_0079929c` and `DAT_007992ec`, frame sentinels and the words above and
below the frame; it claims the event creation guard, the 0xb early exit, the
deadline arithmetic and comparison, the status writes, the frame words the
calls leave, the call sequence and the registers the `RET` keeps per path.
