# Object event 11: player_moved through a first argument, then both rooms flagged

`FUN_00581410` (region 0x581410..0x58148e, 122 bytes) is a fastcall with no stack argument of its own (plain `ret`):
the first argument travels in ECX and an object in EDX. It reads that object's room, derives one mode byte from the
room's level id, calls `d2d_gamedata_player_moved` through ECX with the object and both words, flags the returned
object's data byte with the low bits set, and marks two rooms (bit 0x400000).

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x581410` | `object_event_player_moved_and_room_flags` | Fastcall (first argument in ECX, object in EDX), plain `ret`. `room = d2d_unit_room(EDX)`; `level = d2d_room_level_id(room)`; mode byte 0x7d for level 0x6f, 0x7e for 0x70, 0x7f otherwise (a cmp/sub/jnz chain, no table); `obj = d2d_gamedata_player_moved(ECX, EDX, mode, level)` (thiscall, three words, `ret 0xc`); when `obj` is non-null the real code ORs the low byte of `d2d_object_data_5(obj)` with 3 and writes it back through `d2d_object_set_data_5`; then `FUN_0061aed0(d2d_unit_room(EDX), 0)` — the tail recomputes the first object's room — and `FUN_0061aed0(d2d_unit_room(obj), 0)`. Writes no memory of its own. XrefsTo: one data pointer only, at 0x6e19dc (.rdata) | entry 11 of the object event table at 0x6e19b0, run by `d2d_events_run_class3` through `FUN_00586ad0` (game-frontier.md:68); no direct caller found |

## The disassembly

```asm
00581410  push ebp / mov ebp,esp / push ecx / push esi / push edi
00581416  mov    edi,edx               ; the object survives in EDI
00581419  mov    esi,ecx               ; and the first argument in ESI
0058141b  call   d2d_unit_room         ; cdecl: the pushed EDI is its one word (ret 4)
00581421  call   d2d_room_level_id     ; stdcall: that room (ret 4), EAX = level
00581428  sub    edx,0x6f / jz mode7d  ; the two special levels
00581432  sub    edx,1 / jnz keep      ; 0x70 -> fall through to lea
00581437  lea    ecx,[edx+0x7e]        ; level 0x70: EDX is now 0, so ECX = 0x7e
0058143c mode7d: mov ecx,0x7d          ; level 0x6f
00581441 keep: push eax / push ecx / push edi   ; level, mode, object (deepest first)
00581448  call   d2d_gamedata_player_moved      ; thiscall in ECX, ret 0xc
0058144d  mov    esi,eax               ; ESI holds the answer from here on, NULL included
00581451  test   esi,esi / jz tail
00581454  call   d2d_object_data_5     ; its low byte is the data byte (Units.cpp 0xfe4)
00581459  or     al,3                  ; the real flag bits: three low ones
0058145b  mov    [ebp-4],al            ; one byte into a frame local
0058145e  mov    eax,[ebp-4]           ; the push takes the whole dword; upper bytes are residue
00581463  call   d2d_object_set_data_5 ; and it reads only the low byte (Units.cpp 0xfef)
00581468 tail: push 0 / push edi       ; room, on=0 — this pair feeds FUN_0061aed0's two words
0058146b  call   d2d_unit_room         ; the first object's room, computed again
00581471  call   FUN_0061aed0          ; ret 8 pops both words
00581476  push 0 / push esi            ; and the same pair for the returned object...
00581479  call   d2d_unit_room         ; ...which is NULL when player_moved gave none (see below)
0058147f  call   FUN_0061aed0
00581484  pop edi / pop esi / mov esp,ebp / pop ebp / ret
```

## What belongs to it

- `d2d_gamedata_player_moved` (0x56cf40, d2d verified against components/game/gamedata) is the routine that brings
  the rooms around a moved player up and grows their spawns (drlg.md:1421, monsters.md:168). Its NULL-return path
  keys on the mode word being zero; the bytes above carry only 0x7d, 0x7e or 0x7f, so from this caller a non-null
  object is the normal result (read from its decompile 2026-12-09). When `obj` is nevertheless NULL, ESI carries that
  NULL into the second tail `d2d_unit_room`, which asserts at line 0x896 in real code; the oracle hooks it and records
  the NULL argument instead.
- `FUN_0061aed0(room, on)` (ret 8) is the only caller of `d2d_room_flag_400000` (unnamed-frontier.md:319): with `on`
  zero it ORs bit 0x400000 into `[room+0x10]+0x28`, and clears it otherwise. Both tail calls pass zero, so both set.
- The data byte written back is the object's data byte +5 with bits 0-2 forced on — the same "|= 3" shape units.md:64
  describes for this accessor pair.

## How it is reached

XrefsTo finds one reference and no call: a dword pointer at 0x6e19dc in .rdata (dumped 2026-12-09), which is index 11
of the twelve-entry object event table starting at 0x6e19b0. `d2d_events_run_class3` (names.tsv, events_run_class3)
runs class-3 event nodes through the guarded dispatch `FUN_00586ad0`, which indexes that table by the node's event id
word and calls the entry with the registers carried through (game-frontier.md:68). The neighbouring entries are
described elsewhere: events 0 and 1 in act1-end.md:800, event 4 (traps) and event 7 (quest objects) in objects.md,
event 8 in objects.md's fissure section. Three null dwords end the table; quest source-path strings for a5q1.cpp and
a5q2.cpp follow at 0x6e19ec, whose relation to the table is not established here. No creation site for event id 11
was found by scanning the Ghidra decompile dump under tools/ghidra/project for `FUN_005417d0` calls whose first
argument is 11 (measured 2026-12-09); what feeds this handler stays open.

## Oracle

`tools/emu/object_event_player_moved_and_room_flags.py` hooks the six callees with per-case values and checks the
event log: which object each `d2d_unit_room` receives (including the tail's repeat for the first object and, on the
NULL path, NULL itself), that the level call gets the first room, the mode byte the real cmp/sub/jnz chain produces at
both special levels and the default, the argument order of the player_moved call, the data-byte OR done by the real
instruction stream (`(data & 0xFF) | 3`, compared through the low byte because the pushed dword's upper bytes are
frame residue), the skip of both accessors when the object is NULL, and that both flags carry on=0. Seven mutants
(mode mapping at the first level dropped, the two picks swapped, accessors running on the NULL path, the second flag
retargeted to the first room, the tail dropped, player_moved's unit and mode traded, the flag argument made 1): each is
caught at the default count and at `--count 1`.