# D2Win: editbox full selection (`FUN_004fdd00`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004fdd00` (70 bytes; cited in `docs/research/re/d2win-messages.md` and `tools/emu/editbox_key.py`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004fdd00` | `editbox_select_all` | 70 bytes (0x004fdd00..0x004fdd45), __fastcall void(ECX=box), RET. Asserts box!=NULL (line 0x1b3) and box->kind==1 (line 0x1b5); sets box->sel_start (+0x54) = 0 and box->sel_end (+0x58) = FUN_00526800(box + 0x5c). Verified by tools/emu/editbox_select_all.py --mutation-check | not ported |

## `FUN_004fdd00` (`editbox_select_all`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004fdd00..0x004fdd25` | `test esi, esi; jnz; assert(0x1b3)` | require non-null editbox pointer |
| `0x004fdd26..0x004fdd31` | `cmp [esi], 1; je; assert(0x1b5)` | require editbox widget kind == 1 |
| `0x004fdd32..0x004fdd45` | `[esi+0x54] = 0; [esi+0x58] = FUN_00526800(esi+0x5c)` | select from 0 to wide string length |

## Verification

```sh
cd tools/emu
.venv/bin/python editbox_select_all.py --exe /path/to/game.exe --mutation-check
```
