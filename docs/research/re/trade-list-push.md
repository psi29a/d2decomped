# Pushing a node onto a trade list (`FUN_00567350`) — game.exe 1.14d

`FUN_00567350` (`0x567350..0x567397`, 74 bytes, hidden EAX a unit,
three stack words, `RET 0xc`) is called once, from `FUN_00568770` at
`0x568925`:

```
00567350  PUSH EBP / PUSH EAX
00567353  CALL 0x006221a0                ; player_data(unit)
00567359  TEST EAX, EAX
0056735b  JZ 0x00567396                  ; null player data: return
0056735d  PUSH ESI
0056735e  MOV ESI, dword ptr [EAX + 0x5c]
00567361  TEST ESI, ESI
00567363  JZ 0x00567395                  ; null trade pointer: return
00567365  MOV ECX, dword ptr [EBP + 0x8]
00567368  MOV ECX, dword ptr [ECX + 0x1c] ; the pool
0056736b  PUSH 0x0
0056736d  PUSH 0xc5b
00567372  PUSH 0x6e11d8                  ; ".\PLAYER\PlrTrade.cpp"
00567377  MOV EDX, 0xc
0056737c  CALL 0x0040b430                ; alloc_checked
00567381  MOV EDX, dword ptr [EBP + 0xc] ; the second stack word
00567384  MOV ECX, dword ptr [EBP + 0x10] ; the third stack word
00567387  MOV dword ptr [EAX], EDX       ; node +0
00567389  MOV dword ptr [EAX + 0x4], ECX ; node +4
0056738c  MOV EDX, dword ptr [ESI + 0x8] ; the old head
0056738f  MOV dword ptr [EAX + 0x8], EDX ; node +8: the next link
00567392  MOV dword ptr [ESI + 0x8], EAX ; the new head
00567395  POP ESI
00567396  POP EBP
00567397  RET 0xc
```

The hidden EAX is the unit that `FUN_006221a0` (`player_data`,
names.tsv row `006221a0`) resolves through `unit + 0x14`; the pointer
at `player_data + 0x5c` carries the list whose head is at `+0x8`. The
node is 12 bytes from `alloc_checked` (`FUN_0040b430`, names.tsv row
`0040b430`) out of the pool at `[[first stack word] + 0x1c]`, asserted
at `.\PLAYER\PlrTrade.cpp` line `0xc5b`, and it is pushed onto the
head with the two remaining stack words as its first fields. Either
null gate returns before any allocation; the return value is never
read.

## Oracle

`tools/emu/trade_list_push.py` runs `FUN_00567350` as game.exe wrote
it, hooking only its two callees: `FUN_006221a0` returns a scripted
player-data pointer and `FUN_0040b430` returns a scripted node
address, recording ECX, EDX and the three stack words. After each
case the node fields and the list head are read back. Fixed cases
cover a null player-data answer, a null trade pointer, an empty and
a non-empty head; random cases re-roll the pointers and the two
stored words. `--mutation-check` plants eight defects in the model
(`player_data_gate_dropped`, `trade_gate_dropped`,
`node_fields_swapped`, `next_link_wrong`, `head_not_updated`,
`alloc_size_wrong`, `alloc_pool_wrong` and `alloc_line_wrong`).
Verified 2026-12-26: 200 cases at the default count, and
`--mutation-check` at the default count and at `--count 1` on seeds
777 and 4242, each mutant caught. No MPQs are read.

`trade_swap.py` only hooked `FUN_00567350`; this oracle runs it for
real.
