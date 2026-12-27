# Skills.cpp functions run against their oracles

Stock 1.14d's own code (Unicorn, tools/emu) for functions of
`.\SKILLS\Skills.cpp` that had a d2d port or a doc entry and no oracle.
Not the whole file: see "Not covered".

## The client's nova ring (FUN_004c70d0)

ECX the unit, EDX what the ring starts at; row, second row, skill, level,
velocity on the stack (`ret 0x14`). The request is 0x5c bytes: flags 3 (4
more with a velocity), the unit, the row, the start spot (a unit's path
coordinates, or +0xc / +0x10 of a type 2, 4 or 5 unit's +0x2c), then 64
calls of FUN_004cd540 with the aim from the client's own tables 0x6dacc0
(x) and 0x6dabc0 (y). For Missiles.txt row 0xb0 (diabfire), bit 0x4000 of
the flags flips before each call, so it is set on the first, third and so
on; FUN_004cd540 makes no light with it (0x4cd540's test of the flags).

The 64 aims are `rules::kNovaRing`, which d2d had from the server's tables
(tests/test_client_nova_ring.cpp). `Monster`'s diabfire ring darkens the
even ways (ai.cpp), as the flags here; that line was read, not run.

Checked: `tools/emu/client_nova_ring.py` (600 rings; `--mutation-check` 6
ways). Not run: a second row (FUN_004c7000, stubs.md).

## The item skill entries (FUN_00647320)

Stdcall: unit, item id, skill, level, charges, remove (`ret 0x18`). Only a
player with a skill list, a level above 0 and a skill in the table. One
entry per (item id, skill):

- A grant appends a 0x40-byte node at the list's end: +0 the row, +8 the
  row's byte +0x10 when 7, 8, 10, 11 or 18 else 10, +0x28 the level, +0x38
  the charges, +0x34 the item id, +0x3c 1. An entry already there takes the
  new level and charges.
- A remove first sends the left or right hand back to skill 0
  (FUN_00643bc0 / FUN_00643c50 with -1) when its node is this item's entry
  of this skill, clears the used skill (+0x10) when it is this skill of any
  item, then unlinks and frees the entry.

Checked: `tools/emu/item_skill_grant.py` (3000 sequences on a made-up list
and table; `--mutation-check` 6 ways). d2d's `charged_skills` gives the same
entries in the same order for one grant per (item, skill)
(tests/test_item_skill_grant.cpp, 200 frozen runs).

**A repeat differs, not changed.** An item with two stat 204 entries of one
skill at different levels: each grant here overwrites, so the last granted
stands; `charged_skills` keeps the item's first. The order the stat hook
(0x55b800) makes those grants in isn't traced, nor whether any 1.14d item
can roll the pair.
