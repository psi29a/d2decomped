# The room-has-a-client gate, `FUN_00553160`

One-line summary: hands back whether the calling unit's room has a client — 1 when the
room word at +0x78 is nonzero, 0 for a zero count or a null room.

Verified on game.exe 1.14d (`sha256 631066c1…adaaf`) on 2026-12-23 with
`Disasm 0x553160 0x553180`, `Disasm 0x554900 0x554930` and `XrefsTo 0x553160` (two call
sites). The oracle is `tools/emu/room_has_clients.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python room_has_clients.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Behaviour | Port status |
| --- | --- | --- | --- |
| `FUN_00553160` | `room_has_clients` | Twenty-two bytes: pushes EAX (the unit) as the stack word of `unit_room`, calls it, and answers 1 exactly when the room's +0x78 client-count word is nonzero; a null room answers 0 through the early `ret` with ECX untouched, while the count path clobbers ECX with the answer | no counterpart (the spawn-path room test) |

## Disassembly

```
00553160  push eax                    ; the unit, as unit_room's stack word
00553161  call 0x620bb0               ; unit_room (names.tsv): RET 4, null asserts id 0x896
00553166  test eax,eax                ; a null room ...
00553168  jnz 0x55316b
0055316a  ret                         ; ... answers 0, with ECX untouched
0055316b  xor ecx,ecx
0055316d  cmp dword ptr [eax+0x78],ecx
00553170  setnz cl                    ; the client count at +0x78 ...
00553173  mov eax,ecx                 ; ... answers 1 when nonzero, 0 otherwise
00553175  ret
```

Stock bytes: `50 e8 4a da 0c 00 85 c0 75 01 c3 33 c9 39 48 78 0f 95 c1 8b c1 c3` (read
from the image on 2026-12-23).

## What +0x78 holds

`town-npcs.md` reads this word as the room's client count: a room with a client "room
+0x78, its client count, non-zero" goes to `FUN_00573780`, one without keeps its aidel
through `FUN_00553220`. The count itself is built up by the first-client path it quotes
(`FUN_0061a660` adds, +0x78 counted up at `0x61a6ef`).

## The call sites

XrefsTo on 2026-12-23 lists two sites, both branching on the answer with the same shape
(`Disasm 0x554900 0x554930`, 2026-12-23): `0x55490d` in `FUN_00554850` — the spawn step
that puts a flag-1 unit in its room (town-npcs.md) — runs `test eax,eax; jz 0x554924` to
`FUN_00553220` or falls through to `FUN_00573780`, and `0x554b4e` in `FUN_00554a30` runs
the same pair. Neither site reads anything but the zero test of the answer.

## How the oracle checks it

`tools/emu/room_has_clients.py` hooks `unit_room` to answer with a chosen room pointer,
reseeds that room's +0x78 word and the +0x74 word beside it per case — the fixed cases
cover a zero count, small and large counts, a high-half-only count and a null room — then
runs the stock body natively and compares the forwarded unit word, EAX, ECX, the other
registers and ESP against a model transcribed from the twenty-two bytes. Sixteen mutations
cover a dropped or doubled helper call, an unforwarded unit word, a false-positive null
room, an inverted test, the wrong offset, a word-wide read, an answer fixed at one, dropped
or clobbered registers and an off-by-one `ret`.