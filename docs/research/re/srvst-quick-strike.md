# Skills: srvst 50 Quick Strike (`FUN_005cbf30`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005cbf30` (84 bytes; cited in
`docs/research/re/skill-functions.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005cbf30` | `srvst_quick_strike` | 84 bytes (`0x005cbf30..0x005cbf83`), fastcall `ECX` game, `EDX` unit (`RET 8`): looks up target via `FUN_00553540(game, unit)` and returns 0 if null; otherwise zeroes a 0x70-byte stack record (`memset`), invokes `FUN_0057dbf0(game, unit, target, &rec, 0x80)`, and returns 1. Verified by `tools/emu/srvst_quick_strike.py --mutation-check` | not ported |

## `FUN_005cbf30` (`srvst_quick_strike`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005cbf30..0x005cbf52` | `call 0x553540(edi, esi); test eax, eax; jne; ret 8` | resolve target unit or fail |
| `0x005cbf53..0x005cbf62` | `memset(&rec, 0, 0x70)` (`0x681ef0`) | zero 0x70-byte strike record |
| `0x005cbf63..0x005cbf83` | `call 0x57dbf0(edi, esi, ebx, &rec, 0x80); mov eax, 1; ret 8` | dispatch quick strike and return 1 |

## Verification

```sh
cd tools/emu
.venv/bin/python srvst_quick_strike.py --exe /path/to/game.exe --mutation-check
```
