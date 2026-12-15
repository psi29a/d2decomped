# SOURCE: the neutral-sound fade — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `004cb220`.
unit-sounds.md:503 reads it as the fade an attack applies: "Dying stops its own
playing sounds (FUN_004cb2c0); attacking fades its neutral (FUN_004cb220)."
collision.md:2577 names the resolve helper the walk uses and collision.md:2589
names `FUN_004ba790` as the stop-sound entry point, and collision.md:2594
records the unit `+0x78` node list as the head of the unit's own linked list of
active-sound nodes. This row adds the reading from the disassembly and the
oracle run. Read from the disassembly (153 bytes, 0x4cb220..0x4cb2b8), from
`FUN_00481890` (`sound_group_first_row`, names.tsv row 00481890: the group's
first row of the Sounds.txt-shaped table) and from `FUN_004b9be0`
(`sound_handle_voiced`, names.tsv row 004b9be0). Run by
`tools/emu/unit_neutral_sound_fade.py` (`--mutation-check`), which hooks the six
helpers the body calls, seeds a unit, its sound-set record and a chain of
active-sound nodes with scripted answers, and reads the call sequence and the
registers back after the run. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x4cb220 0x4cb2c0`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004cb220` | `unit_neutral_sound_fade` | Two stack words, the unit and a mode (RET 8), with the usual null-unit assert (line 0xc2c). `[unit+0x78]` heads the unit's active-sound node list, data at node `+0` and next at node `+4`. Per node the body takes the unit's sound set from `FUN_004ca410` and reads its word at `+0x68`, zero when the unit has no set, resolves the node's handle with `FUN_004b9ca0`, and reads `sound_group_first_row` of that index. A node whose row equals the set's word is in the unit's current group: in mode 0 it goes to `FUN_004ba790(handle, unit, 1)`, and in the other mode a node `FUN_004b9be0` calls voiced takes that same stop while an unvoiced one goes to `FUN_004b9ef0(handle, 0, 0, 6)`. EBX, ESI and EDI are pushed and popped once the list is non-empty, EDX ends as the unit after a stop and as zero after a fade, and the call returns 0. | not compared with d2d yet |

## The two modes and the voiced gate

The mode word decides at 0x4cb281. Mode 0 sends each matching node straight to
the stop entry point, which matches the reading of a unit losing its sounds
outright. The other mode asks `FUN_004b9be0` whether the sound speaks and only
then stops it: a spoken line is cut, and the rest are faded out through
`FUN_004b9ef0`, the fade music.md:27 describes as ramping a sound's volume to
now plus a number of ticks. The fade's four words are the handle in ECX, zero in
EDX and the stack pair 0 and 6, so the fade runs with a zero start value and 6
ticks.

An empty list skips the three pushes: the `JZ` at 0x4cb24e jumps to the `POP
EBP` at 0x4cb2b5, past the `PUSH EBX` / `PUSH ESI` / `PUSH EDI` at 0x4cb250 and
their pops at 0x4cb2b2. The walk then has nothing to do and returns 0.

## The group test

`FUN_00481890` turns a sound index into the first row of its group, so the
comparison asks whether the node's sound belongs to the same group as the unit's
current sound set. The oracle's scripted hook supplies zero for an invalid sound
index; the real helper's invalid-index path reads absolute address 0x60, and
`sound_group_first_row` expects a nonzero sentinel there, so that read does not
establish a zero result or a matching group.

## What the oracle pins

The oracle compares the call sequence with each call's ECX, EDX and stack words,
six registers, ESP at the `RET 8` and the value the call returns, over 32 cases at the default `--count` (run 2026-12-15: `tools/emu/unit_neutral_sound_fade.py --exe /path/to/game.exe --mutation-check` reports `ok: 32 cases`);
10 fixed cases leave the rest up to `--count` random with their own chain length,
row values, voices, mode and sound set.

The `--mutation-check` run prints one `caught` line per planted model defect, each
caught by the fixed cases alone: the
node list read at `+0x74`, the sound-set call dropped or aimed at a node's
handle, the set's group word read at `+0x64` or kept when the unit has no set,
the resolve and the row call each dropped or aimed at the wrong word, the group
test taken the other way, the walk stopping after the first node, the mode read
from the unit's first word or flipped, the voiced call dropped or aimed at the
sound index, its answer tested the other way, the stop's stack word taken as 0
or its two pointers swapped, the stop and the fade each dropped, the fade's two
stack words swapped and its EDX taken as the unit, EAX taken as the node-list
head, EDX taken as the unit at the end, and EBX, ESI and EDI taken as
clobbered.
