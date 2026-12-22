# FUN_00568dc0 — `item_index_giving_skill`

Traced 2026-12-18 with tools/emu/item_index_giving_skill.py. 144 bytes,
`0x568dc0`, ending at the `RET 0x4` at `0x568e50`. XrefsTo found five call
sites, each inside the save writer FUN_00568f20 (the .d2s header builder of
"\PLAYER\PlrSave2.cpp", d2s-header.md:3): the 16-hotkey loop at 0x569129, which
stores the answer word right after each slot's skill word (the pair pattern at
0x56911c/0x56912e), and four slots for the left/right skills and the
weapon-swap pair at 0x56916c/0x5691a2/0x5691db/0x569214. d2s-header.md:19 and
components/d2s/d2s.hpp describe each saved slot as "u16 skill ... u16 the
index of the item giving it", naming this function "which item gives the
skill; 0 none".

## Disassembly (0x568dc0..0x568e50)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 00568dc0..c7 | `PUSH EBP` / `MOV EBP,ESP` / `CMP dword ptr [EBP+8],-1` / `JNZ 00568dd0` | one stack word: the queried key; -1 takes an immediate exit |
| 00568dc9..cd | `XOR AX,AX` / `POP EBP` / `RET 4` | the refusal: the low word goes to 0, and `XOR AX` leaves EAX's upper half at its entry value |
| 00568dd0..d5 | `MOV EAX,dword ptr [EDX+0x60]` / `TEST EAX,EAX` / `JZ 00568dc9` | EDX is a unit whose +0x60 carries the inventory head (the SUnit family collision.md documents); null reads as 0 into EAX and takes the same refusal tail |
| 00568dd7..e0 | `PUSH EBX/ESI/EDI` / `PUSH EAX` / `MOV EBX,1` / `CALL 0x63b2c0` | the three callee-saved registers; the inventory head pushed as the single argument (ret 4) of the first-node walker; the position counter starts at 1 |
| 00568de5..e9 | `MOV ESI,EAX` / `TEST ESI,ESI` / `JZ 00568e18` | no stored node: the refusal tail with the word 0 |
| 00568df0..f9 | pushes / `CALL 0x63dfd0` / push / `MOV EDI,EAX` / `CALL 0x63dfa0` | per node: the carried item X saved in EDI, then the next node Y into EAX — both walkers pop their own argument (ret 4) |
| 00568dfe..e0c | `TEST EDI,EDI` / `MOV ESI,EAX` / `JZ` / `OR EDI,-1` or `MOV EDI,[EDI+0xc]` / `CMP EDI,[EBP+8]` / `JZ 00568e22` | X null compares -1, otherwise the item's +0xc dword; Y lands in ESI on both branches, before the compare |
| 00568e11..e16 | `ADD EBX,1` / `TEST ESI,ESI` / `JNZ 00568df0` | the walk continues while a next node exists, else falls into the exhaustion tail |
| 00568e18..e1f | `POP EDI/ESI` / `XOR AX,AX` / `POP EBX` / `POP EBP` / `RET 4` | exhausted: the word goes to 0; EAX's other bits are whatever the last walker call left — for an exhaustion that is the chain-end answer of 0 |
| 00568e22..e44 | `CMP EBX,0x7fff` / `JL 00568e49` / `PUSH 0x185` / `CALL 0x408090` / `PUSH EAX` / `PUSH 0x6cc837` / `CALL 0x408a60` / `ADD ESP,0xc` / `PUSH -1` / `CALL 0x681e09` | a match at a position from 0x7fff takes the assert block: line 0x185 through `d2d_assert_caller_address` (names.tsv), whose answer EAX and the empty string at 0x6cc837 go to the error logger while the caller pops three words; then the no-return tail at 0x681e09 |
| 00568e49..e50 | `POP EDI/ESI` / `MOV AX,BX` / `POP EBX` / `POP EBP` / `RET 4` | the match answer: the position in the low word through `MOV AX,BX`; EAX's other bits are the matched node's next-node call's answer — the last hook to run before the epilogue |

The function writes nothing outside its frame: it reads the unit's +0x60 word
and each item's +0xc and +0x8-adjacent memory through the walkers alone.

## Reading

The key is the skill-side dword of a save slot. The hotkey loop feeds it from
the per-slot reader `FUN_005390d0` after rejecting skill ids at or above 0x8000
(the `CMP EAX,0x8000 / JGE` at 0x5690f8; d2s-header.md records that same check
as fatal at line 0x1eb), and passes the unit in EDX. The reading side has a
mirror: hotkey_decode (names.tsv on 00569ec0) decodes each saved word pair as
"skill = low 12 bits, left = bit 15, item = the second word (0 → -1)", with a pair of
0xffff answering -1, 0 and -1 and its second word unread (tools/emu/hotkey_decode.py).

The three walkers carry names in collision.md — `FUN_0063b2c0` the first-item
walker over an inventory head, `FUN_0063dfd0` turns a node into its carried
item, `FUN_0063dfa0` fetches the next node — and detach-item-from-container.md
repeats the family around `[unit+0x60]`. d2s.hpp calls the answer "the index of
the item giving it": the 1-based position of the matching stored item in that
walk order. The -1 refusal matters for a would-be confusion: an itemless node
compares -1, so a slot keyed -1 must not match one; the early exit keeps that
from happening (the oracle pins both halves).

The 0x7fff boundary on a matching position is the assert block's line: from
that position on, the save write stops in the fatal exit instead of answering.
EBX/ESI/EDI come back as the caller left them on both walking exits; the fatal
tail leaves the counter and the match facts in them (the oracle compares
those).

## Oracle

    cd tools/emu && .venv/bin/python item_index_giving_skill.py --exe /path/to/game.exe --mutation-check

The three walkers, the assert-address getter, the error logger and the fatal
exit are hooks; each logs its arguments, and the fatal hook ends execution at
RET_MAGIC so the post-call facts can be read. The unit is planted in scratch
memory with its +0x60 word set to an inventory sentinel or 0, and each carried
item gets its +0xc comparison word plus a distinct junk at +0x8 that no key
can hit. Fixed cases cover the -1 key over a would-be matcher, a null
inventory (which loads 0 into EAX before refusing), a first-position match, a
null-item node under a key of 0 that must not match it, a match at exactly
0x7fff with the chain continuing after it — assert events, EAX left at the
fatal hook's answer and EBX/ESI/EDI holding the counter and match facts in
place of the sentinels, ESP 24 bytes lower — and an exhausted walk; random
cases re-roll the length 0..7, the key (-1, 0 or positive), the null items and
the membership. The expected EAX encodes the upper-half rules: refusal keeps
the entry value, exhaustion leaves EAX at 0 in both words (the final walker call answers the
chain end) and a match carries `(next answer & 0xFFFF0000) | position`. Eight
planted defects — `sentinel_key_ignored`, `null_inventory_walked`,
`position_zero_based`, `assert_threshold_off_by_one`, `null_item_key_zeroed`,
`match_requires_next`, `item_key_offset_wrong` and `fatal_result_zeroed` —
each diverge on a fixed case, so each is caught at the default count and at
`--count 1`.