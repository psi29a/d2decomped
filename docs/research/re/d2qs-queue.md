# The socket queue — game.exe 1.14d

`Src/D2QSQueue.cpp` and the `Src/D2QSSocket.cpp` destructor that owns one. The
assert strings in `game-srcfiles.tsv` place `0x6c1f80`, `0x6c1ff0` and
`0x6c2090` in `Src/D2QSQueue.cpp`, and `0x6bc780` in `Src/D2QSSocket.cpp`;
`0x6c1fd0` carries no string of its own and works on the same object (it takes
the section at `+0x4` and reads the flag `FUN_006c2090` writes at `+0`).

A socket keeps one of these queues at its `+0x170`, built by `socket_create`
(`FUN_006bc6a0`, below): `FUN_006bc120` pops
through it (`FUN_006c2090`), `FUN_006bc150` appends to it twice, and
`FUN_006bc780` drains it when the socket goes away. The object:

| Offset | Field |
|---|---|
| `+0x00` | flag: `1` when a pop's buffer was smaller than the head node |
| `+0x04` | `CRITICAL_SECTION`, the only lock the class takes |
| `+0x1c` | head |
| `+0x20` | tail |

A node is `+0x00` a `word` length, `+0x04` the next node, `+0x08` the payload,
and is allocated as `length + 8` bytes (`SMemAlloc`, file `0x6fc88c`, line
`0x4e`). The append and the pop take the section; the drain does not, and
neither does the flag read's caller.

## APPEND: FUN_006c1ff0

`ECX` the queue, `EDX` the source, one stack word: the length (`RET 4`). A zero
length reaches `FUN_00408a60`'s fatal-error report before the lock is taken.

    006c1ff7  MOVZX ESI,word ptr [EBP + 8]     ; the length
    006c1ffb  TEST SI,SI ; JA 0x6c2022         ; a zero length is the error path
    006c2022  LEA EAX,[EDI + 4] ; PUSH EAX ; CALL dword ptr [0x6cc218]
    006c2037  LEA ECX,[EBX + 8]                ; the node is length + 8 bytes
    006c203a  MOV EDX,0x6fc88c ; CALL 0x40b380 ; SMemAlloc
    006c2049  MOV AX,word ptr [EBP + 8] ; MOV [ESI],AX     ; the length
    006c2056  MOV dword ptr [ESI + 4],0                   ; the next node
    006c205d  CALL 0x6829c0                    ; memcpy(node + 8, source, length)
    006c2065  CMP dword ptr [EDI + 0x1c],0
    006c206c  MOV [EDI + 0x1c],ESI              ; an empty queue: the new head
    006c2071  MOV EAX,[EDI + 0x20] ; MOV [EAX + 4],ESI   ; else the old tail's next
    006c207b  MOV [EDI + 0x20],ESI              ; the new tail
    006c207e  CALL dword ptr [0x6cc214]         ; LeaveCriticalSection

The body leaves the flag at `+0` alone. `tools/emu/queue_append.py` runs the
stock instructions over an empty queue and over an existing tail, and checks
the node it built (length word, zero next, payload) and the two links.

## FLAG: FUN_006c1fd0

    006c1fd4  LEA EDI,[ESI + 0x4]              ; the section
    006c1fd7  PUSH EDI ; CALL dword ptr [0x6cc218]
    006c1fde  MOV ESI,dword ptr [ESI]          ; the flag at +0
    006c1fe0  PUSH EDI ; CALL dword ptr [0x6cc214]
    006c1fe7  MOV EAX,ESI ; RET

The flag is `FUN_006c2090`'s "the buffer was too small": that pop writes `1` at
`+0` when the head node's length is greater than the caller's size. This getter
reads it under the section and answers it; a flag of 0 comes back as 0.
`tools/emu/queue_flag.py` covers both halves of the dword and both section
calls.

## DRAIN: FUN_006c1f80

    006c1f84  MOV EDI,[ESI + 0x1c]             ; the head
    006c1f90  MOV ECX,[ESI + 0x1c]             ; the node to free
    006c1f93  MOV EDI,[EDI + 4]                ; its successor, read first
    006c1f9f  CALL 0x40b3c0                    ; SMemFree(node), file 0x6fc88c line 0x27
    006c1fa4  TEST EDI,EDI ; MOV [ESI + 0x1c],EDI ; JNE 0x6c1f90
    006c1fab  MOV dword ptr [ESI + 0x20],0     ; the tail
    006c1fb2  MOV dword ptr [ESI + 0x1c],0     ; the head
    006c1fb9  LEA ESI,[ESI + 4] ; PUSH ESI ; CALL dword ptr [0x6cc1fc]

Each node is freed once, from the head; the tail and the head are cleared after
the last free and the section is deleted last. No lock is taken and the flag is
not touched: `FUN_006bc780` is the one caller, and it owns the socket by then.
`tools/emu/queue_free.py` checks the free order, the two fields and the delete.

## DESTROY: FUN_006bc780

    006bc784  MOV ESI,dword ptr [EBP + 8]      ; the socket, one stack word (RET 4)
    006bc787  TEST ESI,ESI ; JE 0x6bc7cd       ; a null socket returns at once
    006bc78b  CALL 0x6bc2c0                    ; the close helper
    006bc790  LEA ECX,[ESI + 0x170] ; CALL 0x6c1f80    ; the queue's drain
    006bc79b  MOV ECX,[ESI + 0x110]            ; the holder
    006bc7a5  CMP dword ptr [ECX + 0x24],0 ; JE 0x6bc7ba
    006bc7ab  CALL 0x40dbd0                    ; the holder's free
    006bc7b0  MOV dword ptr [ESI + 0x110],0    ; cleared only on that branch
    006bc7ba  PUSH 0 / PUSH 0x27c / MOV EDX,0x6fc418 ; CALL 0x40b3c0   ; SMemFree(socket)

The holder field is cleared only when the body frees the holder: a null holder,
or one whose `+0x24` is zero, is left in place. `tools/emu/socket_destroy.py`
runs the stock destructor with the real drain in it and checks the call order
(close, free per node, delete the section, optional holder free, free the
socket) and the holder field.

## CREATE: FUN_006bc6a0

Three stack words (`RET 0xc`): the name buffer, a dword and an optional word.
A null name reaches the assert triad at line 0x242 and `strlen >= 0x103` the
one at 0x243 (both end in `FUN_00681e09(-1)`). The socket comes from
`FUN_0040b380` (0x194 bytes, file `0x6fc418` — the word `socket_destroy` frees
it with — line 0x245); a 0 answer returns 0 with nothing initialized. The body
memsets the socket, copies the name to +8 (0x104 bytes), stores the second
word at +0x10c, writes +0x118 = 2 and +0x11c = 0, and initializes the queue at
+0x170 through `FUN_006c1f60` (`critical_section_object_init`). A null third
word copies the 0x40-byte block at `0x6cced8` to +0x128; otherwise those 4
bytes are copied there. The sole caller `FUN_0044a070` builds the "clt->mcp"
connection (docs/design/battlenet.md); `bnet_conn_set_dispatch`
(`FUN_006bc010`) later writes +0x168/+0x16c on it.
`tools/emu/socket_create.py` runs the stock constructor over both branches,
the two fatal gates and a failed allocation, and checks the 0x194-byte socket
layout against the model:

    cd tools/emu && .venv/bin/python socket_create.py --exe /path/to/game.exe --mutation-check

## Re-check

    tools/emu/.venv/bin/python tools/emu/queue_append.py  --exe game.exe --mutation-check
    tools/emu/.venv/bin/python tools/emu/queue_flag.py    --exe game.exe --mutation-check
    tools/emu/.venv/bin/python tools/emu/queue_free.py    --exe game.exe --mutation-check
    tools/emu/.venv/bin/python tools/emu/socket_destroy.py --exe game.exe --mutation-check

Each exits non-zero on a disagreement. With `--mutation-check`, each defect
planted in the model has to be caught or the run fails. The four oracles share
`tools/emu/_queue_rig.py`.
