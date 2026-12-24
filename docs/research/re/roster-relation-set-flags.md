# GAME: Roster relation flag setter (`FUN_004dc4c0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004dc4c0` (67 bytes; cited in
`docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004dc4c0` | `roster_relation_set_flags` | 67 bytes (`0x004dc4c0..0x004dc502`), fastcall (`ECX=id_a`, `EDX=id_b`, stack `flags`), `RET 0x4`, one callee (`FUN_0047a310`). Calls `FUN_0047a310(id_a)` to fetch a pointer to the relation list head; exits on null, `id_a == id_b`, or empty list. Walks nodes via `+0x8` comparing `[node+0x0] == id_b`; on a match zeroes the low 16 bits of `[node+0x4]` (`mov word [eax+4], 0`) and then ORs the 32-bit `flags` into `[node+0x4]`, preserving existing upper 16-bit flags. Verified by `tools/emu/roster_relation_set_flags.py --mutation-check` | not ported |

## `FUN_004dc4c0` (`roster_relation_set_flags`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004dc4c0..0x004dc4db` | `CALL 0x47a310(id_a)`; guard null, `id_a == id_b`, and null head `[eax]` | resolve relation list head |
| `0x004dc4dc..0x004dc4f0` | walk `[eax+0x8]` until `[eax] == id_b` or null | find target relation node |
| `0x004dc4f1..0x004dc502` | `mov word [eax+4], 0`; `or dword [eax+4], flags`; `RET 0x4` | replace low 16 bits and OR high 16 bits |

## Verification

```sh
cd tools/emu
.venv/bin/python roster_relation_set_flags.py --exe /path/to/game.exe --mutation-check
```
