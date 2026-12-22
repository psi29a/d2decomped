# SOURCE: client leave game teardown — game.exe 1.14d

Row of `build/gaps/functions.tsv` that carried status `cited` on 2026-12-17
(`python3 tools/gaps.py`): `0044c890` (153 bytes, one caller, one of them
ported per the gaps row) — act1-end.md:686 records "The client keeps one act
(DAT_007a0634) and swaps it on LoadAct (FUN_0044e100; FUN_0044c890 on leaving
the game)", collision.md:3847 names `0044c890` as the caller of the free-units
pass `FUN_004659c0`, and frontier-ring.md:89–91 lists `client_cels_free`,
`nop_473cf0`, `list_7b5668_free`, `view_free` and `client_end_free3` with this
function as their caller. The queue item that brought it here is BK731.
Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x44c890 0x44c930 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0044c890` | `client_leave_game_teardown` | 153 bytes, fifteen callees in a fixed order, plain `RET`, no prologue: `client_cels_free` (`FUN_00472bd0`), `palshift_free` (`FUN_00476fb0`) and the free-units pass (`FUN_004659c0`); then the client act pointer `[0x7a0634]`, when set, is pushed into the Dungeon act free `FUN_0061afd0` (the callee pops the word) and the global is zeroed whether or not the free ran; `spritecache_async_cancel` (`FUN_005ff3a0`), `client_end_6093e0` (`FUN_005fe070`) and the cache-end wrapper `FUN_00457420` with ECX zeroed; the view pointer `[0x7a0640]` goes into ECX for `view_free` (`FUN_00475fd0`) and the global is zeroed; `FUN_00456d80`, `nop_473cf0` (`FUN_00473cf0`), `list_7b5668_free` (`FUN_004758d0`) and `client_end_free3` (`FUN_004723c0`) run with ECX still the view pointer; then the word at `[0x7a0488]` is pushed into the heap free `FUN_00409c80`, `memset` (`FUN_00681ef0`) clears `0x7a0480..+0x80`, `ADD ESP,0x10` drops those four words, and the debug free `FUN_0040b3c0` frees the block at `[0x7a0638]` tagged `.\GAME\Game.cpp` line 0x599 (the callee pops both words); the call answers whatever that free answers. `XrefsTo 0x44c890` on 2026-12-17 lists one call site, `0x44f735` in `FUN_0044f360`. `tools/emu/client_leave_game_teardown.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md).

## `FUN_0044c890` (`client_leave_game_teardown`)

153 bytes, `0x44c890..0x44c928`, `e8 3b 63 02 00 e8 16 a7 02 00 e8 21 91 01 00
a1 34 06 7a 00 85 c0 74 06 50 e8 22 e7 1c 00 c7 05 34 06 7a 00 00 00 00 00
e8 e3 2a 1b 00 …` (`DumpBytes 0x44c890 0x44c931 0x10 /tmp/bk731-b.txt`):

```
0044c890  CALL 0x00472bd0                ; client_cels_free: frees and clears each set cel slot (frontier-ring.md)
0044c895  CALL 0x00476fb0                ; palshift_free: frees the PalShift.cpp lists (names.tsv)
0044c89a  CALL 0x004659c0                ; free-units pass (collision.md batch 22): stdcall, no args
0044c89f  MOV EAX,[0x007a0634]           ; EAX = the client act pointer
0044c8a4  TEST EAX,EAX
0044c8a6  JZ 0x0044c8ae                  ; a null act skips the free
0044c8a8  PUSH EAX                       ; the act free's argument, on the stack
0044c8a9  CALL 0x0061afd0                ; Dungeon.cpp act free (drlg.md); the callee pops the word
0044c8ae  MOV dword ptr [0x007a0634],0x0 ; zeroed whether or not the free ran
0044c8b8  CALL 0x005ff3a0                ; spritecache_async_cancel
0044c8bd  CALL 0x005fe070                ; client_end_6093e0
0044c8c2  XOR ECX,ECX                    ; the wrapper's argument: zero
0044c8c4  CALL 0x00457420                ; cache-end wrapper: lru_cache_end, spritecache_reset, then JMP FUN_00470290 (gfx.md)
0044c8c9  MOV ECX,dword ptr [0x007a0640] ; ECX = the stored view pointer
0044c8cf  CALL 0x00475fd0                ; view_free (View.cpp: FUN_004dcf30, then frees a block)
0044c8d4  MOV dword ptr [0x007a0640],0x0 ; zeroed whatever the pointer was
0044c8de  CALL 0x00456d80                ; the game's end (menu.md); "from leaving the game ... save, free" (automap.md); ECX still the view pointer
0044c8e3  CALL 0x00473cf0                ; nop_473cf0: returns at once (frontier-ring.md)
0044c8e8  CALL 0x004758d0                ; list_7b5668_free: walks DAT_007b5668, frees the nodes, clears the head
0044c8ed  CALL 0x004723c0                ; client_end_free3: the weather pools freed below
0044c8f2  MOV EAX,[0x007a0488]           ; EAX = the word at +8 of the draw-step block
0044c8f7  PUSH EAX                       ; word 1 of the four the ADD ESP later drops
0044c8f8  CALL 0x00409c80                ; heap free, cdecl: the block is the pushed word (Disasm 0x409c80 0x409cc0)
0044c8fd  PUSH 0x80                      ; words 2..4: memset(0x7a0480, 0, 0x80)
0044c902  PUSH 0x0
0044c904  PUSH 0x7a0480
0044c909  CALL 0x00681ef0                ; the CRT memset (cel-descriptor-draw.md)
0044c90e  MOV ECX,dword ptr [0x007a0638] ; ECX = the tagged block; automap.md reads it as the map seed
0044c914  ADD ESP,0x10                   ; drops the free's word and the memset's three
0044c917  PUSH 0x0                       ; tagged free's words: line 0x599, then 0
0044c919  PUSH 0x599
0044c91e  MOV EDX,0x6d5d1c               ; EDX = ".\GAME\Game.cpp" (net-join.md:807)
0044c923  CALL 0x0040b3c0                ; debug free (net-join.md:1022 convention); the callee pops both words
0044c928  RET                            ; EAX = the debug free's answer
```

## The four globals

- `DAT_007a0634`, the client act pointer (collision.md:3157 "the global act
  pointer"; act1-end.md:686: the client keeps one act and swaps it on LoadAct,
  `FUN_0044c890` on leaving the game). Read at `0x44c89f`; the act free runs
  only when it is set; the store at `0x44c8ae` zeroes it on both paths.
- `DAT_007a0640`, the stored view pointer (game-boot-init.md: `[0x7a0640]` the
  stored view pointer). Read into ECX at `0x44c8c9` for `view_free`, whatever
  it holds, and zeroed at `0x44c8d4`.
- `DAT_007a0488`, a word inside the 0x80-byte block at `0x7a0480` that boot
  clears (`game-boot-init.md`: a CRT `_memset` clearing `[0x7a0480..+0x80]`)
  and the client's draw step publishes into (`net-join.md:422`: `FUN_0044c930`
  stores into `DAT_007a0480`/`DAT_007a0484`). The word is pushed into the heap
  free, then the whole block is re-cleared by the `memset`.
- `DAT_007a0638`, the block boot allocates tagged with the string at
  `0x6d5d1c` and line 0x546 (`game-boot-init.md`: `FUN_0040b380` (string
  `0x6d5d1c`, pushed 0 and 0x546 — its answer goes into `[0x7a0638]`));
  automap.md reads the dword there as the map seed. This function passes it to
  the debug free tagged with the same string at line 0x599 and leaves the
  global as it was.

## The registers at the RET

The body writes EAX, ECX, EDX and ESP. At the bare `RET`: EAX holds the debug
free's answer, ECX the value read from `DAT_007a0638` and EDX the string
address `0x6d5d1c`; EBX, ESI, EDI and EBP pass through from the caller, and
ESP is the entry ESP plus the four bytes of the return address. The four words
the heap free and the `memset` were given stay on the stack until the
`ADD ESP,0x10` at `0x44c914`; the debug free's two words are popped by its
callee, so the `RET` sees a clean stack.

## The caller

`XrefsTo 0x44c890` on 2026-12-17 lists one call site, `0044f735 -> 0044c890`
in `FUN_0044f360`. `names.tsv` has no row for `FUN_0044f360`;
game-boot-init.md opens with "Its single caller is FUN_0044f360, the startup
path net-join.md follows", and frontier-ring.md ties the same function to the
leave-game path ("installed by `FUN_0044f360` (leaving the game)"). What gates
the call at `0x44f735` is not traced here.

## `FUN_004723c0` (`client_end_free3`)

33 bytes, `0x4723c0..0x4723e1`, no argument (`Disasm 004723C0..004723E5`,
2026-12-21):

```
004723c0  MOV ECX,[0x007a8a04]           ; the Environment Particles pool pointer
004723cb  MOV ECX,[0x007a89fc]           ; the Environment Splashes one
004723d6  JMP   0x006bca90               ; the Environment Bubbles one: a tail jump
```

The shared callee `FUN_006bca90` (`Disasm 006BCA90..006BCAE0`) zeroes the block
with the CRT `memset` (`FUN_00681ef0`: the block, 0, 0x120 — its caller's
`ADD ESP,0xC` drops those three words) and hands it to the debug free
`FUN_0040b3c0` with ECX the block, EDX the string at `0x6fc430`, which reads
`.\Src\DataArrays.cpp`, and two stack words, 0x4c then 0, which that callee
pops.

The three pointers are the pools `FUN_00472320` makes (`Disasm
00472320..004723C0`: name at `0x6d6d58`, capacity 0x100, record 0x28 into
`DAT_007a8a04`; `0x6d6d40`, 0x200 and 0x18 into `DAT_007a89fc`; `0x6d6d2c`, 0x80
and 0x18 into `DAT_007a8a00` — the three names read from the exe are "Environment
Particles", "Environment Splashes" and "Environment Bubbles"), so this frees them
in the order they were made. Its own reads of `[0x7a8a04]`, `[0x7a89fc]` and
`[0x7a8a00]` at `0x4723c0`, `0x4723cb` and `0x4723d6` leave them as they were;
`XrefsTo 007A8A04` lists one write, at `0x472334` in `FUN_00472320`, whose caller
`FUN_0044e200` is reached from `FUN_0044f360` (the startup path this file's last
section names).

## Reproducing

```
cd tools/emu && .venv/bin/python client_end_free3.py --exe /path/to/game.exe --mutation-check
```

The oracle hooks the two callees as recorders and runs `FUN_004723c0`'s own code,
diffing the ordered events, the three blocks and their guards, the three globals,
EAX, ECX, EDX, ESI, EBX, ESP and EIP against a model written from the
disassembly. Runs on 2026-12-21: `ok: 1000 cases` with the 14 planted defects
caught, and `--count 1` with the same 14 caught.

```
cd tools/emu && .venv/bin/python client_leave_game_teardown.py --exe /path/to/game.exe --mutation-check
```

40 cases and 35 planted defects, 6 of the cases fixed: the act and view
globals both set, both null, act set with view null, act null with view set,
a second both-set case with different sentinels, and a both-set case with an
incoming ECX of zero. The oracle hooks the fifteen callees as recorders —
each logs its address, the ECX and EDX at the call and the stack words above
the return address — and runs game.exe's own code for the body. Runs on
2026-12-17: the default count answers `ok: 40 cases` with 35 mutants caught,
and `--count 1` answers `ok: 6 cases` with the 35 mutants caught.