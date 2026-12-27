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
