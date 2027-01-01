# The warp slot room (`FUN_0066b1f0`) — game.exe 1.14d

`FUN_0066b1f0` takes no stack words and is a plain `ret`; the caller's struct
rides in EDI. One xref calls it, measured 2026-12-27: `0x66b350` in the
placement-search wrapper `FUN_0066b2b0`, which tests its EAX for zero and
falls through to the level's middle when it is. It is the "room with a warp
slot whose Warp isn't -1" step of drlg.md's "Spawn tiles and the start spot"
(drlg.md:1409, act1-end.md:881).

## The function

```
0066b1f3..0066b205  EAX = [EDI+0x10], the room-list head; a null head returns
                    straight away with EAX still 0
0066b213            EAX = the current record ([EDI+0x10] first, then [rec+0x24])
                    ; flags = dword at rec + 0x28
0066b21a..0066b27a  a record whose flags & 0xff0 is zero moves to the next one
                    (next at +0x24); a null next returns with EAX 0
0066b21c..0066b270  else the bit loop: ESI starts at 0x10 and doubles while
                    (ESI & 0xff0) != 0, so masks 0x10..0x800 are tested as
                    slot indices BL = 0..7 — drlg.md's `0x10 << slot` room
                    flags. A bit the record does not set is skipped.
0066b228..0066b24f  for each set bit: walk the override list at
                    [[EDI+0x1b4]+0x90] (node next link +0x44) comparing ECX =
                    [EDI+0x1d0], loaded once per bit, against the node's id at
                    +0; a node whose id is 0 is fatal (below); a matching node
                    answers at node+0x24 (`ADD EAX,0x24` at 0066b282).
0066b251..0066b25c  the list exhausted (or empty) calls FUN_0061e470 with no
                    words pushed and adds 0x68 — the level's own warp table.
0066b259..0066b263  EAX[index] != -1 ends the run: `MOV EAX,[EBP-4]` (the
                    record) at 0066b260, then the pops and RET; a word that is
                    -1 falls through to the next bit.
0066b287..0066b29f  the zero-id node: the message for id 0x1a2 comes from
                    FUN_00408090 (its push stays on the stack), goes with
                    0x6cc837 to the internal error FUN_00408a60 (which does
                    not return; `ADD ESP,0xc` then drops all three pushes) and
                    the process exits with -1 through FUN_00681e09.
```

So the first room on the list carrying a set warp flag whose slot word is
not -1 is returned in EAX, read from its matching override row or, when the
act's levels carry none for it, from the level's own table; both null-list
returns answer 0 and the wrapper treats that as "no warp room".

## Oracle

`tools/emu/warp_slot_room.py` runs `FUN_0066b1f0` as game.exe wrote it with
all helpers hooked as scripted black boxes — the error triple's three calls
logged, and FUN_0061e470 answering a planted padded buffer whose +0x68 holds
the fallback warp words. The oracle plants a context struct (room head at
+0x10, override container at +0x1b4, matched id at +0x1d0), room records,
override nodes with an id and eight words each, and calls the function with
the struct in EDI. Each case diffs the ordered log and EAX against an
independent model; fixed cases cover an empty list, a first-bit hit, two
records sharing one table (the chain link), a matched node whose word is -1,
the last window bit, a zero word being a hit while -1 is not, a zero-id node
whose run stops at the exit hook, slot 4 reachable only through the 0x10-based
window, and two set bits ending at the first one; random cases re-roll them.
`--mutation-check` plants eight defects in the model
(`the_chain_link_is_ignored`, `the_bit_window_starts_at_zero`,
`the_last_bit_is_skipped`, `the_slot_test_is_not_minus_one`,
`the_fallback_offset_is_lost`, `the_match_key_uses_the_decoy`,
`the_hit_continues_the_scan`, `the_zero_key_node_is_skipped`).
Verified 2026-12-27: 300 cases at the default count, and `--mutation-check`
at the default count and at `--count 1` on seeds 777 and 4242, every mutant
caught by a fixed case. No MPQs are read.