# FUN_0047a6b0 — `roster_life_byte`

The player id comes in ECX and a plain `RET` pops nothing (the `PUSH ESI` /
`PUSH EDI` prologue is restored by the matching pops). Measured 2026-12-16
over `0x47a6b0..0x47a6e0` (49 bytes): `roster_find` (`FUN_004792e0`, the id
in both ECX and EDX) looks the record up, `client_player` (`FUN_00463dd0`,
no arguments) gives the local player whose `+0xc` is the local id — `-1`
when there is no client — and the answer is the record's `+0x14` dword:
the party life bar word that `FUN_0047a690` (`roster_set_life`, names.tsv)
writes and cursor-units.md:774 scales by 128/100 for the name plate. Two
exceptions give 0: the local player's own id, and an id with no record.
`roster_field_14` (`FUN_0047a150`) reads the same `+0x14` word but has no
local-player check; the two bodies were compared side by side over
`0x47a150..0x47a161`.

## The disassembly

| Address | Instruction | Role |
|---------|-------------|------|
| 0x47a6b0..0x47a6b6 | `PUSH ESI` / `MOV ESI,ECX` / `PUSH EDI` / `MOV EDX,ESI` / `CALL 0x004792e0` | the prologue, the id in ESI, `roster_find` with the id mirrored into EDX |
| 0x47a6bb..0x47a6bd | `MOV EDI,EAX` / `CALL 0x00463dd0` | the record in EDI, then the local player |
| 0x47a6c2..0x47a6c9 | `TEST EAX,EAX` / `JNZ` / `OR EAX,0xffffffff` | no client: the local id is the `-1` sentinel; with one, `[EAX + 0xc]` |
| 0x47a6ce..0x47a6d4 | `CMP ESI,EAX` / `JZ` / `TEST EDI,EDI` / `JZ` | the local player's own id gives 0; so does an absent record |
| 0x47a6d6..0x47a6db | `MOV EAX,[EDI + 0x14]` / `POP EDI` / `POP ESI` / `RET` | the life word into EAX, plain return |

## The callers

| Caller | Call site |
|---|---|
| `player_name_label` (`FUN_00452af0`, names.tsv) | `0x452b71`, the width `(roster +0x14 << 7) / 100` of the name plate |
| `pet_owner_label` (`FUN_00452c70`, names.tsv) | `0x452cc3`, the same width for the pet list's owner |

`XrefsTo 0x47a6b0` on 2026-12-16 lists those two sites.

## The oracle

`tools/emu/roster_life_byte.py` hooks the two callees, hands the entry a
record block and a player block of distinguishable words and checks the call
order, the returned dword, the preserved ESI/EDI, untouched blocks and the
ESP the plain `RET` settles on. The mutants `local_check_dropped`,
`local_id_offset_wrong`, `null_player_id_zero`, `entry_null_dropped`,
`field_offset_wrong` and `edx_passthrough_wrong` are each caught by a fixed
case, so they diverge at the default count and at `--count 1`.

```sh
cd tools/emu
.venv/bin/python roster_life_byte.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0047a6b0` | `roster_life_byte` | The player id in ECX, plain `RET`: `roster_find`'s record's `+0x14` word (the party life bar), 0 for the local player's own id (`client_player`'s `+0xc`, `-1` with no client) and for an absent record. Callers `player_name_label` and `pet_owner_label` (the name-plate width) | cited: the two callers use it for the width, d2d's port is described at cursor-units.md:774 |
