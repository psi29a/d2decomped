# SOURCE: the unit message queue push — game.exe 1.14d

Two functions traced here, `build/gaps/functions.tsv` rows `00571a10` and
`00571c60`: a push and a post onto the queue SUnitMsg.cpp keeps per unit.
The push is read from the disassembly (129 bytes, a plain `RET`) and its two
callees; run by `tools/emu/unit_msg_queue_push.py` (`--mutation-check`),
which hooks both callees, records the words they are handed and reads the
node and the two queue links back after the run. The post (110 bytes,
`RET 0x8`) runs by `tools/emu/unit_msg_queue_post.py` (`--mutation-check`)
with the same rig shape. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x571a10 0x571a90`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00571a10` | `unit_msg_queue_push` | ECX the unit, EDX a message byte. `FUN_0040b430` takes 0x14 bytes for the owner at unit +8, tagged with the string at 0x6e1534 (`.\UNIT\SUnitMsg.cpp`) at line 0x2d9 and the flag 0. The node is zeroed over its five dwords, then +4 gets the constant byte 0xab, +8 the low byte of the unit's first dword, +0xc the unit's dword at +0xc and +0x10 the low byte of EDX. The node becomes the head at unit +0xec when that word is still null, a non-null old tail at +0xf0 gets the node in its first dword, and +0xf0 takes the node. `FUN_0064c040` runs with the unit pushed and its answer is the return value. Five call sites (XrefsTo, measured 2026-12-15): `FUN_00580610` at 0x5806c9, `FUN_005a6920` at 0x5a6a2b, `d2d_rules_potion_rate` at 0x5be72a, `FUN_005be7b0` at 0x5bea93 and `FUN_005beac0` at 0x5bed7a | not compared with d2d yet |
| `FUN_00571c60` | `unit_msg_queue_post` | ECX the unit, EDX a code byte and two stack words the callee pops (`RET 0x8`). `FUN_0040b430` takes 0x10 bytes for the owner at unit +8, tagged with the string at 0x6e1534 (`.\UNIT\SUnitMsg.cpp`) at line 0x332 and the flag 0. The node takes the zeroed dword at +0, the constant byte 0x23 at +4, the second stack word at +8, the low word of the first stack word at +0xc and the low byte of EDX at +0xe; the bytes at +5..+7 and +0xf keep their previous contents. The node joins the queue as the push does: the head at +0xec when it is still null, a non-null old tail at +0xf0 linked through its first dword, and +0xf0 taking the node. `FUN_0064c040` runs with the unit pushed and its answer is the return value. Two call sites (XrefsTo, measured 2026-12-17), both in `FUN_005616a0`: 0x561a80 and 0x561ae9 | not compared with d2d yet |

## The callees

`FUN_0040b430` is names.tsv's `alloc_checked(file, line, flag)`: the owner in
ECX, the size in EDX and the three stack words the callee pops. The string at
0x6e1534 reads `.\UNIT\SUnitMsg.cpp`, which is the file the queue item places
this function in, so the allocation is tagged with the unit-message source.

`FUN_0064c040` is the per-unit notify call other oracles hook with one stack
word (`ai_dialogue.py`, `cain_death_start.py`); here it receives the unit in
the word the push leaves on the stack, and the value it returns is what the
push hands back in EAX.

## The queue fields

The head sits at unit +0xec and the tail at unit +0xf0, with the node's first
dword as the link. The head is stored only while it is null, so a queue with
a head keeps it; the tail is overwritten, and the node it replaces is reached
through the link the push writes first. The word at +0xec is read with the
unit in it on the null-unit path as well, so that path faults and the cases
pass a unit.

## What the oracle pins

Thirty-two planted model defects, each caught: the allocation owner taken from
the unit's first dword, the size 0x18, the tag one word on, the line 0x2da,
the flag 1 and the allocation dropped; the node's next dword left at the seed,
the type byte 0xac or written at +5, that byte or the whole +4 dword left
unwritten or unzeroed, the kind byte taken from the unit's +4, the +8 dword
left unzeroed, the id taken from the unit's +8, that dword left unzeroed, the
message byte plus one or written at +0x11, unwritten or with its dword left
unzeroed; the head store dropped, the head guard dropped, the head read at
+0xe8; the tail store dropped, the tail read at +0xf4; the old tail link
dropped or written at +4; the notify call dropped or given the node in place
of the unit; the answer the notify value plus four; EBX or ESI taken as
clobbered; and the two stack words left on the stack. Fixed cases cover an
empty queue, a queue with a head and a null tail, a queue with both ends, a
zero message byte with a zero unit word, a unit word whose low byte is 0xff,
a null owner, a message byte of 0xab and a queued case with a zero unit word;
20 more are random.

Two details the cases pin through the real code: the four constant bytes of
the node arrive as five zeroed dwords with the type byte written into the
middle of one of them, and the message byte reaches the node through BL, so
EBX has to come back from the `POP` for the caller.