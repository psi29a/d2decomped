# Object event 6: a chat node expires at its time, else the event comes back

`FUN_00581620` (region 0x581620..0x58167e, 95 bytes) is a fastcall with no stack argument of its own (plain `ret`):
the game travels in ECX and an object in EDX. It expires the chat node parked at the object's word +0xa4 when that
node's time has come, and while the time has not come it puts event 6 back on the queue for later.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x581620` | `object_event6_chat_expire` | Fastcall (game in ECX, object in EDX), plain `ret`. With a null object or a null +0xa4 word it does nothing. Otherwise: `time = FUN_006611d0(node)` (the node's word +4); when `time > [game+0xa8]` (unsigned) it requeues via `FUN_005417d0(6, time, 0, 0)`; else it frees the node with `FUN_006611a0([game+0x1c], node)`, zeroes +0xa4, calls `FUN_0064c040(object)` and ORs bit 0x100 into +0xc4. XrefsTo: one data pointer only, at 0x6e19c8 (.rdata) | entry index 6 of the object event table at 0x6e19b0, run by `d2d_events_run_class3` through `FUN_00586ad0` (game-frontier.md:68) |

## The disassembly

```asm
00581620  push ebx / push esi          ; EBX = ECX (game), ESI = EDX (object)
00581624  test esi,esi / jz end        ; a null object ends silently
0058162b  mov    edi,[esi+0xa4]        ; the node word
00581631  test   edi,edi / jz end      ; and a null node too
00581636  call   FUN_006611d0          ; cdecl: the node pushed; EAX = its word +4 (chat.md:101)
0058163b  cmp    eax,[ebx+0xa8]        ; the game frame at +0xa8
00581641  ja     requeue               ; unsigned: past the frame, the node lives on
00581647  push   edi / push [ebx+0x1c] ; (pool, node) — chat.md:38 frees a non-null node
00581648  call   FUN_006611a0
0058164e  mov    dword [esi+0xa4],0    ; the object forgets its node
00581658  push   esi / call FUN_0064c040  ; room-side reset (ret 4; may set bit 0x2000 at +0xc4)
0058165d  or     dword [esi+0xc4],0x100
0058166a  ret
0058166b requeue: push 0 / push 0 / push eax   ; id, time and two zeros (deepest first)
00581670  push   6                            ; the event's own id — this handler's table index
00581676  call   FUN_005417d0                 ; ret 0x10, four words; game/unit ride in ECX/EDX
```

## What belongs to it

- This is the object twin of `player_event6_chat_expire` (`FUN_00580b70`, player-frontier.md:150): the player event
  performs the same five steps on a unit's +0xa4 node against the same game words (+0xa8 frame, +0x1c pool). The
  shapes match instruction for instruction, and chat.md documents the node free (`FUN_006611a0`) and the time getter
  (`FUN_006611d0` reads the node's word +4) as chat-node helpers, so the object carries a chat node in the same slot.
- `FUN_0064c040` (ai-control.md:156 and five more doc rows) is the room-side reset the game runs when a unit stops
  being tracked by its room's active list; it may set bit 0x2000 at +0xc4 itself, which this handler does not read.
- The requeue pushes event id 6 with the node's own time, so the handler comes back exactly when the expiry lands.

## How it is reached

XrefsTo finds one reference and no call: a dword pointer at 0x6e19c8 in .rdata (dumped 2026-12-09), which is index 6
of the twelve-entry object event table starting at 0x6e19b0. `d2d_events_run_class3` runs class-3 event nodes through
the guarded dispatch `FUN_00586ad0`, which indexes that table by the node's event id word (game-frontier.md:68). No
site in the binary calls this function directly, and no queue of event id 6 for object-class units was located in the
Ghidra decompile dump (tools/ghidra/project) beyond what the dispatch implies; what parks a node at an object's
+0xa4 stays open.

## Oracle

`tools/emu/object_event6_chat_expire.py` hooks the four callees with per-case values and checks the event log plus the
two object words after the run: which branch the frame/time compare picks including the boundary itself, that the time
getter receives the node, that the free call carries the pool from game +0x1c and the node, that the reset runs before
the flag OR, that the released path zeroes +0xa4 and sets bit 0x100 while the requeue path leaves both words alone,
and that a null object or a null node word produces no calls. Seven mutants (compare inverted, boundary off by
one, pool/node swapped, reset dropped, wrong flag bit, requeue on the null-object path, requeue time from the frame)
are each caught at the default count and at `--count 1`.