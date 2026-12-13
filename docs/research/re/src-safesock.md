# Src/Safesock.cpp field helpers — game.exe 1.14d

Small `SOURCE` functions in the `Src/Safesock.cpp` neighbourhood (`0x40e0b0`,
`0x40e1a0`, `0x40e1d0`, `0x40e200`), read from the disassembly of game.exe
1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`).  They are
small stdcall helpers over the safe-socket connection struct, no side effects
beyond their writes.  d2d has no counterpart (no Battle.net client).  The oracle
is `tools/emu/safesock_fields.py`; it runs game.exe's own code (no MPQs, no
files):

```sh
cd tools/emu && .venv/bin/python safesock_fields.py --exe /path/to/game.exe --mutation-check
```

It checks the executable hash, requires EIP at the return sentinel, and runs the
function over 1000 cases of random values plus a few fixed edge cases, then
plants mutants in the model of the function and requires each of them to be
caught.  The names are descriptive, chosen by the agent that traced them, not
game symbols.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0040e0b0` | `safesock_fields` | stdcall `ret 0x4`; this = ECX (a connection struct), EDX and the one stack argument are two out-pointers.  Stores `[this+0x30]` into `*EDX` and `[this+0x34]` into `*arg`, returns 1.  No side effects beyond the two writes.  Callers `FUN_0044a070` (0x44a0d3), `FUN_006bc3a0` (0x6bc48f) | no counterpart (as `socket_send_locked`) |

## `FUN_0040e0b0` (`safesock_fields`)

Twenty-five instructions: `PUSH EBP; MOV EBP,ESP; MOV EAX,[ECX+0x30]; MOV
[EDX],EAX; MOV ECX,[ECX+0x34]; MOV EDX,[EBP+0x8]; MOV [EDX],ECX; MOV EAX,1;
POP EBP; RET 0x4`.  This is a stdcall with `ret 0x4`: the connection struct
pointer is in ECX, EDX is the first out-pointer, and the one stack argument is
the second out-pointer.  It copies `[this+0x30]` into `*EDX`, then `[this+0x34]`
into `*arg` (the stack argument), and returns 1.  The only writes are the two
out-pointers; the connection struct is read-only.  Two callers use it to pull
two fields out of the connection struct: `FUN_0044a070` (at 0x44a0d3) and
`FUN_006bc3a0` (at 0x6bc48f).

The oracle allocates a fresh 0x40-byte struct per case, writes random values to
`+0x30` and `+0x34`, allocates two out-pointers, runs the function, and compares
EAX (must be 1) and both written words with the model.  Fixed cases include
0, `0xffffffff`, `0x80000000`, and a small pair; random cases fill the rest.
