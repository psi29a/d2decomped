# The queued spiderlay missile trigger `FUN_004e2d40`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x4e2d40..0x4e2ec5`, 2026-12-18. collision.md:1472 cites this routine as the state-0x16 branch of
`FUN_004807c0` and leaves its effect untraced; skill-functions.md:201 documents the server twin
`FUN_005ce4f0`, which builds the same missile from the same eight direction bytes. This page re-reads
the client body byte by byte, ties the step table and the two signed offset tables to their
addresses, and ties the routine to its oracle.

```text
004e2d49  EAX = [ESI+0x2c] (the path) / JZ -> EAX = 0            ; EDI is still zeroed
004e2d5b  CALL FUN_006505c0 (path_flag_8) / JZ -> 0
004e2d68  PUSH 0x1 / EDX = 0xad / ECX = ESI / CALL FUN_006439f0  ; the skill node of id 0xad
004e2d76  PUSH EAX / PUSH ESI / CALL FUN_006442a0                ; skill_level(unit, node, 1)
004e2d7d  PUSH ESI / CALL FUN_00620bb0                           ; unit_room(unit)
004e2d89  EAX = [ESI] : type 2, 4 or 5 -> EDI = [path+0xc], EBX = [path+0x10]
          otherwise EDI = FUN_006488c0(path), EBX = FUN_00648900(path)
004e2e06  CALL FUN_00648810 (the byte [path+0x65])
004e2e0c  CALL FUN_0063e7a0 (the byte 0x745600 + that byte)      ; the direction 0..7
004e2e14  CL = (0xa, 0x8, 0x16, 0x14, 0x12, 0x10, 0xe, 0xc)[dir] ; the local array at EBP-0x1c
004e2e27  CALL FUN_0063e7e0 (b, &dx, &dy)                        ; two sign-extended table bytes
004e2e35  EDI += dx / EBX += dy
004e2e3c  CALL FUN_00463740 (room, x, y) / CALL FUN_0061ab00     ; JNZ -> 0
004e2e52  CALL FUN_00681ef0 (record, 0, 0x5c)                    ; the zero fill
004e2e6f  record +0x00 0x25 / +0x04 unit / +0x10 0x8f / +0x14 x / +0x18 y
          +0x1c x + 2*dx / +0x20 y + 2*dy / +0x28 3 / +0x30 level, the rest 0
004e2e93  CALL FUN_004cd540 (record)                             ; make missile, the answer kept
004e2ea7  CALL FUN_004b9a00 (0x726, unit, 0, 0, 0)               ; its answer is dropped
004e2ead  EAX = the missile answer / RET
```

ESI is the unit and there are no stack words: the body pushes ESI/EDI/EBX around the work and ends
with `MOV ESP, EBP; POP EBP; RET`, so EAX carries the missile handle and the sound call's answer is
overwritten. Both early exits return 0 with EDI still zeroed. The direction comes from the unit's
path node byte (`+0x65`) through the 8-way step table at `0x745600`, whose entries 0..63 hold 0..7
(measured at that address 2026-12-18: nodes 0..7 give 0, 8..15 give 1, and so on up to 56..63 giving
7). The direction then indexes the local eight-byte array, and `FUN_0063e7e0` (`lookup_signed_byte_pair`,
names.tsv) sign-extends `0x6ea998[b]` into the first output dword and `0x6ea978[b]` into the second;
the caller adds the first to x and the second to y, and stores `x + 2*dx`, `y + 2*dy` at `+0x1c` /
`+0x20`. The eight reachable `b` values and their pairs, measured at those addresses 2026-12-18:

| dir | `b` | dx (`0x6ea998`) | dy (`0x6ea978`) |
|---|---|---|---|
| 0 | `0xa` | −2 | −2 |
| 1 | `0x8` | 0 | −2 |
| 2 | `0x16` | 2 | −2 |
| 3 | `0x14` | 2 | 0 |
| 4 | `0x12` | 2 | 2 |
| 5 | `0x10` | 0 | 2 |
| 6 | `0xe` | −2 | 2 |
| 7 | `0xc` | −2 | 0 |

The x / y source follows the same static-path rule the record shape uses elsewhere
(collision.md:3041): unit types 2, 4 and 5 read the static path words `+0xc` / `+0x10` with signed
compares, other types read `path_get_x` / `path_get_y` (names.tsv, `FUN_006488c0` / `FUN_00648900`).
The room cell of the shifted point is passed to `FUN_00463740`, and a nonzero answer from
`FUN_0061ab00` (the IsTown-style gate, act1-end.md:773) ends the function at 0.

```sh
cd tools/emu
.venv/bin/python spiderlay_missile_trigger.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004e2d40` | `spiderlay_missile_trigger` | ECX the unit, no stack words, plain RET. Path at `+0x2c` or `path_flag_8` zero returns 0. Otherwise the skill node of id `0xad`, its `skill_level(unit, node, 1)` and `unit_room(unit)` are read; x / y come from the static path `+0xc` / `+0x10` for unit types 2, 4, 5 and from `path_get_x` / `path_get_y` otherwise; the path node byte `+0x65` goes through the step table at `0x745600` into the eight-byte array `(0xa, 0x8, 0x16, 0x14, 0x12, 0x10, 0xe, 0xc)`, and `FUN_0063e7e0` turns that byte into a signed (dx, dy) added to x / y. A nonzero `FUN_0061ab00` answer on the room cell of (x, y) returns 0; else a `0x5c`-byte record zeroed by `FUN_00681ef0` gets `+0x00` `0x25`, `+0x04` the unit, `+0x10` `0x8f`, `+0x14` / `+0x18` x / y, `+0x1c` / `+0x20` x + 2·dx / y + 2·dy, `+0x28` 3 and `+0x30` the level, is fed to `FUN_004cd540` (make missile) and then `FUN_004b9a00` queues sound row `0x726` for the unit with three zero words. EAX is the missile handle (XrefsTo: one call site, `FUN_004807c0` at 0x4807e9, measured 2026-12-18) | `game::spider_lays` (ai.cpp) lays the server's, shown to the client, and sets its sound, played by `Fight::flight_sounds`; the client's goes at velocity 3 (`+0x28`, flag 4), the server's at its row's Vel |

## What belongs to it

collision.md's `FUN_004807c0` section records the caller: after the stale path-target clear it tests
two states through `FUN_00639df0`, state 0xd calling `FUN_004e3ab0(unit)` and state 0x16 calling this
routine, then runs the per-frame walk step and answers "over" from that step's answer.

skill-functions.md:201 describes the server side of the same trigger, `FUN_005ce4f0`, reached from
`0x5a84bb` when the unit has state 22 (spiderlay): path flag 8, direction
`FUN_0063e7a0(FUN_00648810(path))` picking one of the bytes {10, 8, 0x16, 0x14, 0x12, 0x10, 0xe, 0xc},
`FUN_0063e7e0` turning it into (dx, dy), the level of the node, and a request carrying row `0x8f`
(spidergoolay) at the unit with `+0x28` 3 and skill `0xad` (SpiderLay). This routine is the client's
version of that recipe: the same node read, the same eight bytes, the same two tables, the same row
and level fields, spawned through `FUN_004cd540` instead of a server request, plus the sound row
`0x726`. The record shape matches the client missile spawn family already documented at
collision.md:2440 (`[0]` the flag, `[1]` the unit, `[4]` the row id, `[5]` / `[6]` the position and
`[7]` / `[8]` the shifted point) and at collision.md:3041, where the static-path rule for unit types
2, 4 and 5 is stated for the same `0x5c`-byte shape.

None of the callees carries a names.tsv row beyond `path_flag_8`, `skill_level`, `unit_room`,
`path_get_x`, `path_get_y` and `lookup_signed_byte_pair`: `FUN_006439f0` (the skill node by id),
`FUN_00648810` (the path node byte), `FUN_0063e7a0` (the step table read, cited by names.tsv's
`byte_at_7455c0` row), `FUN_00463740` (the room cell of a point), `FUN_0061ab00` (the IsTown-style
gate), `FUN_00681ef0` (the zero fill thunk), `FUN_004cd540` (make missile) and `FUN_004b9a00` (queue
a sound) are cited by the docs above and named here by address.

## Oracle

`tools/emu/spiderlay_missile_trigger.py` maps the PE image, hooks the fourteen callees (the node read
and the two table lookups run against the real image bytes; the fill thunk really writes its fill
byte), keeps a unit block and a path block, and calls the real function with ECX at the unit. The
model predicts the ordered hook log — including the 23 dwords of the missile record handed to
`FUN_004cd540` — the result and ESP. 21 fixed cases cover the dynamic and static position branches
(including a negative unit type against the signed compares), the two early returns, the null path,
each of the eight direction bytes and its (dx, dy) pair, and distinct answer values; 22 planted model
defects are each caught by a fixed case at the default count and at `--count 1` (run 2026-12-18).

## In d2d

The two missiles, the server's (`FUN_005ce4f0`, row Vel 1) and this one (velocity 3), are both made by
`spider_lays`. Both records hold 3 at `+0x28`, but only this one's flags (0x25, the server's
0x21) have the bit 4 that makes the constructors (`FUN_004cd540`, `0x59fa30`) read it.
The server's is `unseen`, with its hit 15 puddle: a client in the room isn't sent a new missile
(`FUN_0053a500`), so it only holds who steps in it. One who comes into the room later is sent it (both
rows are ClientSend, `FUN_0059fee0`); d2d shows that one the client's instead, as with Blaze. This one is a sight: AlwaysExplode, so at its
Range's end (`FUN_004d2d70`) its ExplosionMissile spidergoo is the puddle seen, further out than the one
that holds (tests/game/test_spider_goo.cpp).
