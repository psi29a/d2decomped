# A room, a level record byte, a stack argument and the layout word

`FUN_004dde00` (region 0x4dde00..0x4dde3a) takes one stack dword (`ret 4`) and returns 1 or 0 in EAX from three tests plus
the layout word.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x4dde00` | `level_row_byte_arg_layout_test` | One stack argument (`ret 4`). `FUN_004646a0()` zero: return 0. Otherwise `FUN_0061a1b0(room)` feeds `FUN_0061db70(level_id)`, whose result's byte at +9 must be non-zero; then the stack argument must be zero; then `FUN_004f5160()` (`DAT_0x7c8cb8`, the layout word) must equal 2. Only those three passing return 1, and no field of anything is written on either path. XrefsTo found no reference, and no absolute pointer to it in the initialised data sections (measured 2026-12-09) | no counterpart located; d2d routes its own events (`apps/d2d/frontend`) |

## The disassembly

```asm
004dde00  push ebp / mov ebp,esp
004dde03  call   FUN_004646a0                  ; the room getter; this call site sets up no argument
004dde08  test   eax,eax
004dde0a  je     exit                           ; an empty room value returns 0
004dde0c  push   eax
004dde0d  call   FUN_0061a1b0                  ; the room's level id
004dde12  push   eax
004dde13  call   FUN_0061db70                  ; the level's Levels.txt record
004dde18  cmp    byte ptr [eax+0x9],0x0        ; no null test before this read
004dde1c  je     exit
004dde1e  cmp    dword ptr [ebp+0x8],0x0       ; this function's own argument
004dde22  jne    exit
004dde24  call   FUN_004f5160                  ; mov eax,[ds:0x7c8cb8]; ret
004dde29  cmp    eax,0x2
004dde2c  jne    exit
004dde2e  mov    eax,0x1 / pop ebp / ret 0x4
exit:                                           ; 0x4dde37
004dde37  xor    eax,eax / pop ebp / ret 0x4
```

## What belongs to it

- `FUN_004646a0`: `mov eax,[ds:0x7a6a70]; test; call FUN_00620bb0`, or 0 when that pointer is empty. It takes no argument,
  so the bare `call` at 0x4dde03 matches its signature; automap.md:94 and cursor-units.md:417 use it for the player's room.
- `FUN_0061a1b0`: DUNGEON/Dungeon.cpp:208, the room's level id. It returns its own argument when that is zero, so a null
  room value would have produced a null level id here as well; the code stops at that value first (act1-end.md:870).
- `FUN_0061db70`: critters.md:12 calls it the level's Levels.txt record. Its body indexes `PTR_DAT_0x744304` with a stride
  of 0x220 bytes, bounded by the count at +0xc5c of that structure, and returns 0 for an index outside it or below zero.
- The byte at +9 of that record is the only part of it this function reads. What Levels.txt column it comes from was not
  traced here; nothing in this repo documents that field yet.
- `FUN_004f5160` returns `DAT_0x7c8cb8`, documented as the layout word by help-screen-close-release.md:13 and :49, where a
  value of 2 picks one of two screen layouts.

## How it is reached

Nothing reaches this code: XrefsTo lists no reference to 0x4dde00 and a scan of the initialised data sections finds no
absolute pointer to it (measured 2026-12-09). What its argument and that record byte would have been in real use is
therefore unknown; the code's own three tests are what this doc records.

## d2d

No counterpart found in the tree. The layout word has a ported reader on the video side, but this combination of a room,
a Levels row field and that argument does not appear there.

## Oracle notes

- `tools/emu/level_row_byte_arg_layout_test.py` hooks the four callees with per-case values: the room getter's result, the
  level id's return (computed from its own argument so it differs from it), a pointer to one of two fake records whose
  bytes at +9 and +10 the case sets, and the layout word read from `DAT_0x7c8cb8`.
- Both fake records stay in the observation: each case compares them against the block it installed, so a store past +9
  would fail the run. The event list carries which getters ran and with which argument.
- Nine mutants cover the room test inverted, the record byte test inverted, that byte read one field away, the argument
  test dropped and inverted, the layout read dropped, the layout test inverted, the layout compared against 1 instead of
  2, and the two exit constants exchanged; the run catches those nine on seeds 3, 5 and 7.

```sh
cd tools/emu
.venv/bin/python level_row_byte_arg_layout_test.py --exe /path/to/game.exe --mutation-check
```