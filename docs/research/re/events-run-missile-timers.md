# The missile-timer class runner

`FUN_00541240` (`0x541240..0x54131b`, 222 bytes, `RET 4`) is one of five
class runners the frame pump `FUN_005414d0` calls for each event block
(none of the five is named in names.tsv except the two below). Its own
null-callback default is `FUN_005adcc0`, and missiles.md:1286 — which
traced `005adcc0` as the missile-timer step of MissMode.cpp — cites this
runner's region as `EVENT_DispatchMissileTimers`; that label is where the
name below comes from.

```
    EAX        the event-node list head (null runs nothing)
    ECX        the game: its +0xa8 word is the current frame
    EBX        the event block; its +0xa18 word is the loop cursor
    stack +4   mode: non-zero timed, zero untimed
```

The siblings share this body shape and differ in their defaults:
`events_run_class0` at `0x540f60` defaults to `FUN_00581220`, the unit event
table `0x6e1810`; `FUN_00541060` defaults to `FUN_005a7f80`, which
merc-ai.md:181 shows running the monster table `0x6e2490[3]`;
`events_run_class3` at `0x541160` defaults to `FUN_00586ad0`, the object
event table `0x6e19b0`; and `FUN_00541320` (items.md:315, ported at
components/game/world/tick.cpp:356) defaults to `FUN_00562da0`, the item
timer of table `0x6e117c`. The pump reads each runner's untimed list from
the block (`+0xa04`, `+0xa08`, `+0xa0c`, `+0xa10`, `+0xa14` — this one the
third) and its per-index timed lists from the four arrays at `+0x4`,
`+0x104`, `+0x204`, `+0x304` and `+0x404`.

## The reading

1. A null list answers straight away (the test at `0x541259`/`0x5412bf`),
   the cursor word cleared first.
2. Timed mode keeps only the nodes whose frame word (`+4`) equals the
   game's `+0xa8`; an untimed run applies no filter. Each kept node takes its
   successor into the cursor slot before it runs, so the walk survives a
   callback that touches the list.
3. The node's flag word gains bit 0 (`OR` 1) while it runs — the running
   flag the drop helper `FUN_00540cd0` reads back through ESI (its head
   bytes are `movzx eax,[esi+2]`) — and then the node dispatches: its `+0x2c`
   callback with ECX the game, EDX the owner word at `+8` and the three
   pushed words byte at `[+0]`, `+0x14` and `+0x18`; a null callback falls
   through to `FUN_005adcc0` with the same two registers and one stack word
   (missiles.md:1286: the timer step, its argument ignored).
4. Bit 0 is cleared (`AND` 0xfffe at `0x5412a4`/`0x5412fb`) and the node is
   dropped through `FUN_00540cd0`: unconditionally in timed mode, and in
   untimed mode only when flag bit 3 (0x8) survived — a callback asking for
   its removal.

The function answers nothing: EAX is whatever the last callee left.

## The oracle

`tools/emu/events_run_missile_timers.py` plants an object with its frame word
(and a different word at `+0xa4`), a zeroed 0xa20-byte event block and up to
four chained 0x30-byte nodes with distinctive type, flag, frame-offset, owner
and argument words, runs the function once per case, and hooks its three
callees — the node callback (a real address stood in for), the timer default
and the drop. It claims the ordered call log, each node's final flag word
(bit 0 cleared by design), the cursor slot left at zero and EIP/ESP at
RET_MAGIC. The ten planted defects cover the dropped frame filter, the wrong
frame word, either mode's drop rule inverted, a filter leaking into untimed
mode, the running flag not cleared, the default receiving an argument word
instead of the owner, swapped dispatch arguments and the callback receiving
the block instead of the game.

    cd tools/emu && .venv/bin/python events_run_missile_timers.py --exe /path/to/game.exe --mutation-check

No counterpart in d2d: like `events_run_class0` (game-frontier.md), the
event-block machinery has no port; the item-timer runner beside it is the one
d2d keeps (components/game/world/tick.cpp).