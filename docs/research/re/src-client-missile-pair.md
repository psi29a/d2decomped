# SOURCE: a client missile pair at a room object — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-08, read from
the local disassembly. `FUN_0046b4a0` sits among the client spawn rows of
`0x46b3c0..0x46bb90` (`client_spawn_at_unit_19`, `client_spawn_on_object` and
the rest in names.tsv, the last two described in [missiles.md](missiles.md)) and
is built from the same pieces: `0x463dd0` (`client_player`), `0x620bb0`
(`unit_roomtype`), `FUN_0065a620` (the room's near list, cited in missiles.md as
`FUN_0065a620(FUN_00620bb0(unit), 2, class)`), `FUN_0045adf0` and `FUN_0045ae20`
(the x and y of a unit, the pair [src-missile-at-unit.md](src-missile-at-unit.md)
reaches through `path_get_x` (`0x6488c0`) and `path_get_y` (`0x648900`)) and
`0x4cdb40`, the missile maker missiles.md describes as `ECX` a unit, `EDX` the
missile id and four stack words the callee pops (`ret 0x10`). The four last have
no names.tsv row and are cited by address. Re-check with `tools/ghidra/fn.py`.
The **d2d** column is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0046b4a0` | `client_missile_pair_at_object_20e` | Nothing is passed in: no stack word is read and `EAX` is not. `0x463dd0` (`client_player`) answers the client player, which is stored at `[ebp-4]` over the `ECX` the frame pushed at its first instruction, and a null one leaves through `MOV ESP,EBP` / `POP EBP` / `RET`. `0x620bb0` (`unit_roomtype`) is then called with the player as its one stack word (argument on the stack, cleaned by the callee, `ret 0x4`), and a null room leaves the same way. `FUN_0065a620` is called with the room, the type `1` and the class `0x20e` — three stack words, cleaned by the callee (`ret 0xc`) — and its answer goes to `ESI`; 0 leaves after a `POP ESI`. On the far path `ECX` takes `ESI`, `FUN_0045adf0` gives the entry's x into `EDI` and `FUN_0045ae20` its y into `EBX` (both plain `RET`s), and `0x4cdb40` runs twice with `ECX` the client player and `EDX` `0x25e` then `0x25b`, the four words pushed for each being `EDI` (x), `EBX` (y), `0` and `1`: the arguments are on the stack, cleaned by the callee (`ret 0x10`). Then bit 18 is set in the dword at `+0xc8` of the entry found (`OR dword ptr [esi+0xc8],0x40000`), `EDI`, `EBX` and `ESI` come back from the three `POP`s and the plain `RET` leaves the entry ESP + 4. The value returned is the second maker call's answer, and it is the zero answer the failing call gave on the three short paths. `XrefsTo 0x46b4a0` on 2026-12-08 lists no reference. Run: `cd tools/emu && .venv/bin/python client_missile_pair_at_object.py --exe /path/to/game.exe --mutation-check` | not compared |

## The reading

`FUN_0046b4a0` (0x46b4a0..0x46b519, 121 bytes, 41 instructions, read 2026-12-08
with `Disasm`, the counts the Ghidra run printed) is

    PUSH EBP; MOV EBP,ESP                 the frame, one local at [ebp-4]
    PUSH ECX                              the slot [ebp-4] is reserved here
    CALL 0x463dd0                         client_player, a plain RET
    TEST EAX,EAX; MOV [EBP-0x4],EAX       the client player, over ECX
    JZ 0x46b515                           no client player: leave
    PUSH EAX
    CALL 0x620bb0                         the player's room, RET 0x4
    TEST EAX,EAX; JZ 0x46b515             no room: leave
    PUSH ESI                              the saved ESI
    PUSH 0x20e                            the class asked for
    PUSH 0x1                              the type asked for
    PUSH EAX                              the room
    CALL 0x65a620                         RET 0xc, the room's near list
    MOV ESI,EAX                           the entry found
    TEST ESI,ESI; JZ 0x46b514             nothing found: leave (POP ESI first)
    PUSH EBX; PUSH EDI                    the two saved registers
    MOV ECX,ESI; CALL 0x45adf0; MOV EDI,EAX    the entry's x
    MOV ECX,ESI; CALL 0x45ae20            the entry's y, in EAX
    MOV ECX,[EBP-0x4]                     the client player again
    PUSH 0x1; PUSH 0x0                    level, skill
    MOV EBX,EAX                           EBX takes y
    PUSH EBX; PUSH EDI                    the y and the x
    MOV EDX,0x25e; CALL 0x4cdb40          the maker, RET 0x10
    MOV ECX,[EBP-0x4]; PUSH 0x1; PUSH 0x0; PUSH EBX; PUSH EDI
    MOV EDX,0x25b; CALL 0x4cdb40          the maker again
    OR dword ptr [ESI+0xc8],0x40000       bit 18 of the entry found
    POP EDI; POP EBX; POP ESI; MOV ESP,EBP; POP EBP; RET

`ECX` is pushed once, at the frame's first instruction, and the `MOV [ebp-4],EAX`
at 0x46b4ab stores the client player over that slot before the first `JZ`, so the
slot holds the player on the three paths that read it and 0 on the first one.
`EBX`, `ESI`, `EDI` and `EBP` are only saved and restored, and the plain `RET`
cleans nothing.

## The frame of the four paths

The watched region is the 0x40 bytes from the entry ESP - 0x30. The four paths
write these words (offset from the entry ESP):

| Path | Words left behind |
|---|---|
| no client player | -0x04 the saved `EBP`, -0x08 the 0 stored at `[ebp-4]`, -0x0c the client player call's return site |
| no room | -0x04, -0x08 the player, -0x0c the pushed player, -0x10 the room call's return site |
| nothing found | -0x04, -0x08 the player, -0x0c the saved `ESI`, -0x10 `0x20e`, -0x14 `1`, -0x18 the room, -0x1c the near call's return site |
| the two missiles | -0x04, -0x08 the player, -0x0c the saved `ESI`, -0x10 the saved `EBX`, -0x14 the saved `EDI`, -0x18 `1`, -0x1c `0`, -0x20 y, -0x24 x, -0x28 the second maker call's return site |

The entry ESP holds the return address the caller left, and the entry ESP + 4 is
where the `RET` leaves `ESP`. On the far path the four maker words sit at
-0x24, -0x20, -0x1c and -0x18 in the order the callee receives them (`x` lowest),
because the second maker call pushes over the first one's.

## The oracle

`tools/emu/client_missile_pair_at_object.py` runs game.exe's own code against a
model built from that disassembly:

```
cd tools/emu
.venv/bin/python client_missile_pair_at_object.py --exe "$D2_GAME_EXE" --count 300
.venv/bin/python client_missile_pair_at_object.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

It hooks `0x463dd0` with the 0 stack words it pops, `0x620bb0` with the 1 it
pops, `0x65a620` with the 3 it pops, `0x45adf0` and `0x45ae20` with the 0 they
pop and `0x4cdb40` with the 4 it pops; each answers one word of the case, and
the two maker calls answer the two words whose id they read in `EDX`, so the
model has to give back the second one. Each hook records the callee's name, the
`ESP` it is entered at against the entry ESP, the return address it reads from
the stack, `ECX`, `EDX` and the stack words it is entered with, which checks the
room passed to `unit_roomtype`, the room, the type `1` and the class `0x20e`
passed to `FUN_0065a620`, the entry passed to the two getters and the unit, the
id, the x, the y, the skill and the level passed to the maker. The case plants
four blocks — the client player's, the room's, the entry found's and a heap block
nothing may write — plus a 0x20-byte band under the frame, and reads back the
frame, the band and the three blocks, so a write into any of them shows; the
entry's block carries the flag word at `+0xc8`, which the model expects with bit
18 set on the far path.

The fixed cases put each of the three answers on 0, one per short path, and then
the far path with the entry's offset in its block at 0 and near its end, with the
two position words distinct and equal, with the two maker answers distinct and
with the second one 0, and with the flag at 0, `0x3ffff`, `0x40000` and
`0xffffffff`. The random cases take the three pointers found one half of the
time and one of them null a time in six; with seed 1 and `--count 300` the run
put 46, 37 and 56 cases on the three short paths and 153 on the far path (a
count from the case generator, 2026-12-08). `--mutation-check` prints one
`caught` line per defect it plants: the three null tests inverted, each of the
seven calls predicted as missing, the room argument, the two near-list words
exchanged or entered at another site, the two maker ids exchanged, the x and y
exchanged, the skill and level exchanged, the entry passed to the maker or the
player to the getters instead of the unit, a returned 0 and the first maker's
answer instead of the second's, one of the four saved registers or `EBP` not
kept, an `ESP` that leaves the return word behind, a frame slot dropped or given
another value, the flag not stored or stored as an assign, at another bit, at
another offset or at the start of the block, and a write into the heap block, the
client player's, the room's or the band.

Re-check the reading with `python3 tools/ghidra/fn.py 0046b4a0`. The size, the
caller and callee counts come from `python3 tools/gaps.py` (2026-12-08) and the
listing and the byte count from the Ghidra `Disasm` and `DumpBytes` runs of the
same day.