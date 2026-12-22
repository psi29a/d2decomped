# Unit secondary state bitmask test (`FUN_00639e90`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00639e90` (67 bytes; cited in `docs/research/re/states.md`, `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00639e90` | `unit_state_mask2_test` | 67 bytes (`0x00639e90..0x00639ed0`), `__stdcall` (`unit`, `state_id`), `RET 8`. Validates `0 <= state_id < sgptDataTables->nStates` (`[DAT_00744304 + 0xc4]`), fetches the secondary state bitmask via `FUN_00625be0(unit)`, and returns `mask[state_id >> 5] & (1 << (state_id & 31))` (using bit table `DAT_006ce268`), or `0` on bounds/null failure. Verified by `tools/emu/unit_state_mask2_test.py --mutation-check` | not ported |

## `FUN_00639e90` (`unit_state_mask2_test`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00639e90..0x00639ea7` | `test esi, esi; jl`; `cmp esi, [sgpt+0xc4]; jge` | reject out-of-range `state_id` |
| `0x00639ea8..0x00639eb4` | `call 0x625be0(unit)`; `test eax, eax; je` | obtain secondary state bitmask pointer |
| `0x00639eb5..0x00639ed0` | `mask[esi>>5] & [0x6ce268 + (esi&31)*4]`; `ret 8` | return masked bit value (or `0`) |

## Verification

```sh
cd tools/emu
.venv/bin/python unit_state_mask2_test.py --exe /path/to/game.exe --mutation-check
```
