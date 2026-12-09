# Run a buffered AI action on the class-matched monsters of one act's rooms

`FUN_00573c00` (region 0x573c00..0x573cb0, 176 bytes) takes the game in ECX, a monster class id in EDX and two more
dwords on the stack (`ret 8`): a second class id at `[ebp+8]` and a level id at `[ebp+0xc]`. It answers nothing. It
turns that level id into an act index, walks the five per-act pointers at `game+0xbc`, and for each room of the acts
whose rooms carry the level id runs one buffered AI action on each monster whose class matches either given id.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x573c00` | `run_class_matched_monsters_in_act_rooms` | Fastcall (game in ECX, class id #1 in EDX; stack: class id #2 at `[ebp+8]`, level id at `[ebp+0xc]`, `ret 8`). Reads the act index from the level id via `d2d_level_act_index`, takes slot `act` of the five pointers at `game+0xbc`, gets that act's first room through `FUN_0061a180` and walks the rooms by their `+0x7c`. A room enters its unit walk when the level id is 0 (the comparison is skipped) or `d2d_room_level_id(room)` equals it. In each room's list at `+0x74`, chained by each unit's `+0xe8`: a unit passes when its type word at +0 is 1 and its class at +4 equals either id; then `FUN_005541b0(unit)` and `FUN_006259b0(unit)` must both return 0. For each survivor it fills one command record on its own stack with `FUN_005a7e60(unit, the align result, &record)` — a value the gate above just required to be 0 — and runs it through `FUN_005a7c20(game, &record, 1)`, the same pair act1-end.md documents for its idle and skill helpers. Writes no memory beyond its frame; ignores both call results. XrefsTo found no reference and a scan of the initialized data sections for absolute dwords found none (measured 2026-12-09) | none located; nothing in d2d cites it either |

## The disassembly

```asm
00573c00  push ebp / mov ebp,esp / sub esp,0x28 / push esi / push edi
00573c08  mov    edi,[ebp+0xc]     ; the level id
00573c0b  mov    esi,ecx           ; the game
00573c0d  push   edi
00573c14  call   d2d_level_act_index ; act 0..4 from the level id (fallback 0)
00573c19  movzx  eax,al
00573c1c  mov    eax,[esi+rax*4+0xbc]  ; this act's pointer; null ends the whole call
00573c25  jz     out               ; null slot: no rooms are walked
00573c2b  push   ebx / push eax
00573c2d  call   FUN_0061a180      ; the act's first room, then each +0x7c below
00573c32  mov    ebx,eax
room:
00573c38  test   edi,edi / jz walk ; level id 0 skips the room filter entirely
00573c3c  push   ebx
00573c3d  call   d2d_room_level_id
00573c42  cmp    eax,edi / jnz next_room ; a mismatched room keeps its list out of the walk
walk:
00573c46  mov    esi,[ebx+0x74]    ; the room's unit list; null goes to the next room
00573c50  cmp    dword [esi],1     ; type word: monsters only
00573c53  mov    edi,[esi+0xe8]    ; the next link, read before the checks run
00573c59  jnz    next_unit
00573c5b  mov    eax,[esi+4]       ; the class at +4
00573c5e  cmp    eax,[ebp-4] / jz act     ; class id #1 (EDX, saved at entry)
00573c63  cmp    eax,[ebp+8] / jnz next_unit        ; class id #2
act:
00573c6a  call   FUN_005541b0      ; the mode test; nonzero skips this unit
00573c71  jnz    next_unit
00573c74  call   FUN_006259b0      ; the alignment value; nonzero skips this unit
00573c7b  jnz    next_unit
00573c80  push   ecx               ; &[ebp-0x28], the record's home (lea just above)
00573c81  push   eax               ; that value, 0 on this path, into the mode slot
00573c82  push   esi               ; and the unit
00573c83  call   FUN_005a7e60      ; fills the record; its own result is not read
00573c88  mov    eax,[ebp-8]       ; the game back from the save at entry
00573c8b  push   1                 ; the flag
00573c90  push   edx               ; &[ebp-0x28], the same slot both calls share
00573c91  push   eax
00573c92  call   FUN_005a7c20      ; runs the record for the game; result not read
next_unit:
00573c97  test   edi,edi / mov esi,edi / jnz walk
00573c9d  mov    edi,[ebp+0xc]     ; restore the level id into EDI before the next room
next_room:
00573ca0  mov    ebx,[ebx+0x7c]
00573ca3  test   ebx,ebx / jnz room
out:      pop ebx (when pushed) / pop edi / pop esi / mov esp,ebp / pop ebp / ret 8
```

## What belongs to it

- `d2d_level_act_index` (monsters.hpp:1033 and shrines.cpp:148 cite it): the level id becomes an act index by a signed
  walk over five thresholds read at 0x6eb2f4..0x6eb304; dumped 2026-12-09 as {40, 75, 103, 109, 1024}, and the oracle
  re-reads them from the loaded image before each run. Below the first it returns 0 and so does the fallback past the
  last. The dword at 0x6eb2f0 itself is not part of that walk.
- `game+0xbc` is the array of five per-act pointers blocking-top20.md walks for its idle-room sweep, and act1-end.md
  records `FUN_006194a0` building it from `game+0x7c`. `FUN_0061a180` returns the act's first room (entry +0x10; the
  oracles blocking_top20.py, objgroups.py and monsters.py call it that way), and rooms chain through `+0x7c` exactly as
  in `d2d_gamedata_sweep_idle_rooms` (`FUN_0052d240`).
- `d2d_room_level_id` (ambient_dip.cpp:14, monsters.cpp:210): a room's level id. A null level id skips the comparison
  and lets each room through instead.
- `FUN_005541b0`: the mode test this file's neighbours already cite as "not once it's dying" (strike.cpp) and "(mode 0
  or 0xc)" (uniques.hpp). Read from its code: 1 when the unit is null, when byte +0xc6 bit 0 is set, when its type is
  neither player nor monster, or when a monster's mode at +0x10 is 0 or 0xc (a player's: 0 or 0x11); 0 otherwise. This
  function keeps the units that answer 0.
- `FUN_006259b0`: cited as "its alignment" in names.tsv (monster_count_2d0, level_monster_count_dec). It answers a
  value only for a unit with a nonzero word at +0x5c whose type is at most 1; this function keeps the units that
  answer 0.
- `FUN_005a7e60` and `FUN_005a7c20`: the command-record pair verified across components/game/fight/deaths.cpp,
  pets.cpp, act4.cpp and act1-end.md's helper list ("set mode NU via FUN_005a7e60 and FUN_005a7c20"). The record this
  function fills carries mode 0 here because the align result it passes is what the gate above just required to be 0.

## How it is reached

Nothing: XrefsTo lists no reference, and a scan of the initialized data sections for absolute dwords to this address
found none (both measured 2026-12-09). What the call would have been used for cannot be inferred from the code alone;
the mechanics above are what this doc claims.

## d2d

No counterpart located: the room walk, the class-pair match and the record/run pair exist in d2decomped separately
(gamedata.cpp's sweep, ai.cpp's record builders), but no port combines them the way this orphan does.

## Oracle notes

- `tools/emu/run_class_matched_monsters_in_act_rooms.py` hooks the six callees besides `d2d_level_act_index`, which
  runs unhooked (read-only) against a threshold table the harness asserts at startup; the room chain, the room level
  ids and both gate answers replay per case. Fixed cases cover a mixed act with one filtered-out room, the level-id-0
  bypass, a null slot for the computed act, an empty first room before a good one, a class-B-only match, and a level id
  above the last threshold; random extras fill the rest to the default count. The watched block confirms no writes outside
  the frame, ESP lands back on the caller's start after `ret 8`, and each build/run pair shares one record address.
  Seven mutants cover the dropped room filter, an inverted mode gate, a dropped align gate, a dropped type check, a
  dropped second class id, the level id passed as the record's mode instead of the align result, and a zero run flag;
  the run catches them at the default count and at `--count 1`.

```sh
cd tools/emu
.venv/bin/python run_class_matched_monsters_in_act_rooms.py --exe /path/to/game.exe --mutation-check
```