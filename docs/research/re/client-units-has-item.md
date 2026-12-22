# UNIT: scan client unit hash tables for item presence — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00464d90` (130 bytes, `UNIT/UNIT/CUnit.cpp`; cited
in `collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00464d90` | `client_units_has_item` | 130 bytes (`0x00464d90..0x00464e11`), custom regcall (`EAX=item`, `[EBP+8]=excluded`, `RET 4`), one callee (`FUN_00464d20`). Walks the 128 hash buckets at `0x7a5e70` and then the 128 buckets at `0x7a6070`, following `[unit+0xe4]` chains and calling `FUN_00464d20(EAX=unit, EDI=item, excluded)`. Returns `1` on the first nonzero result and `0` if none match. Verified by `tools/emu/client_units_has_item.py --mutation-check` | not ported |

## `FUN_00464d90` (`client_units_has_item`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00464d90..0x00464db9` | `MOV EDI,EAX` / init table `0x7a5e70`, pass `0`, bucket `0` | save `item` in `EDI` and start pass 0 over player table |
| `0x00464dbc..0x00464de3` | inner chain loop calling `0x464d20` / `MOV ESI,[ESI+0xe4]` / `CMP EBX,0x80` | scan each bucket chain and short-circuit with `1` on hit |
| `0x00464de4..0x00464e11` | switch to `0x7a6070` for pass 1 / return `0` or `1` (`RET 4`) | scan second table and return boolean match result |

## Verification

```sh
cd tools/emu
.venv/bin/python client_units_has_item.py --exe /path/to/game.exe --mutation-check
```
