# FUN_00646020 — `unit_strip_disguise_states`

Traced 2026-12-18 with tools/emu/unit_strip_disguise_states.py. 141 bytes,
`0x646020`, ending at the `RET 0x4` at `0x6460ad`. XrefsTo found two call
sites inside the game: `player_death_mode` (00580ec0) at `0x580ede`, and the
act change `FUN_0053acc0` (act1-end.md:680) at `0x53ad68`. In the act-change
site the unit in ESI is pushed and this runs, then `FUN_00620510` runs on the
same value — inside the act-load sequence that act1-end.md:694 labels
"remove the unit from the old room (FUN_00646020)". In
`player_death_mode`, a flag is computed first (`*unit == 0 && unit+4 == 5`)
and the call's answer is tested; both branches of the caller key off it.

## Disassembly (0x646020..0x6460af)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 00646020..24 | `PUSH EBP` / `MOV EBP,ESP` / `PUSH EBX` / `MOV EBX,[EBP+8]` | frame and the callee-saved registers; the one stack word (the unit) moves to EBX |
| 00646027..33 | `PUSH EBX` / `CALL 0x63a400` / `TEST EAX,EAX` / `JZ` fallthrough `POP/POP/RET 4` | the gate, called with the unit untouched: a zero answer returns 0 straight away, a non-zero one continues |
| 00646036..45 | `MOV EAX,[0x744304]` / `PUSH EDI` / `XOR EDI,EDI` / `CMP word ptr [EAX+0x180],DI` / `MOV [EBP+8],EDI` | the data-records record behind 0x744304 carries the disguise list: an id-word table pointer at +0x17c and a short count at +0x180 (compcode.md:143-144); the index EDI starts at 0 in the freed argument slot, and a count of 0 or below takes `JLE 006460a5` past the walk |
| 0064604a..4b | `PUSH ESI` / `JMP 00646050` | ESI saved for the walking path only, then straight into the first iteration |
| 00646050..5f | `MOV EAX,[EAX+0x17c]` / `MOVZX EAX,word ptr [EAX+EDI*2]` / `MOVSX ESI,AX` / pushes / `CALL 0x639df0` | loads one id word and sign-extends it (words from 0x8000 read negative), then asks whether the unit holds that state |
| 00646064..66 | `TEST EAX,EAX` / `JZ 0064608e` | a state the unit does not hold: nothing happens, on to the next id |
| 00646068..73 | pushes / `CALL 0x6256b0` / `MOV EDI,EAX` / `TEST` / `JZ 00646082` | finds the unit's stat list for that state (the finder `unit_state_list_set` uses, names.tsv on 00643620); no list skips the unlink and free |
| 00646075..7d | pushes / `CALL 0x6277e0` / push / `CALL 0x626cd0` | detaches then frees the list — the pair names.tsv describes as "removed by FUN_006277e0 and freed by FUN_00626cd0" (socket_filler_line row) |
| 00646082..8b | `PUSH 0x0` / pushes / `CALL 0x639db0` | `unit_set_state_checked(unit, id, 0)` — clears the state bit; this runs for a held state whether or not its stat list was found (the null path falls through from 00646073) |
| 0064608b..a2 | `MOV EDI,[EBP+8]` / re-reads `[0x744304]` / `MOVSX ECX,word ptr [+0x180]` / `ADD EDI,1` / `CMP` / stores / `JL 00646050` | the count is re-read as a signed short each iteration and the walk continues while the index stays below it |
| 006460a4..ad | `POP ESI` / `POP EDI` / `MOV EAX,1` / `POP EBX` / `POP EBP` / `RET 4` | the walking exit restores the registers and returns 1; the count-≤0 jump lands on the `POP EDI` at 006460a5 and reaches the same `MOV EAX,1`, so both ends answer 1 |

The function touches no memory outside its frame: the record's table is
dereferenced on the walk and left alone there.

## Reading

The gate `FUN_0063a400` carries the label "shapeshifted" (skills.md:3438
collects such labels from Redivivus names or from callers). The direction is
taken from the disassembly: zero answers the walk stops here with 0, any other
answer continues. `player_death_mode` branches on the answer (00580ee3-e5),
and collision.md:1325 shows other code branching on the gate too.

The +0x17c/+0x180 pair is the disguise list of compcode.md:143-144 — "It
walks the disguise list (data tables `+0x17c`, a short count at `+0x180`) in
order and asks `FUN_00639df0(unit, state)` for each" — the same pair and the
same test function this function uses. The record behind 0x744304 is the
data-records record (Skills.txt's records live at `[0x744304]+0xb98`,
skills.md). compcode.md also records that States.txt's load builds the list
from the rows whose flags at +0x10 carry bit 16, a column descriptor naming
that bit `disguise` — so an entry here is a state id from States.txt.

The callees are known: `unit_set_state_checked` at 00639db0 (names.tsv), the
stat-list finder 006256b0 and the detach/free pair 006277e0/00626cd0 (the rows
quoted above). The walk therefore strips, from a unit: the states it holds
whose ids appear in the disguise list — unlinking and freeing each such state's
stat list and clearing its state bit. States the unit holds that are not in the
list are untouched, as is everything else on the unit.

The answer EAX separates gate refusal (0) from the walk paths, which carry 1
including the ones where nothing was stripped. Both callers test it.

## Oracle

    cd tools/emu && .venv/bin/python unit_strip_disguise_states.py --exe /path/to/game.exe --mutation-check

The six callees run as hooks: the gate, the state test, the list finder and
the detach/free/set-state trio record an event each, with sentinel pointers
standing in for found lists. The record behind 0x744304 is planted per case —
an id-word table at a scratch address pointed to by +0x17c with the short count
at +0x180 — and the model replays the walk from those inputs alone, sign-extending
the words the way the `MOVSX` leaves them. The comparison covers the event
stream, EAX, EBX/ESI/EDI against their sentinels and ESP at the `RET`. Fixed
cases cover the gate refusal, a zero count, a count shorter than the id list
with a held-but-listless id and a tail past the count, an unheld state, and
negative (sign-extended) words; random cases mix membership, sign and
present-versus-missing lists. The nine planted defects — `gate_inverted`,
`eax_always_one`, `count_ignored`, `loop_from_one`, `id_not_sign_extended`,
`test_fails_always`, `lists_all_found`, `set_state_flag_one` and
`set_state_skipped_when_list_missing` — each diverge on a fixed case, so each
is caught at the default count and at `--count 1`.