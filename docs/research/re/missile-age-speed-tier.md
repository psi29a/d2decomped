# Missiles: Missile age speed tier (`FUN_004cd2d0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004cd2d0` (61 bytes; cited in
`docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004cd2d0` | `missile_age_speed_tier` | 61 bytes (`0x004cd2d0..0x004cd30c`), custom convention (`EAX` signed age), plain `RET`, leaf function. Returns `20` for `age < 150`, `15` for `age < 200`, `10` for `age < 225`, `5` for `age < 375`, and `25` for `age >= 375`. Verified by `tools/emu/missile_age_speed_tier.py --mutation-check` | not ported |

## `FUN_004cd2d0` (`missile_age_speed_tier`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004cd2d0..0x004cd2dc` | `cmp eax, 0x96; jge +6; mov eax, 0x14; ret` | `age < 150` -> `20` |
| `0x004cd2dd..0x004cd2f6` | thresholds `0xc8` (`200`) -> `15`, `0xe1` (`225`) -> `10` | middle speed tiers |
| `0x004cd2f7..0x004cd30c` | branchless `cmp eax, 0x177; setge cl; sub ecx, 1; and ecx, -20; add ecx, 25` | `age < 375` -> `5`, else `25` |

## Verification

```sh
cd tools/emu
.venv/bin/python missile_age_speed_tier.py --exe /path/to/game.exe --mutation-check
```
