# FUN_0058f8f0 — `quest_npc_intro_block_send`

The callback that decides whether a quest NPC's intro line is still owed and, if
so, sends it. Stored at record +0xa0 by the constructor FUN_0058fa20 for the
Act 5 quest-0x24 descriptor row (the table around 0x731880; quests-act5.md
documents the family of per-player callbacks stored this way).

## The disassembly (0x58f8f0..0x58f980)

Fastcall: ECX a game-side pointer saved at entry (`[ebp-8]`, reloaded at
`0x58f95e` before the sender call), EDX a record whose first word points at the
difficulty holder.

| Step | What it reads | Effect |
| --- | --- | --- |
| `0058f8f9`..`0058f90c` | `[edx+8]`, then its target's `+4` | `edi`: the first block entry's id; `-1` when the entry is null |
| `0058f90c`..`0058f91f` | `[edx+0xc]`, same dereference | `loc`: the second entry's id, `-1` when absent; kept in the frame for the comparison |
| `0058f922`..`0058f92e` | `edi - 0x93` under an unsigned compare of 7 | a jump into the table at `0x58f984`; anything outside exits with no side effect |
| table `0x58f984` | eight slots | `0x93→2`, `0x94→1`, `0x96→0`, `0x9a→4`; the `0x95/0x97/0x98/0x99` slots and the rest of the range jump straight to the return |
| `0058f94c`..`0058f94f` | `FUN_005723c0([edx+0xc], *edx, edi)` | the intro-bit test (ret 4): param_1 is the second entry's pointer or 0 when absent, param_2 the holder that carries the `+0x6d` difficulty byte, and the id rides the stack |
| `0058f958`..`0058f975` | `loc == mode` | not heard: `FUN_00543790(saved_ecx, [edx+0x14], 1, edi)` when equal, otherwise the same call with kind 0 |

`FUN_005723c0` is the intro-bit tester of quests-act5.md:45 (it reads the
player's intro bitfield through `d2d_player_data`). `FUN_00543790` sends an NPC
quest line of packet 0x27 (net-packets.md:611, quests-act1.md:1189), where kind
1 is a line under the Talk topic and 0 greets as the menu opens.

## What belongs to it

- Its constructor FUN_0058fa20 also stores `FUN_0058f9b0` (a per-player word
  tester of quests-act5.md's family) at +0xe8 and `FUN_0058f9c0` at +0xec; T252
  and T253 trace those two next.
- The intro bits themselves are set when an NPC is heard (quests-act5.md, the
  a5q0 section); this callback consumes them rather than writes them.

## The oracle

`tools/emu/quest_npc_intro_block_send.py` lays a record per case with two id
entries (+8 / +0xc pointing at structs whose +4 hold ids) and +0x14 as the send
target, then calls the real function with the game pointer in ECX and the record
in EDX. Both callees are hooked: the test records its three arguments and returns
a scripted heard flag, the sender records `(ECX, EDX, block id on the stack, kind)`.
The comparison covers which call happens and each of its arguments. Fixed cases
cover each arm of the switch (mapped ids, the five no-op slots, an out-of-range
id, null first entry) crossed with heard and with a second entry equal to or
different from the mode; random tails fill the rest. Mutants:

| Mutant | Claimed bug | Caught by |
| --- | --- | --- |
| `second_check_ignored` | kind 1 is sent without the comparison | mismatched second-entry cases |
| `heard_ignored` | a line is sent even when the bit was heard | any heard case with a mapped id |
| `modes_swapped` | modes of 0x93 and 0x94 exchange | their equal-to-mode cases, where kind flips |
| `unmapped_falls_through` | unmapped ids run like mode 0 | the 0x95/0x97 out-of-range cases |
| `id_from_second` | the switch reads the second entry's id | cases with differing entries |

Each mutant is caught at the default count and at `--count 1`.
## The constructor (FUN_0058fa20)

A thiscall on the record in ECX with a plain `ret` and no frame of its own;
`XrefsTo 0x58fa20` on 2026-12-13 lists one DATA reference, `0073188c -> 0058fa20`
outside any function, and no call. It clears the 0x3c bytes at +0xa0 through
`memset` (0x681ef0, the caller pops), stores `quest_npc_intro_block_send` at the
sub-object's offset 0, and fills the record's slots below. EAX leaves as the
clear callee leaves it.

| Offset | Value      | Slot                                                        |
|--------|------------|-------------------------------------------------------------|
| +0xa0  | `0x58f8f0` | the sub-object's first word                                  |
| +0xcc  | `0x58f870` | the mode handler: `[edx+0x14]` and `[edx+0x18]` through a 8-entry jump table |
| +0xdc  | `0x7361f8` | four record-id pairs (94/b, 93/2d, 9a/24, 96/18), then zeros |
| +0xa   | 1          | a flag byte                                                    |
| +0xb   | 0          | a flag byte                                                    |
| +0xc   | 0          | a flag byte                                                    |
| +0x18  | 0          | a dword                                                        |
| +0xe0  | `0x2a`     | the kind                                                       |
| +0xe8  | `0x58f9b0` | `quest_record_byte_clear`, `ret 0xc`                           |
| +0xec  | `0x58f9c0` | `quest_intro_bit_gate`, `ret 0xc`                              |

`tools/emu/quest_intro_record_construct.py` pre-fills the record with a known image,
runs the constructor and compares the clear's three arguments, the answer and the
whole 0x100-byte image, so a write the disassembly does not show reads as a
difference in a byte the constructor leaves alone. Fifteen mutants are caught at the
default count and at `--count 1`.
