# inactive_unit_save

What a unit keeps in the inactive-room list when its room stops being active, `FUN_00542e10`,
traced against game.exe 1.14d and modeled by an oracle that runs the real bytes.

| Address | Name | Notes | Counterpart |
| --- | --- | --- | --- |
| `FUN_00542e10` | `inactive_unit_save` | EAX unit, stack game, RET 4 (the tail is `ret 0x4`); 32 bytes at `0x542e10..0x542e2f`, falling into the body `0x542e30..0x54307a` (587 bytes). A type-1 unit goes to `FUN_005421a0` and returns; otherwise it looks its act's list up by x then y, allocates a 0x18 node when the pair is new (line 0x22e) or reuses the one it found, links it in front of the node the scan stopped on, then stores a 0x34-byte record (line 0x244) on `node+0x10` | collision.md batch 28 traces the shape; this file pins its field offsets |
| `FUN_00542e30` | `inactive_unit_save_body` | The `JNE` target at `0x542e1c`, i.e. the same body below the type-1 dispatch (`0x542e30..0x54307a`, 587 bytes), not a call target (XrefsTo finds one conditional jump) | same model; both entry points are declared in the oracle |

## Evidence

`objdump -d -M intel` over `0x542e10..0x542e2f` (the 32-byte entry) and `0x542e30..0x54307a` (the 587-byte body) on 2026-12-15, cross-checked with Ghidra's
decompilation of the same two ranges and with a run of the oracle below. XrefsTo on `0x542e30`
returns only the conditional jump at `0x542e1c`. Both return sites are `ret 0x4`, which is how
the two stack words this call leaves behind are accounted for.

Three facts that fix what the decompilation left open:

- The record's x and y come from `unit+0x2c`: types 2, 4 and 5 read the static words at
  `path+0xc` and `path+0x10`, other types go through the path accessors, which read
  `path+0x2` and `path+0x6`, or zero when there is no path.
- The mode word of a type-2 object is moved to 2 by two byte tests on the objects row
  (`+0x109` zero with `+0x141` nonzero) taken from `d2d_objects_row(unit+4)`; the value stored
  is that word afterwards.
- The shrine branch runs only when `FUN_00621b00` answers nonzero, and then splits two
  `FUN_005415a0(5)` answers: the high half of the first at `+0x20`, the low word of the second
  at `+0x24`. A zero answer stores the GUID for class ids `0x3b`, `0x3c` and `0x64`, or the byte
  at `unit+0x78` otherwise.

## What it does

The scan runs from the head of `game+0xd8 + act*4` down the `+0x14` links. An equal-x node with
a different y does not stop the walk; it stops on the first node whose x is smaller than the key,
and an exact (x, y) pair reuses that node. Otherwise a new node takes the found node's place, its
`+0x14` pointing at the stopped node itself (for key `(11, 1)` with head `(10, 2)`, at the old
head, not at what follows it). With no parent in front of it the act's head word moves instead. A type-4 unit hands
that node to `FUN_00541b10` and stops there.

The record is zeroed, then `+0` and `+4` take the path coordinates, `+8` the unit type, `+c`
the class id from `unit+4`, `+10` the mode word, `+14` the game frame at `game+0xa8`, `+18` and
`+1c` the two flag words at `unit+0xc4` and `+0xc8`. Type 0 also stores its GUID at `+0x20`.
Type 2 adds the objects-row byte from `unit+0x14 + 4` at `+0x28`, the object's level at `+0x2c`
and one of the three values above at `+0x20`/`+0x24`. The last word, `+0x30`, holds the node's
previous record pointer, which is what makes several records chain off one node. Finally the
node takes the new record at `+0x10`, in place of the one it held.

## What belongs to it

The lookup mirrors `inactive_node_find_or_add` (`FUN_00541d20`), which uses line 0x424 for its
nodes; this function allocates inline at lines 0x22e and 0x244 instead. Its two callers are the
room sweeps at `005431f0` and `005433f0`. `object_txt_167_bit0` (`FUN_00621b00`) is the flag test
on the shrine branch, and `FUN_005415a0`, `FUN_00620bb0`, `FUN_0061a1b0`, `FUN_006427f0` and
`FUN_00619730` keep their own behaviour out of this entry's scope. The d2d tree cites the address
in a comment in components/game/world/tick.cpp without porting it, so there is nothing to compare
here beyond the oracle.

## Oracle

    cd tools/emu && .venv/bin/python inactive_unit_save.py --exe /path/to/game.exe --count 200
    cd tools/emu && .venv/bin/python inactive_unit_save.py --exe /path/to/game.exe --mutation-check

The oracle runs `FUN_00542e10` on real bytes with the room, level and act accessors, the
coordinate writer, the allocator, `FUN_00541b10`, `d2d_objects_row`, the flag test and
`FUN_005415a0` stubbed (each answer from the case, each call logged). It plants a unit, a game,
an objects row, an optional path and the nodes of one act's list, then compares the
allocations' file pointer, line and bytes, the five list words, the planted nodes after the link
step, the unit buffer, ESP and the call log against a model transcribed from the disassembly.
`--mutation-check` plants eight defects in that model: swapped key words, an unrelinked parent,
a dropped node link, a dropped mode word, swapped flag words, a dropped frame word, a spark byte
taken from the mode, and a handoff given the unit instead of the node.