# The host's idle sweep: FUN_0052d350

`FUN_0052d350` walks the game object's client list once per call and drops the clients whose last
activity is too old. It runs only while `DAT_00730ffc` is nonzero, it only drops a client while
`DAT_00883d50` (the game-server interface) is set, and when it drops anyone it sets an out word the
caller reads before saving everybody's character itself.

## Where it starts from

The function is 219 bytes (`0x52d350..0x52d431`, ends in `RET 8`), so its caller passes two stack
words: the game object and a pointer to one dword. Its only call site is `0x52d4a9` inside
`FUN_0052d440` (measured 2026-12-23):

```asm
0052d4a1  LEA ECX,[EBP + 0xfffffed0]    ; the caller's own dword, a frame local
0052d4a7  PUSH ECX
0052d4a8  PUSH EBX                      ; the game object
0052d4a9  CALL 0x0052d350
0052d4ae  TEST ESI,ESI                  ; the caller's own reason to save
0052d4b0  JZ 0x0052d4c2
0052d4b2  CMP dword ptr [EBP + 0xfffffed0],0x0
0052d4b9  JNZ 0x0052d4c2                ; the sweep dropped somebody: no save from here
0052d4bb  MOV ECX,EBX
0052d4bd  CALL 0x0052ca10               ; host_save_each_player
```

So the out word is how the sweep tells its caller that a client already left: the caller then skips
the `host_save_each_player` at 0x52d4bd. network.md:23 names `FUN_0052d440` as the server's unit updates.

## Disassembly (0x52d350..0x52d431, measured 2026-12-23)

```asm
0052d350  PUSH EBP / MOV EBP,ESP
0052d353  CMP dword ptr [0x00730ffc],0x0 ; the sweep's gate
0052d35a  JZ 0x0052d430                  ; off: nothing runs, the out word keeps its value
0052d360  MOV EAX,dword ptr [EBP + 0xc]
0052d363  PUSH ESI / PUSH EDI
0052d365  MOV dword ptr [EAX],0x0        ; the out word is cleared here, inside the gate
0052d36b  CALL dword ptr [0x006cc260]    ; timeGetTime, once; EDI = now
0052d371  MOV ECX,dword ptr [EBP + 0x8]
0052d374  MOV ESI,dword ptr [ECX + 0x88] ; the client list head
0052d37a  TEST ESI,ESI / JZ 0x0052d41e   ; nobody: straight to the tail
0052d384  PUSH EBX
0052d390  MOV EBX,dword ptr [ESI + 0x4a8]; the next client, saved before the calls
0052d396  MOV EDX,0x4
0052d39b  MOV ECX,ESI
0052d39d  CALL 0x00538670                ; client_flag_test(client, 4)
0052d3a2  MOV ECX,dword ptr [ESI + 0x3d8]; that client's last-activity stamp
0052d3a8  CMP EDI,ECX
0052d3aa  JBE 0x0052d413                 ; the clock is not past it: the next client
0052d3ac  TEST EAX,EAX / JZ 0x0052d3c5   ; unflagged clients skip the idle rule only
0052d3b0  MOV EDX,EDI / SUB EDX,ECX      ; the gap
0052d3b4  CMP EDX,0x2710                 ; 10000 ms
0052d3ba  JBE 0x0052d3c5
0052d3bc  CMP dword ptr [ESI + 0x500],0xa
0052d3c3  JA 0x0052d3d9                  ; over ten: drop
0052d3c5  MOV EAX,EDI / SUB EAX,ECX      ; the same gap again for the stale rule
0052d3c9  CMP EAX,0xafc8                 ; 45000 ms
0052d3ce  JA 0x0052d3d9                  ; drop
0052d3d0  CMP dword ptr [ESI + 0x504],0x0
0052d3d7  JZ 0x0052d413                  ; clear: keep the client
0052d3d9  CMP dword ptr [0x00883d50],0x0 ; no game-server interface: keep it
0052d3e0  JZ 0x0052d413
0052d3e2  PUSH 0x0                       ; the word serialize reads as its second argument
0052d3e4  MOV ECX,ESI / CALL 0x00538830  ; client_name(client), bare RET -> EAX
0052d3eb  PUSH EAX                       ; ... which becomes the first of those two words
0052d3ec  PUSH 0x0
0052d3ee  PUSH ESI
0052d3ef  CALL 0x00537860                ; client_player_unit(client, force=0), RET 8
0052d3f4  MOV ECX,dword ptr [EBP + 0x8]
0052d3f7  MOV EDX,EAX                    ; that client's unit
0052d3f9  CALL 0x00532400                ; serialize(game=ECX, unit=EDX), RET 8
0052d3fe  MOV ECX,dword ptr [EBP + 0xc]
0052d401  MOV dword ptr [ECX],0x1        ; the out word: somebody left
0052d407  MOV ECX,dword ptr [EBP + 0x8]
0052d40a  PUSH 0x0
0052d40c  MOV EDX,ESI
0052d40e  CALL 0x0052caf0                ; the disconnect path (client_save_send's drop)
0052d413  TEST EBX,EBX / MOV ESI,EBX     ; the walk continues after a drop too
0052d417  JNZ 0x0052d390
0052d41d  POP EBX
0052d41e  MOV EDX,dword ptr [EBP + 0xc]
0052d421  CMP dword ptr [EDX],0x0        ; the tail reads the out word back
0052d424  POP EDI / POP ESI
0052d426  JZ 0x0052d430
0052d428  MOV ECX,dword ptr [EBP + 0x8]
0052d42b  CALL 0x0052ca10                ; host_save_each_player, on the game object
0052d430  POP EBP / RET 0x8
```

## What the sweep decides

Per client, in list order through `+0x4a8`, with `now` read once before the walk and the gap being
`now - (client + 0x3d8)` as an unsigned word:

- a clock that is not past the stamp ends that client's turn;
- a flagged client (`client_flag_test(client, 4)`) whose gap is over 10000 ms and whose
  `+0x500` counts more than ten are dropped;
- otherwise any client whose gap is over 45000 ms, or whose `+0x504` is nonzero, is dropped.

Unflagged clients reach the second rule: the `JZ` at 0x3ae skips only the idle rule, and both rules
are still in front of a client that skipped the first. A drop then needs `DAT_00883d50` set; with it
clear the client stays however old its stamp is.

The three fields are not named anywhere else I read: net-join.md:983 says the pong path stamps
`+0x3d8`, and net-join.md:150 says S→C 0x70 sets `+0x504` through `FUN_005377a0`. What counts at
`+0x500` is not traced — the code compares it against ten unsigned (`JA`). net-join.md:984 already
says the sweep only bites under a realm; that holds, and this adds which of its three rules drops.

Two corrections to notes this pass contradicts:

- net-join.md's `FUN_00538670` row said this function "tests bit 0". The mask pushed at 0x52d396 is
  4, so the flag it reads is bit 2 of the status word. Fixed in place, in its own line of this commit.

## The two stack words serialize receives

The drop block passes four words to two calls and both callees pop only part of them:

1. `PUSH 0` at 0x52d3e2 reserves a word. `client_name` has a bare `RET`, so it stays where it is.
2. The name comes back in EAX and is pushed at 0x52d3eb, above that reserved word; the client and a
   zero force flag go below it, and `client_player_unit` (`RET 8`) pops those two.
3. That leaves `[ESP]` = the name and `[ESP + 4]` = the reserved zero, which is exactly what
   `serialize` (0x52d3f9, `RET 8`) reads as its two stack arguments after taking the game in ECX and
   the unit in EDX. The oracle's serialize log confirms both words: name, then 0.

The same trick sits in `FUN_0052ca10` at 0x52ca4b..0x52ca5a, which host-save-each-player.md and
tools/emu/host_save_each_player.py already read as "(name, 0)".

## The oracle

`cd tools/emu && .venv/bin/python host_idle_timeout.py --exe /path/to/game.exe --mutation-check`
(also `--count`, default 40; `--count 1` runs the fixed cases only, `--seed`). It hooks
`client_flag_test`, `client_name`, `client_player_unit`, `serialize`, the disconnect and
`host_save_each_player`, answers `timeGetTime` from its own import slot, lays out a client list with
the case's stamps, counts and state words, and diffs its call log entry by entry — each call's name,
arguments and answer — against a model written from the listing above, plus the out word and EAX.

EAX is part of the claim because the sweep leaves whatever the last instruction set did in it: the
flag answer after `client_flag_test`, the gap once the 45 s block runs (`MOV EAX,EDI; SUB EAX,ECX`),
or a callee's answer. Seventeen planted defects are caught, among them the mask being bit 0 instead
of bit 2, either limit standing in for the other, the packet count gating nothing, the state word
deciding the wrong way, the realm gate ignored, and the out word left at its entry value.

Checked against game.exe only; d2d has no counterpart yet.