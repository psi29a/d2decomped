# SOURCE: the bounded string stores — game.exe 1.14d

Rows of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`): `Disasm`
over the function's own range, `DumpBytes` for its bytes and `XrefsTo` over the
function and over the destination global. Two blocks push three words, call the
bounded string copy with the source in `ECX` and answer 1, each with its own
global and its own size. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0051e3b0` | `bounded_string_store` | 22 bytes, one callee, no argument of its own: `PUSH 0x104`, `PUSH ECX`, `PUSH 0x881e60`, `CALL 0x4135d0`, `MOV EAX,0x1`, `RET`. The copy takes `(dst = 0x881e60, src = ECX, size = 0x104)` and cleans the three words (`RET 0xc` at `0x4135f5`); the block answers 1 whatever the copy gave. `XrefsTo 0x51e3b0` on 2026-12-09 lists `FUN_00521220` at `0x521291` and a site inside `FUN_00520e50` at `0x520f96`. | not compared |
| `FUN_00520630` | `bounded_string_store_2` | 22 bytes, one callee, no argument of its own: `PUSH 0x100`, `PUSH ECX`, `PUSH 0x882028`, `CALL 0x4135d0`, `MOV EAX,0x1`, `RET` — the sibling of the row above with its own global and a size of 0x100. `XrefsTo 0x520630` on 2026-12-09 lists one call, `FUN_005210f0` at `0x521101`. | not compared |

## `FUN_0051e3b0` (`bounded_string_store`)


22 bytes, `68040100005168601e8800e81052efffb801000000c3` with `cc` padding past
the `RET` (`DumpBytes 0x51e3b0 0x51e3c8 0x10`):

```
0051e3b0  PUSH 0x104
0051e3b5  PUSH ECX
0051e3b6  PUSH 0x881e60
0051e3bb  CALL 0x004135d0
0051e3c0  MOV EAX,0x1
0051e3c5  RET
```

`FUN_004135d0` is the bounded string copy of the sender family, which
[bnclient.md](bnclient.md) line 185 describes as `FUN_004135d0(dst, src, 0x100)`
with each string cut at 0xFF bytes and NUL-terminated; the size here is 0x104.
It reads `[EBP+8]` as the destination and `[EBP+0xc]` as the source and returns
through `RET 0xc` at `0x4135f5`, so the three words go with the return word.

`XrefsTo 0x881e60` on 2026-12-09 lists this push and one other use, in
`FUN_0051e6d0` at `0x51e89c`, which pushes the same address among seven words to
a callback reached through `ESI`; `FUN_0051e6d0` is called by `FUN_0051a9c0`
(the 0x06 STARTVERSIONING sender) and `FUN_00521dc0` (the 0x51 AUTH_CHECK sender)
([battlenet.md](../../design/battlenet.md) lines 51 to 70). What the stored string
holds is not established from the image, so the claim is the three pushed words,
the answer and the registers.

The oracle is `tools/emu/bounded_string_store.py`, with the copy hooked:

```
cd tools/emu
.venv/bin/python bounded_string_store.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
.venv/bin/python bounded_string_store.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The observables of a case are the call the hook saw (address, the answer the stub
gives, the `ESP` delta from the entry, the destination, the source and the size),
the six registers the block leaves besides those, the 0x20 bytes at `0x881e60`
(untouched while the copy is hooked), three source buffers and a scratch buffer
that stay put, the 0x40 bytes below and at the entry `ESP` (the three pushed
words and the `CALL` return word) and the `ESP` the `RET` leaves. The fixed
cases walk twelve register sets; the mutants cover the call record and its
words, the answer, the registers, the buffers, the stack windows and the `ESP`.
The `ok:` line prints the fixed-case count and each mutant prints a `caught`
line, so the totals are the ones the commands above print, not a hand count.

## `FUN_00520630` (`bounded_string_store_2`)

22 bytes, `6800010000516828208800e8902fefffb801000000c3` with `cc` padding past
the `RET` (`DumpBytes 0x520630 0x520648 0x10`):

```
00520630  PUSH 0x100
00520635  PUSH ECX
00520636  PUSH 0x882028
0052063b  CALL 0x004135d0
00520640  MOV EAX,0x1
00520645  RET
```

The shape matches `FUN_0051e3b0` word for word with two changes: the destination
is `0x882028` and the bound is 0x100, the size [bnclient.md](bnclient.md) line
185 gives for the strings of the game and chat requests. `XrefsTo 0x882028` on
2026-12-09 lists this push and one reference at `0x520650`, a site Ghidra leaves
without a function, and `XrefsTo 0x520630` lists the single call from
`FUN_005210f0` at `0x521101`.

The oracle is `tools/emu/bounded_string_store_2.py`, with the copy hooked and the
same observables as the first block: the call record (address, stub answer, `ESP`
delta, destination, source, size), the six registers, the 0x20 bytes at
`0x882028`, three source buffers, a scratch buffer, the stack windows and the
`ESP`. The fixed cases walk twelve register sets; the mutants cover the call
record and its words, the answer, the registers, the buffers, the stack windows
and the `ESP`. The `ok:` line prints the fixed-case count and each mutant prints
a `caught` line, so the totals are the ones the commands above print, not a hand
count.
