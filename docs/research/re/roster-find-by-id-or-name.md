# Roster lookup by id or name — FUN_00479360

`game.exe` 1.14d, 87 bytes at `0x479360`. Oracle: `tools/emu/roster_find_by_id_or_name.py`.

## Reading

The function takes the unit id in EDI and a NUL-terminated player name in ESI and
answers the roster record that matches either of them. It walks the list headed by
`DAT_007bb5c0` — the record layout is the one `party.md` describes, with the player
name at `+0`, the unit id at `+0x10` and the next link at `+0x80`.

Per record the body does two tests:

1. `CMP dword [EAX+0x10], EDI` — a match on the id answers that record straight away,
   with the name left unread.
2. an inlined byte-pair compare of the name at `[EAX]` against the string in ESI, two
   bytes per pass. The pair compare sets ECX to 0 on equal strings and to ±1 on the
   first differing byte, then `TEST ECX, ECX` answers the record.

A miss moves to `EAX = [EAX+0x80]` and repeats; a null link, or a null head at entry,
answers 0. The body calls nothing, reads the two list heads out of `.data` and
returns with a plain `RET`, keeping EBX.

The one caller is `FUN_0047a6f0` (`XrefsTo 0x479360`, site `0x47a731`), which
`party.md:483` ties to the S->C 0x5b player-join packet: a record the lookup answers
0 for is taken from `DAT_007bb5c4`, made, filled by `FUN_004793c0` and pushed at the
head of `DAT_007bb5c0`.

## What the oracle checks

The rig writes records into the heap, aims `DAT_007bb5c0` at the first one and runs
the real walk with EDI, ESI, EBX and EBP preloaded. Each case compares the answered
record against a model, plus the `RET` stack (ESP = entry + 4), the return into the
magic address and the preserved EBX and EBP.

Fixed cases cover the id leg, the name leg, an id match carrying a different name, a
name match carrying a different id, an empty list, a miss, an empty name against an
empty id, a case difference, a name longer than the key and two records sharing an id.
Twelve planted defects — dropping or inverting either test, comparing name prefixes,
case folding the name, reading the name at the wrong offset, following the link read
one dword lower, stopping after the first record, answering the last match, answering
1 on an empty list, reading the head from the neighbouring word and answering the id
instead of the record — are each caught.

| address | name | notes |
| --- | --- | --- |
| `00479360` | `roster_find_by_id_or_name` | id in EDI, name in ESI, walks `DAT_007bb5c0` |
