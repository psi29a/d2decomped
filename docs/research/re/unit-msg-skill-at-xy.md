# SOURCE: the skill-at-xy message builder — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `00571840`, the
builder of the 0x9a "skill at x, y" item on the per-unit queue SUnitMsg.cpp
keeps. Read from the disassembly (0x571840..0x5718bc, `RET 0x10`) and its
two callees; run by `tools/emu/unit_msg_skill_at_xy.py` (`--mutation-check`),
which hooks both callees, records the words they are handed, snapshots the
record and the two queue links inside the link hook and reads them back after
the run. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x571840 0x5718c0`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00571840` | `unit_msg_skill_at_xy` | ECX the unit, EDX the skill id; stack: level byte (+8), x word (+0xc), y word (+0x10), flag byte (+0x14). `FUN_0040b430` takes 0x14 bytes for the pool at unit +8, tagged with the string at 0x6e1534 (`.\UNIT\SUnitMsg.cpp`) at line 0x29b and the flag 0. The record gets +4 the constant byte 0x9a, +8 the skill id (EDI), +0xa the level byte, +0xc the x word, +0xe the y word, +0x10 the flag byte and +0 the zero dword. The record becomes the head at unit +0xec when that word is still null, a non-null old tail at +0xf0 gets the record in its first dword, and +0xf0 takes the record. `FUN_0064c040` runs with the unit pushed and its answer is the return value. One call site (XrefsTo, measured 2026-12-17): `FUN_005fdd60` at 0x5fddf2, the spot-cast helper that hands the caster, the skill, the level, x, y and the flag over (skills.md:2375) | not compared with d2d yet |

## The callees

`FUN_0040b430` is names.tsv's `alloc_checked(file, line, flag)`: the owner in
ECX, the size in EDX and the three stack words the callee pops. The string at
0x6e1534 reads `.\UNIT\SUnitMsg.cpp`, the file the queue item places this
function in, so the allocation is tagged with the unit-message source.

`FUN_0064c040` is the per-unit notify call other oracles hook with one stack
word (`ai_dialogue.py`, `cain_death_start.py`); here it receives the unit in
the word the builder pushes, and the value it returns is what the builder
hands back in EAX.

## The queue fields

The head sits at unit +0xec and the tail at unit +0xf0, with the record's
first dword as the link — the same fields the sibling builders use
(unit-msg-queue-push.md). The head is stored only while it is null, so a
queue with a head keeps it; the tail is overwritten, and the record it
replaces is reached through the link written first. The word at +0xec is
read with the unit in it on the null-unit path as well, so that path faults
and the cases pass a unit.

## What the oracle pins

Planted model defects, each caught: the allocation owner forced
to 0, the size 0x18, the line 0x29c, the flag 1; the opcode byte 0x99, the
next dword left at 1, the skill id plus one or masked to its low byte, the
level plus one or masked to 0x7f, x and y swapped, x or y masked to their low
byte, the flag plus one or masked to 0x7f, the untouched bytes +5..+7 and
+0x11..+0x13 zeroed; the head store forced onto a queue that already has a
head, the tail store dropped, the old tail link left at 0, the join dropped
on the empty queue; the notify call dropped, given the record in place of the
unit, or its answer plus one; EBX, ESI, EDI or EBP taken as clobbered. Fixed
cases cover the empty queue, a queue with a head and a null tail, a queue
with both ends, oversized words, a null pool, zeroed fields and a both-ends
queue with a large skill id and word-boundary x, y; the rest are random padding.