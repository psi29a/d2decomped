# Storm/Net: SGAMEDATA record array reserve (`FUN_00450e70`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00450e70` (70 bytes; cited in `docs/research/re/net-join.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00450e70` | `sgamedata_record_array_reserve` | 70 bytes (0x00450e70..0x00450eb5), __thiscall void(ECX=array, count, round_flag), RET 8. Computes needed=count+array->used; if needed<=array->cap returns; else optionally rounds up to step ([+0xc] or FUN_00450810) and calls FUN_00450d90. Verified by tools/emu/sgamedata_record_array_reserve.py --mutation-check | not ported |

## `FUN_00450e70` (`sgamedata_record_array_reserve`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00450e70..0x00450e80` | `esi = count + [edi+4]; cmp esi, [edi]; jbe done` | no-op if capacity suffices |
| `0x00450e81..0x00450ea7` | `if (round_flag) align esi to step ([edi+0xc] or FUN_00450810)` | round growth target up to step |
| `0x00450ea8..0x00450eb5` | `FUN_00450d90(edi, esi)` | reallocate record array |

## Verification

```sh
cd tools/emu
.venv/bin/python sgamedata_record_array_reserve.py --exe /path/to/game.exe --mutation-check
```
