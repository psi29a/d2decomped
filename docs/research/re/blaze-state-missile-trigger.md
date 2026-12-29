# Blaze state missile trigger `FUN_004e3ab0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x4e3ab0..0x4e3c43` with Ghidra headless (Disasm, 2026-12-21).
`XrefsTo 0x4e3ab0` the same day found one call site: `FUN_004807c0` at `0x4807d6`,
the walk-step wrapper collision.md's "per-type dispatch targets" section already
describes — state `0xd` set calls this function, state `0x16` calls the sibling
spiderlay_missile_trigger (`FUN_004e2d40`). skills.md:1751 names the server side of
the same recipe: Blaze's do-func runs "under state 13 blaze, the skill and level
from the state's stats 0x15e / 0x15f". The name below is the one the tracing agent
chose.

```sh
cd tools/emu
.venv/bin/python blaze_state_missile_trigger.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004e3ab0` | `blaze_state_missile_trigger` | ECX the unit, no stack words, plain RET. Under path flag 8 and a state-`0xd` stat list: skill and level from stats `0x15e` / `0x15f`, the Skills.txt row's cltmissilea..c (`+0xea`/`+0xec`/`+0xee`) select one through the unit RNG, then a `0x5c` record (type `0x21`, position at `+0x14`, skill and level at `+0x2c` / `+0x30`) goes to make missile | `game::blaze_fire` (player_shows.cpp; tools/emu/client_shows.py `blaze_fire`), once for each fire the server's twin `FUN_005c9d90` lays |

## The disassembly

```text
004e3ab0 PUSH EBP / 004e3ab1 MOV EBP,ESP / SUB ESP,0x68 / PUSH ESI / MOV ESI,ECX
004e3ab9 MOV EAX,[ESI+2c] / TEST / JZ tail                  ; no path: nothing runs
004e3ac4 PUSH EAX / 004e3ac5 CALL 6505c0                    ; path_flag_8(path)
004e3aca TEST EAX,EAX / JZ tail                             ; flag gate, EAX the answer
004e3ad2 PUSH EDI / PUSH 0xd / PUSH ESI / 004e3ad6 CALL 6256b0   ; the state's stat list
004e3adb MOV EDI,EAX / TEST / JZ tail                       ; a null list ends it
004e3ae5 PUSH EBX / PUSH 0 / PUSH 15e / PUSH EDI / CALL 625d00   ; stats 0x15e (skill)
004e3af3 PUSH 0 / PUSH 15f / PUSH EDI / CALL 625d00         ; and 0x15f (level)
004e3b0a JLE tail / 004e3b16 CMP EBX,[[744304]+ba0] / JGE tail   ; skill in (0, count)
004e3b22 TEST EAX,EAX / JGE +5 / MOV [EBP-4],1              ; a negative level word -> 1
004e3b2f CALL 45c4b0                                        ; skill_row: native base+id*0x23c
004e3b38 JZ tail / 004e3b3e MOVSX EAX,[EDI+ea]              ; cltmissilea
004e3b53 CMP EAX,[[744304]+b6c] / JGE tail                  ; must be a live missiles row
004e3b5f PUSH ESI / CALL 620bb0                             ; the room getter
004e3b66 PUSH EAX / CALL 61ab00 / JNZ tail                  ; the IsTown-style gate
004e3b75 CALL 45adf0 / 004e3b7e CALL 45ae20                 ; the unit's x and y
004e3b83 PUSH 5c / LEA EAX,[EBP-68] / PUSH 0 / PUSH EAX / CALL 681ef0   ; zero fill
004e3b9c MOV [EBP-68],21 / [EBP-64]=unit / -54=x / -50=y    ; the record's fixed words
004e3bb2 MOVSX ECX,[EDI+ea] / 004e3bbc MOV [EBP-58],ECX     ; +0x10 starts as cltmissilea
004e3bbf CMP word[EDI+ec],0 / JL spawn                      ; b unset: the row stays a
004e3bc9 CMP word[EDI+ee],0 / JL select2                    ; c unset selects with mode 2
004e3bd6 MOV EDX,3 / CALL 45c390                            ; unit RNG: u = state*C + seed
       ; u % 3 == 0 -> +0x10 = b, == 1 -> c; the other answers keep a (spawn either way)
004e3c1c MOV EDX,2 / CALL 45c390                            ; u % 2 == 0 -> b, else a
004e3bf7/004e3c10/004e3c37 CALL 4cd540                      ; make missile on the record
       ; POP EBX / POP EDI / POP ESI / MOV ESP,EBP / POP EBP / RET at each tail
```

## What it does

The unit walks a path under state `0xd` (the blaze state, per skills.md's server
side) and this client-side trigger fires the queued skill's missile where the unit
stands. The stat list of that state carries the skill (`0x15e`) and its level
(`0x15f`); a negative level word is held to 1 while zero stays. The Skills.txt row
supplies the client missiles `+0xea..+0xf0`: cltmissilea must be a live Missiles.txt
row (count at `[0x744304]+0xb6c`, base and skill count at `+0xb98` / `+0xba0`), and
when b or c are also set the unit's own RNG picks one — mode 3 when both are, mode 2
when only b is. The pick runs `FUN_0045c390`, the unique-RNG LCG d2d already
verified: the 64-bit product of the state word at `[unit+0x20]` with `0x6ac690c5`
plus the seed word at `+0x24` replaces that pair (low dword first), and the modulo
runs on the whole 64-bit sum, not its low half. A town room stops the trigger before any
record is made.

The record is the make-missile shape skill-functions.md:40 documents — flags word
`0x21`, owner at `+0x04`, position x / y at `+0x14` / `+0x18` from the two position
getters `FUN_0045adf0` / `FUN_0045ae20`, the selected row at `+0x10`, skill and level
at `+0x2c` / `+0x30` — fed to make missile (`FUN_004cd540`). The record's `+0x10`
starts as cltmissilea even when no selection runs, so a state without b or c still
spawns its primary client missile.

A client in the room sees these alone, not the server's own `blaze` (srvmissilea):
`FUN_0053a500` gives a client each newly made unit in its rooms (`+0xc4` bit 4) but a
missile (type 3). `FUN_0059fee0` (packet 0x73) sends a ClientSend row's missile to a
client that comes into its room later, through `FUN_00571f90`; d2d shows that one the
client's fires instead.

## The oracle

`tools/emu/blaze_state_missile_trigger.py` runs the function on scripted units with
the ten callees hooked and two left native: `skill_row` and the LCG run against fake
data tables ([`0x744304`] points at a scripted block whose count, row-base and skill-
count words are per case). Observables: the ordered hook log, the exit answer of each
gate path, the unit's RNG pair after the run and ESP. Sixteen fixed cases cover the
the whole flow with each selector result, both mode-2 branches, the b-less row, both level
clamps and each gate; random cases draw gates, row words across the boundaries and
level words around zero.

```text
ok: 80 cases for FUN_004e3ab0 (blaze_state_missile_trigger)
mutation-check: 19 of 19 mutations caught   (--count 1 repeats it on the 16 fixed cases)
```

Run 2026-12-21, seed 20261221. The planted defects include swapping which stat feeds
the level, dropping a gate, inverting the town test, swapping x and y, reordering the
selector results, leaving the record's row slot uninitialised and dropping the RNG
seed word from the LCG sum.
