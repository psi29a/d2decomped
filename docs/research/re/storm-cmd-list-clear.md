# STORM: CMDDEF intrusive list clear and free (`FUN_006c4760`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006c4760` (78 bytes; cited in
`docs/research/re/storm-cmd.md`, `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006c4760` | `storm_cmd_list_clear` | 78 bytes (`0x006c4760..0x006c47ad`), thiscall (`ECX = TSList<CMDDEF>`). Loops while `s32([list+8]) > 0` (positive head node, terminating on the inverted terminator `~(list+4)`). Unlinks each head node from the doubly-linked Storm list (decoding negative terminator `~next` or offsetting positive `next`), zeroes `[node]` and `[node+4]`, and frees it via `SMemFree(node, ".?AUCMDDEF@@", -2, 0)` (`FUN_00412650`). Verified by `tools/emu/storm_cmd_list_clear.py --mutation-check` | not ported |

## `FUN_006c4760` (`storm_cmd_list_clear`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006c4760..0x006c476a` | `eax = [ebx+8]`; if `eax <= 0` return | loop until terminator reached |
| `0x006c476b..0x006c4799` | if `[eax] != 0`: unlink `eax` (decode `~edx` if negative), zero `[eax]`/`[eax+4]` | unlink head node |
| `0x006c479a..0x006c47ad` | `FUN_00412650(eax, 0x74c47c, -2, 0)`; loop | free node and continue |

## Verification

```sh
cd tools/emu
.venv/bin/python storm_cmd_list_clear.py --exe /path/to/game.exe --mutation-check
```
