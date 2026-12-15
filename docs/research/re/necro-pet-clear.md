# SOURCE: the necromancer pet clear — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `0056d840`, the pet
tail of the summon do-functions. Read from the disassembly (132 bytes) and
its five helpers; run by `tools/emu/necro_pet_clear.py` (`--mutation-check`),
which hooks each helper and the three error entries, records the words they
are handed and reads the object's +0xc4 and +0xc8 back after the run.
Re-check with `"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript
Disasm 0x56d840 0x56d8c4`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0056d840` | `necro_pet_clear` | ESI the unit, EDI the game pointer, ECX spilled by the prologue and ESP put back from EBP by the epilogue. A null unit reports line 0xfa8 and exits -1. `FUN_00554070` reads the pet id at unit[+0x14]+0x40 and `FUN_00552f60` looks the object up with the game in ECX, type 1 in EDX and that id on the stack; a miss clears the id. On a hit, object +0xc8 bit 8 set runs `FUN_00555600(game, object)` with the bit in EAX, and clear stores 0x4000000 into +0xc4 and runs `FUN_0057ccb0` with the unit and 1 on the stack. Both paths end at `FUN_00554040(unit, -1)`, and the value that call returns is the answer. Its one call site (XrefsTo, measured 2026-12-15) is `FUN_0056d8d0` at 0x56d8f5 | not compared with d2d yet |

## The callees

`FUN_00554070` and `FUN_00554040` are the necro pet id pair collision.md
batch 29 reads: the getter returns the dword at `unit[+0x14] + 0x40`, the
setter stores EDX there. collision.md names this function's two set sites
(0x56d89b and 0x56d8bb) and its get site (0x56d869) as "the necro-pet clear
and summon routines", which is what this row records.

`FUN_00552f60` is the object lookup collision.md "StartModeID" reads as
`FUN_00552f60(game, type, id)`, here with type 1. `FUN_00555600` is the free
collision.md names at the room list and at the unit teardown.
`FUN_0057ccb0` is the kill helper drops.md names; the two stack words here are
the unit and 1.

## What the oracle pins

Thirty-one planted model defects, each caught: the report line 0xfa9, the
report text one word on, the call-site address the getter of the line hands
back wrong, the exit code 0, the error path returning, the null guard
dropped; the getter dropped or given the game pointer, the lookup dropped or
given the unit as its game, type 2 or the id plus one; the free dropped or
given the unit in EDX or 0 in EAX; the flag read at bit 9, masked with 3,
read at +0xcc or the branch inverted; the +0xc4 store dropped, given 0x8000000
or aimed at +0xc8; the kill dropped or given the game pointer or 0; the id
clear dropped or given the game pointer or 0; the answer the setter's value
plus four; the two stack words left on the stack and EBP left moved. Fixed
cases cover a null unit, a miss, a hit with bit 8 set, a hit with bit 8
clear, a hit whose flag word carries bits 8 and 9 with +0xc4 already
0xffffffff, a hit whose bit 8 is clear with +0xcc carrying bit 8, a hit with
+0xc4 at 0xffffffff and a hit with a zero id and a zero game pointer; 24 more
are random at the default --count 32.

Two details the cases pin through the real code: the bit reaches the free as
EAX while EDX keeps the object, so the shift, the mask and the register pair
are three separate facts, and the epilogue resets ESP from EBP, so the stack
words the two callees take leave the run at the same ESP a plain `RET` would.