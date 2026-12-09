# A room theme selector that forwards to the furniture engine with choice 0

`FUN_005523c0` (region 0x5523c0..0x5523d9, 25 bytes) takes ECX and EDX in registers plus one stack dword (`ret 4`). It
forwards the three arguments to `FUN_00552200`, a room-theme furniture engine shared with its twin at 0x5523e0, with
EAX = 0 as the engine's choice value, and it answers 1 whatever that engine returns.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x5523c0` | `furniture_theme_select0` | ECX and EDX in registers plus one stack argument (`ret 4`). Pushes the stack argument, then EDX, then ECX; sets EAX = 0; calls `FUN_00552200` (`ret 0xc`, which pops those three dwords itself); answers 1 and discards the engine's result. XrefsTo found no code reference (measured 2026-12-09); the only pointer to this code is a slot of the room-theme table at 0x731e68 | none located in d2d; objgroups.cpp `open` carries the picker's own rolls instead (see below) |

## The disassembly

```asm
005523c0  push ebp
005523c1  mov  ebp,esp
005523c3  mov  eax,[ebp+8]              ; this function's own stack argument (a room record buffer)
005523c6  push eax                      ; so the engine sees, at [ebp+8..0x10]: ECX, EDX, then that buffer
005523c7  push edx
005523c8  push ecx
005523c9  xor  eax,eax                  ; choice value 0
005523cb  call FUN_00552200             ; ret 0xc over the three dwords
005523d0  mov  eax,1                    ; the engine's result is not read
005523d5  pop  ebp
005523d6  ret  0x4
```

## What belongs to it

- `FUN_00552200` (0x552200..0x5523ab, gaps row untouched, no callers but these two wrappers) is the engine both this
  function and its twin reach. Read from its disassembly on 2026-12-09: it returns at once when its choice value EAX
  reaches `[0x731eb0]` (= 2, a count sitting next to the table). Otherwise it steps the object seed once (the LCG at
  `FUN_00546fa0`, the same rng objrgn.cpp owns per objects.md:41), keeps the new low bit as parity, and takes the record
  at `DAT_0x731ea0[parity + choice*2]` through `FUN_00640e90` (`d2d_objects_row`). It then walks a span the first four
  dwords of the caller's buffer describe, using the record's words at +0xd0 and +0xd4 as its margin and step, asks
  `FUN_00550220` (the fits-style check components/game/objgroups.cpp:277 documents) about each spot, and calls
  `FUN_00555230` — the maker monsters.md and items.md describe — at each spot that passes and whose second argument is
  non-zero; a zero one hits its assert (`FUN_00408a60`, then the no-return exit). The four words of `DAT_0x731ea0`, read
  from data/global/excel/objects.txt through mpq-cat on 2026-12-09, are ids 104..107: the ArmorStand rows A3 and A4 and
  the WeaponRack rows W1 and W2. Choice 0 keeps the pair at index 0..1 (the two ArmorStands); its twin's choice 1 takes
  index 2..3 (the two WeaponRacks).

## How it is reached

Nothing calls this code: XrefsTo lists no reference, and scanning the initialized data sections for absolute dwords
found one pointer, the table slot at 0x731e94 (measured 2026-12-09). That table at 0x731e68 holds entries of eight bytes
(a flag word, then a function pointer); index 5 is this code's, and the picker `FUN_00552400` (ported in objgroups.cpp
`open`, bugs.md #37) dispatches through it only when its pick passes a count check that none of the stock Levels.txt
theme masks (8, 60, 48) passes. So in a plain 1.14d game this function does not run; bugs.md #37 records that the
picker's object-seed rolls still happen while the theme functions stay uncalled.

## d2d

No counterpart for the furniture spawn itself: objgroups.cpp `open` (line 1258) carries the picker's gate and its
seed roll, and points out that with the stock tables no theme function runs.

## Oracle notes

- `tools/emu/furniture_theme_select0.py` hooks the engine (`ret 0xc`, three stack dwords), so each call records the
  choice value in EAX, ESP at entry, and the three words that reached the engine's slots, then answers with a per-case
  value; the wrapper must still leave 1 behind. `machine.call` puts a distinguishable word in EAX first, so a model
  where the `xor eax,eax` is missing shows up as the wrong choice value.
- The argument buffer and a separate watched block are filled with non-zero patterns and compared afterwards: this
  function writes no memory of its own. Cases pair different ECX, EDX and buffer values so any mix-up or swap shows.
  Four mutants cover the missing zeroing, swapped register words, a dropped stack-argument push and a dropped engine
  call; the run catches them at the default count and at `--count 1`.

```sh
cd tools/emu
.venv/bin/python furniture_theme_select0.py --exe /path/to/game.exe --mutation-check
```