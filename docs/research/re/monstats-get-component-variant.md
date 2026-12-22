# COMMON: MonStats2 component variant lookup (`FUN_00664930`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00664930` (125 bytes; cited in
`docs/research/re/cof-lit-params.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00664930` | `monstats_get_component_variant` | 125 bytes (`0x00664930..0x006649ac`), stdcall (`mon_id`, `comp_idx`, `variant_idx`), `RET 0xc`, one callee (`table_96bcac_get`). Rejects `comp_idx >= 0x10` (unsigned), out-of-range `mon_id` against `DAT_00744304+0xa80`, out-of-range signed 16-bit `monstats2_id` at `monstats[mon_id]+0x18` against `+0xa98`, null row at `+0xa90`, and unsigned `variant_idx >= u8[row+comp_idx+0x15]`, returning 0. Otherwise reads `code = u8[row + comp_idx*12 + variant_idx + 0x26]` and returns `table_96bcac_get(code)`. Verified by `tools/emu/monstats_get_component_variant.py --mutation-check` | not ported |

## `FUN_00664930` (`monstats_get_component_variant`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00664930..0x00664940` | compare unsigned `comp_idx` against `0x10`; return 0 if `>= 16` | guard component index |
| `0x00664941..0x00664983` | index `MonStats` (stride `0x1a8`) -> `s16 +0x18` -> `MonStats2` (stride `0x134`) | resolve MonStats2 row |
| `0x00664984..0x006649ac` | check `u8[row+comp_idx+0x15] > variant_idx`; load `u8[row+comp_idx*12+variant_idx+0x26]`; `CALL table_96bcac_get`; `RET 0xc` | look up component variant token |

## Verification

```sh
cd tools/emu
.venv/bin/python monstats_get_component_variant.py --exe /path/to/game.exe --mutation-check
```
