# FUN_005402d0 — `party_sub_has_unit_guid`

The membership test of one party. party.md:38 carries it under the Redivivus
name `CheckUnitGUIDInAllPartyControlSubs`; the scan covers a single sub's own
member list. EAX the `D2UnitPartyControlSub`, ECX a unit GUID, plain `RET`, no
stack arguments. `XrefsTo 0x5402d0` lists the one call at 0x54039f in
`FUN_00540320` (`PARTY_AddUnitToParty`, which reads the answer as "already a
member, no-op"), measured 2026-12-14.

## The disassembly (0x5402d0..0x540314)

| Address  | Instruction                             | Role                                                     |
|----------|-----------------------------------------|----------------------------------------------------------|
| 0x5402d0 | `TEST EAX,EAX` / `JNZ`                  | a null sub takes the internal-error path                  |
| 0x5402d4 | `PUSH 0xe5` / `CALL FUN_00408090`       | `assert_caller_address`, the line constant for the reader |
| 0x5402de | `PUSH EAX` / `PUSH 0x6cc837` / `CALL FUN_00408a60` | the report with the text at DAT_006cc837 and that address |
| 0x5402ee | `PUSH -1` / `CALL FUN_00681e09`         | the exit, which does not return                           |
| 0x5402f3 | `MOV EAX,[EAX+4]` / `TEST` / `JZ`       | the sub's member list; empty answers 0                    |
| 0x540300 | `CMP dword [EAX],ECX` / `JZ`            | a node's `nUnitGUID` at +0 against the GUID asked for     |
| 0x540304 | `MOV EAX,[EAX+4]` / `TEST EAX,EAX` / `JNZ` | its `pNext` at +4: the `TEST` sets the flags, non-null loops back to 0x540300, null falls through to 0x54030b |
| 0x54030b | `XOR EAX,EAX`                           | the list ran out: 0                                       |
| 0x54030e | `MOV EAX,1`                             | a member: 1                                               |

The runtime helpers and the empty text at DAT_006cc837 are described in
runtime-support.md ("The internal-error path"); the pushed 0xe5 is the source
line in that sense, the value reported at run time being a code address.

## The oracle

`tools/emu/party_sub_has_unit_guid.py` hooks `FUN_00408090` (recording the pushed
line and answering with the caller's return address 0x5402de), `FUN_00408a60`
(inert) and `FUN_00681e09` (raising with its value), scripts the sub's +4 list
head and a chain of 8-byte nodes, then checks the event list, the answer or the
exit value, the sub and node blocks byte for byte, the preserved
EBX/ESI/EDI/EBP/ECX, `ESP` after the plain `RET` and the stop at `RET_MAGIC`.
Run it as `cd tools/emu && .venv/bin/python party_sub_has_unit_guid.py --exe
<game.exe> --mutation-check`: `ok: 32 cases for FUN_005402d0
party_sub_has_unit_guid` with 12 `caught` lines and `mutants ok`, and the same
12 at `--count 1` (`ok: 7 cases`); `| grep -c '^caught'` prints the 12, and the
runs are of 2026-12-16. The mutants `null_sub_returns_zero`,
`line_constant_wrong`, `report_text_wrong`, `caller_return_ignored` and
`exit_value_wrong` bend the error path, while `first_member_only`,
`search_from_the_second`, `guid_offset_wrong`, `next_offset_wrong`,
`match_returns_the_node`, `no_match_returns_one` and `empty_list_returns_one`
bend the walk: a stop after the head, a skipped head, the node's fields read one
dword off, the node pointer handed back instead of 1, and the two answers
inverted.

Fixed cases cover a hit at the head, a hit deeper in the list, a miss, an empty
list, a single-member miss, a two-member hit on the last node and the null sub.