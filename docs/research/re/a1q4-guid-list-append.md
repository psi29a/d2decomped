# Quests (Act 1 Q4): GUID list append (`FUN_00594700`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00594700` (60 bytes; cited in
`docs/research/re/quests-act1.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00594700` | `a1q4_guid_list_append` | 60 bytes (`0x00594700..0x0059473b`), custom `EAX=data`, `EDX=guid`, stack `(list_sel)`, `RET 4`, leaf function. Appends `guid` to list A (`[data+0x00..0x2f]`, `u16` count at `+0x30`) when `list_sel == 0`, or list B (`[data+0x34..0x63]`, `u16` count at `+0x64`) when `list_sel != 0`, provided the unsigned count is below 12 (`0xc`). Verified by `tools/emu/a1q4_guid_list_append.py --mutation-check` | not ported |

## `FUN_00594700` (`a1q4_guid_list_append`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00594700..0x00594708` | `cmp [ebp+8], 0; je 0x594723` | select list B (nonzero) or list A (zero) |
| `0x00594709..0x00594722` | `u16 [eax+0x64] < 0xc -> store at [eax+ecx*4+0x34], inc count` | append to list B (cap 12) |
| `0x00594723..0x0059473b` | `u16 [eax+0x30] < 0xc -> store at [eax+ecx*4], inc count` | append to list A (cap 12) |

## Verification

```sh
cd tools/emu
.venv/bin/python a1q4_guid_list_append.py --exe /path/to/game.exe --mutation-check
```
