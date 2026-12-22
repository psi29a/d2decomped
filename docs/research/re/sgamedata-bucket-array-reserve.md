# Storm/Net: SGAMEDATA bucket array reserve (`FUN_00450040`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00450040` (70 bytes; cited in `docs/research/re/net-join.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00450040` | `sgamedata_bucket_array_reserve` | 70 bytes (0x00450040..0x00450085), __thiscall void(ECX=array, count, round_flag), RET 8. Computes needed=count+array->used; if needed<=array->cap returns; else optionally rounds up to step ([+0xc] or FUN_0044df30) and calls FUN_0044fe10. Verified by tools/emu/sgamedata_bucket_array_reserve.py --mutation-check | not ported |

## `FUN_00450040` (`sgamedata_bucket_array_reserve`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00450040..0x00450050` | `esi = count + [edi+4]; cmp esi, [edi]; jbe done` | no-op if capacity suffices |
| `0x00450051..0x00450077` | `if (round_flag) align esi to step ([edi+0xc] or FUN_0044df30)` | round growth target up to step |
| `0x00450078..0x00450085` | `FUN_0044fe10(edi, esi)` | reallocate bucket array |

## Verification

```sh
cd tools/emu
.venv/bin/python sgamedata_bucket_array_reserve.py --exe /path/to/game.exe --mutation-check
```
