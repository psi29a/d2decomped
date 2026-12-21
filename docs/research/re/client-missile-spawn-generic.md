# The generic client-missile spawn helper

`FUN_004cdc30` (`0x4cdc30..0x4cdd0d`, 221 bytes, `RET 0x1c`) is the
parametrised client-missile maker collision.md:2440 calls its "batch 10"
helper: fastcall **ECX** a unit, **EDX** a Missiles.txt row id and seven
stack words, which it hands to `FUN_004cd540` (the missile maker, cited
throughout missiles.md) as a zeroed block.

```
    ECX        the unit
    EDX        the Missiles.txt row id, stored to [EBP-4] on entry
    stack +8   x offset added to the unit's own x            (a1)
    stack +c   y offset added to the unit's own y            (a2)
    stack +10  block word [7], an x out slot the fill writes (a3)
    stack +14  block word [8], a y out slot the fill writes  (a4)
    stack +18  block word [0xb]                              (a5)
    stack +1c  block word [0xc]                              (a6)
    stack +20  block word [9], 0x1e when it is 0             (a7)
```

The section this document expands on sits at collision.md:2440; the
block layout it claims (`[0]` flag, `[1]` the unit or owner, `[4]` the row
id, `[5]`/`[6]` position plus offsets, `[7]`/`[8]` the fill's outputs,
`[9]` the flag word with its 0x1e default, `[0xb]`/`[0xc]` the last two
stack words) is what the oracle below confirms word for word.

## The reading

1. A null ECX answers 0 at once (the `JZ` at `0x4cdc3e`, jump target past
   the type read). Its one caller `FUN_004af2e0` does exactly that
   (collision.md:2470), which makes this a no-op call.
2. Otherwise the unit's own type word at `[ECX]` is read: type 0 or 1 keeps
   the unit itself for block word `[1]`; any other type runs `FUN_004639d0`
   with the unit in ECX — the owner accessor gfx.md:189 names, plain RET —
   and substitutes its answer. A null answer returns 0 (`0x4cdd03`).
3. The two out slots `[EBP+0x10]`/`[EBP+0x14]` are tested together at
   `0x4cdc66..0x4cdc70`: either zero runs `FUN_004c52e0` (**unit_target_point**,
   names.tsv) with the original unit in ECX, `&slot3` in EDX and a pushed
   `&slot4`, RET 4 — it writes x into the first out slot and y into the
   second. A null answer returns 0; after it either slot still zero returns
   0 (the recheck at `0x4cdc84..0x4cdc8e`). The target point itself was
   traced on 2026-12-14 (skills-frontier.md's "target point" rows).
4. The seventh stack word becomes the flag word: EDI keeps it or takes
   `0x1e` when it is 0 (`0x4cdc91..0x4cdc98`). Then a 0x5c-byte scratch at
   `EBP-0x60` is zeroed through the CRT memset `FUN_00681ef0` (the caller
   cleans `0xc`) and the block takes: `[0]` **0x521**, `[1]` the unit or
   its owner, `[4]` the row id from EDX, `[5]`/`[6]` the x/y getters
   `FUN_0045adf0`/`FUN_0045ae20` plus a1/a2 — each getter receives the
   original unit even on the owner path (the two `MOV ECX,ESI` at
   `0x4cdcad`/`0x4cdcc1`) — `[7]`/`[8]` the resolved out slots, `[9]` the
   flag word, and `[0xb]`/`[0xc]` a5/a6. The three failure exits answer 0;
   words `[2]`, `[3]`, `[0xa]` and `[0xd]..[0x16]` stay as the memset left
   them, zero.
5. `FUN_004cd540` (ECX the block) is called at `0x4cdcf5` and its answer
   is returned directly, untagged (collision.md:2462): the function adds
   nothing to it, a 0 from the maker staying 0.

## The oracle

`tools/emu/client_missile_spawn_generic.py` plants an 0x40-byte unit
stand-in whose type word picks the gate path, calls the function with seven
stack words and hooks five callees — the owner accessor, the target-point
fill (which writes its planted outputs through the frame's own out-pointer
slots), the two position getters, the memset and the maker. It compares the
ordered call log (with the frame's deterministic slot addresses for the
fill pointers), the 23-word block content and EAX on the three return
paths. The ten planted defects cover the skipped owner substitution, the
getter receiving the owner instead of the unit, the dropped post-fill
recheck, the fill condition widened to "both zero", swapped `[7]`/`[8]`,
the unapplied 0x1e default, the dropped row id, the wrong flag word, the
missing a1/a2 offsets and the maker's answer not propagated.

    cd tools/emu && .venv/bin/python client_missile_spawn_generic.py --exe /path/to/game.exe --mutation-check

No counterpart in d2d: collision.md's section records this helper as not
ported; the ported client missile makers are its parametrised instances.