# LAUNCH: Realm entry name comparator (`FUN_00430b00`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00430b00` (56 bytes; cited in
`docs/research/re/names.tsv` and `docs/research/re/src-frontier.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00430b00` | `realm_entry_name_cmp` | 56 bytes (`0x00430b00..0x00430b37`), `__cdecl int(const char ***a, const char ***b)`, bare `RET`, no callees. Dereferences `s1 = **a` and `s2 = **b` and performs an unsigned byte-wise `strcmp` two bytes per iteration, returning `0` when equal, `-1` (`0xffffffff`) when `s1 < s2`, or `1` when `s1 > s2`. Verified by `tools/emu/realm_entry_name_cmp.py --mutation-check` | not ported |

## `FUN_00430b00` (`realm_entry_name_cmp`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00430b00..0x00430b10` | load `ecx = **a`, `edx = **b` | double-indirect string pointers |
| `0x00430b11..0x00430b37` | 2-byte unsigned compare loop; `sbb eax, eax; sbb eax, -1; ret` | return -1, 0, or +1 |

## Verification

```sh
cd tools/emu
.venv/bin/python realm_entry_name_cmp.py --exe /path/to/game.exe --mutation-check
```
