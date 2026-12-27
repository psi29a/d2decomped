# SOURCE: the 0x99 skill-on-a-unit message builder — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `005717c0`, the builder of the 0x99 "a skill on a
unit" item on the per-unit queue SUnitMsg.cpp keeps. Read from the disassembly (0x5717c0..0x571840,
`RET 0x10`) and its two callees; run by `tools/emu/unit_msg_skill_target.py` (`--mutation-check`). Re-check
with `"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x5717c0 0x571840`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005717c0` | `unit_msg_skill_target` | ECX the unit, EDX a word that goes into the record at +8; stack: a byte (+8), another byte (+0xc), a dword (+0x10) and a byte (+0x14). `FUN_0040b430` takes 0x14 bytes for the pool at `[unit+8]`, tagged with the string at 0x6e1534 (`.\UNIT\SUnitMsg.cpp`) at line 0x284 and flag 0. The record gets +4 the opcode byte 0x99, +8 the word from EDX, +0xa and +0xb those two bytes, +0xc the third as a dword, +0x10 the fourth's low byte and +0 the zero dword; +5..+7 and +0x11..+0x13 are never written. The record becomes the head at unit +0xec while that word is null, a non-null old tail at +0xf0 takes it in its first dword, and +0xf0 takes the record. `FUN_0064c040` runs with the unit pushed and its answer is the return value. One call site (XrefsTo, measured 2026-12-22): `FUN_005fdca0` at 0x5fdd40 | not compared with d2d yet |

## The record's fields

net-packets.md:337 lists this builder's packet as "skill id, skill level, target type, target GUID, a byte";
the disassembly says only where each word comes from, so the mapping is left to that table. Two details of
the stores are worth reading off the code rather than inferring:

* The two byte stores at 0x5717ec and 0x5717f2 come **before** the id store at 0x571802, so a wider id write
  would cover them again; the real one is a word (`MOV word ptr [EAX + 0x8],DI`), which leaves them.
* Both `MOV DL` instructions leave EDX holding the low byte of the stack word they read, so EDX at the return
  is that last byte and not an argument. ECX holds the old tail word, the last load before the notify call.

The owner of the allocation is `[unit+8]`, loaded only when the unit is not null, and the head read at
`[ESI+0xec]` happens on every path including the null one — so a null unit faults there rather than queuing
anything, which is why no case of the oracle passes one. The callers guard it (`FUN_005fdca0` returns early
on its own null unit).

## The queue fields

The head sits at unit +0xec and the tail at +0xf0, with the record's first dword as the link — the same two
fields the sibling builders use (unit-msg-queue-push.md, unit-msg-skill-at-xy.md). The head is stored only
while it is null; the tail is overwritten, and the block it pointed at takes the new record in its first
dword.

## What the oracle pins

A poisoned 0xCC block comes back from the hooked allocator, so every byte this builder does not write shows;
the record's bytes, both list ends and the old tail's first word are compared after the run, along with what
the allocator and the notify call were handed. Fixed cases cover an empty list, a head-only list, one with
both ends, an id wider than its field, third and fourth words wider than theirs, a unit with no pool and
every field zeroed; the rest are random. Twelve planted defects are each caught: the allocation's owner, its
line, the opcode byte, the id written as a dword, the two bytes exchanged, the third field written as a word,
the last written as a word, the record's own link left alone, the head replaced on a queue that has one, the
old tail not linked to it, the notify call dropped and ESP coming back short.

Run 2026-12-22: 1000 cases, the same twelve caught at `--count 1`, and 4000 random cases at `--seed 7`
agreeing.