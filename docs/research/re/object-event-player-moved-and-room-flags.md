# Object event 11: a red portal's twin in its hell, then both rooms flagged

`FUN_00581410` (region 0x581410..0x58148e, 122 bytes) is a fastcall with no stack argument of its own (plain `ret`):
the first argument (the game) travels in ECX and an object (a red portal) in EDX. It reads that object's room, derives
the destination level from the room's level id (0x6f -> 0x7d, 0x70 -> 0x7e, else 0x7f), has `FUN_0056cf40` make the
portal's twin there, flags the twin's data byte with the low bits set, and marks two rooms (bit 0x400000).

The names below (`d2d_gamedata_player_moved`, "mode byte", the file's and the oracle's names) come from a first
reading that took `FUN_0056cf40` for the room-population routine. Its decompile (re-read 2026-12-10) says otherwise:
`thiscall (game; object, destination, source)`, it finds the destination's type 0xb spawn tile through the act's
DRLG (`FUN_006427f0` act, `FUN_0061b060(drlg, destination, 0xb, &x, &y, 3)`), a free 3x3 spot round it
(`FUN_0064e7e0(room, &xy, 3, 0xbe11, 5)`), makes an object there (`FUN_00555230`), stores the source level in its
data byte +4 and links the two both ways (`FUN_00621ce0(object, twin)`, `FUN_00621ce0(twin, object)`), returning the
twin. The "mode byte" is the destination level: Abaddon, the Pit of Acheron, the Infernal Pit. The oracle checks the
instruction stream, not the callees' meaning, so it stands as is.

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

- `d2d_gamedata_player_moved` (0x56cf40) is the portal-twin maker above (d2d: `World::red_portal_made`, `twin_at`
  in components/game/world/travel.cpp). It returns NULL when the destination has no type 0xb spawn tile or the object
  can't be made, so from this caller a non-null twin is the normal result. When `obj` is nevertheless NULL, ESI carries that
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
a5q2.cpp follow at 0x6e19ec, whose relation to the table is not established here. Event 11's creation site is the
red portal's InitFn 12, `FUN_0054fe70` (table 0x731bc0 entry 12, objects.txt row 60 `PP`): on level 0x6f, 0x70 or
0x75 it sets the object's data byte +4 to 0x7d, 0x7e or 0x7f and, unless it already held that, queues
`FUN_005417d0(0xb, game frame + 1, 0, 0)` (0x54ffad). A scan for a literal first argument 11 misses it: the
decompile prints it as `0xb`. On the twins' levels it sets +4 back (0x7d -> 0x6f, 0x7e -> 0x70, 0x7f -> 0x75) and
queues nothing; the other cases (1 / 0x27, 4 / 0x26, 0x2e / 0x4a, 0x6d / 0x79) pair the quest portals.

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